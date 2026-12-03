import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from nexion.physical_checkpoint import PersistentSimulationGate


def config():
    return dict(unit_id='r', scope='simulation-A', max_speed=.5, max_age=1,
                auth_key=b'k' * 32)


def frame(seq=7):
    return dict(unit_id='r', observed_at=1, sequence=seq, health='healthy', values={})


def command(speed=.2):
    return dict(action='MOVE', target='r', parameters={'linear_speed': speed}, created_at=1)


class PersistentGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'state.json'

    def init(self):
        return PersistentSimulationGate.initialize(self.path, **config())

    def restore(self, floor=-1, **overrides):
        return PersistentSimulationGate(self.path, min_sequence=floor,
                                        **(config() | overrides))

    def test_explicit_provision_and_no_overwrite(self):
        with self.assertRaises(FileNotFoundError):
            self.restore()
        self.init()
        original = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            self.init()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertTrue(self.restore().stopped)

    def test_actual_subprocess_recovery(self):
        g = self.init()
        g.arm(reviewed=True)
        old = g.request(frame(), command(), 1)
        self.assertEqual(old['status'], 'PROPOSED')
        script = '''
import sys
from nexion.physical_checkpoint import PersistentSimulationGate
p, old = sys.argv[1:]
g = PersistentSimulationGate(p, unit_id='r', scope='simulation-A', max_speed=.5,
    max_age=1, auth_key=b'k'*32, min_sequence=7)
assert g.stopped and g.last_sequence == 7
g.arm(reviewed=True)
f = dict(unit_id='r', observed_at=1, sequence=7, health='healthy', values={})
c = dict(action='MOVE', target='r', parameters={'linear_speed':.2}, created_at=1)
assert g.request(f,c,1)['reason'] == 'replayed_telemetry'
g.arm(reviewed=True)
f['sequence'] = 8
r = g.request(f,c,1)
assert r['status'] == 'PROPOSED' and r['request_id'] != old
assert g.feedback(old,True,1)['status'] == 'BLOCKED'
'''
        subprocess.run([sys.executable, '-c', script, str(self.path), old['request_id']],
                       check=True, timeout=10)
        self.assertEqual(self.restore(8).last_sequence, 8)

    def test_authentication_context_and_rollback_floor(self):
        g = self.init()
        old = self.path.read_bytes()
        g.arm(reviewed=True)
        g.request(frame(), command(), 1)
        for changes in (dict(auth_key=b'x'*32), dict(scope='other'),
                        dict(unit_id='other'), dict(max_speed=.4), dict(max_age=2)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.restore(**changes)
        current = self.path.read_bytes()
        doc = json.loads(current)
        doc['state']['sequence'] = 99
        self.path.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            self.restore()
        self.path.write_bytes(old)
        with self.assertRaises(ValueError):
            self.restore(7)

    def test_rejected_command_consumption_persisted(self):
        g = self.init()
        g.arm(reviewed=True)
        self.assertEqual(g.request(frame(), command(.9), 1)['reason'], 'speed_limit')
        self.assertEqual(self.restore(7).last_sequence, 7)

    def test_replace_failure_withholds_proposal_and_latches(self):
        g = self.init()
        old = self.path.read_bytes()
        g.arm(reviewed=True)
        with patch('nexion.physical_checkpoint.os.replace', side_effect=OSError('injected')):
            result = g.request(frame(), command(), 1)
        self.assertEqual(result['reason'], 'watermark_storage_failure')
        self.assertNotIn('command', result)
        self.assertTrue(g.stopped)
        self.assertEqual(self.path.read_bytes(), old)
        with self.assertRaises(ValueError):
            g.arm(reviewed=True)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_post_replace_failure_requires_recovery(self):
        g = self.init()
        g.arm(reviewed=True)
        with patch('nexion.physical_checkpoint._sync_parent', side_effect=OSError('injected')):
            result = g.request(frame(), command(), 1)
        self.assertEqual(result['reason'], 'watermark_storage_failure')
        self.assertNotIn('command', result)
        with self.assertRaises(ValueError):
            g.arm(reviewed=True)
        self.assertEqual(self.restore(7).last_sequence, 7)

    def test_invalid_key_floor_and_malformed_file(self):
        with self.assertRaises(ValueError):
            PersistentSimulationGate.initialize(self.path, **(config() | dict(auth_key=None)))
        self.init()
        for floor in (True, -2, 2**63):
            with self.assertRaises(ValueError):
                self.restore(floor)
        for raw in (b'{}', b'{"state":{},"state":{}}', b'x'*16385):
            self.path.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.restore()


if __name__ == '__main__':
    unittest.main()
