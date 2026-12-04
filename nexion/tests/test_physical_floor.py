import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from nexion.physical_checkpoint import PersistentSimulationGate
from nexion.physical_floor import TrustedFloorSimulationGate


class MemoryFloor:
    """Test double only; NOT durable or trusted storage."""
    def __init__(self):
        self.value = -1
        self.calls = []
        self.mode = 'ok'

    def read(self):
        if self.mode == 'read_error':
            raise OSError('injected read error')
        return self.value

    def advance(self, expected, new):
        self.calls.append((expected, new))
        if self.mode == 'write_error':
            raise OSError('injected write error')
        if self.mode == 'reject' or self.value != expected:
            return False
        if self.mode == 'lying':
            return True
        self.value = new
        if self.mode == 'ambiguous':
            raise OSError('injected error after commit')
        return True


class TrustedFloorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'state.json'
        self.cfg = dict(unit_id='r', scope='sim', max_speed=.5,
                        max_age=1, auth_key=b't'*32)
        PersistentSimulationGate.initialize(self.path, **self.cfg)
        self.store = MemoryFloor()

    def open(self):
        return TrustedFloorSimulationGate(self.path, read_floor=self.store.read,
                                          advance_floor=self.store.advance, **self.cfg)

    def request(self, g, seq=7, speed=.2):
        f = dict(unit_id='r', observed_at=1, sequence=seq, health='healthy', values={})
        c = dict(action='MOVE', target='r', created_at=1, parameters={'linear_speed': speed})
        return g.request(f, c, 1)

    def assert_fault(self, g, result):
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertNotIn('command', result)
        self.assertTrue(g.stopped)
        with self.assertRaises(ValueError):
            g.arm(reviewed=True)

    def test_success_and_restore(self):
        g = self.open()
        self.assertTrue(g.stopped)
        g.arm(reviewed=True)
        r = self.request(g)
        self.assertEqual(r['status'], 'PROPOSED')
        self.assertFalse(r['executed'])
        self.assertEqual(self.store.calls, [(-1, 7)])
        self.assertEqual(self.store.value, 7)
        self.assertEqual(g.feedback(r['request_id'], True, 1)['status'], 'ACKNOWLEDGED')
        restored = self.open()
        self.assertTrue(restored.stopped)
        restored.arm(reviewed=True)
        self.assertEqual(self.request(restored)['reason'], 'replayed_telemetry')

    def test_rejected_command_still_advances(self):
        g = self.open()
        g.arm(reviewed=True)
        self.assertEqual(self.request(g, speed=.9)['reason'], 'speed_limit')
        self.assertEqual(self.store.value, 7)
        self.assertTrue(self.open().stopped)

    def test_cas_rejection_and_write_error(self):
        for mode in ('reject', 'write_error', 'lying', 'ambiguous'):
            with self.subTest(mode=mode):
                self.path.unlink()
                PersistentSimulationGate.initialize(self.path, **self.cfg)
                self.store = MemoryFloor()
                g = self.open()
                g.arm(reviewed=True)
                self.store.mode = mode
                self.assert_fault(g, self.request(g))
                if mode == 'ambiguous':
                    self.assertTrue(self.open().stopped)
                else:
                    with self.assertRaises(ValueError):
                        self.open()

    def test_read_fault_and_external_drift(self):
        for mode, value in (('read_error', -1), ('ok', 9), ('ok', True)):
            with self.subTest(mode=mode, value=value):
                self.store = MemoryFloor()
                g = self.open()
                g.arm(reviewed=True)
                self.store.mode, self.store.value = mode, value
                self.assert_fault(g, self.request(g))
                self.assertEqual(self.store.calls, [])

    def test_local_write_failure_does_not_advance_external(self):
        g = self.open()
        g.arm(reviewed=True)
        with patch('nexion.physical_checkpoint.os.replace', side_effect=OSError('injected')):
            self.assert_fault(g, self.request(g))
        self.assertEqual(self.store.calls, [])
        self.assertEqual(self.store.value, -1)

    def test_post_replace_failure_blocks_recovery(self):
        g = self.open()
        g.arm(reviewed=True)
        with patch('nexion.physical_checkpoint._sync_parent', side_effect=OSError('injected')):
            self.assert_fault(g, self.request(g))
        self.assertEqual(self.store.calls, [])
        with self.assertRaises(ValueError):
            self.open()

    def test_rollback_and_feedback_drift(self):
        initial = self.path.read_bytes()
        g = self.open()
        g.arm(reviewed=True)
        r = self.request(g)
        self.store.value = 8
        self.assert_fault(g, g.feedback(r['request_id'], True, 1))
        self.path.write_bytes(initial)
        with self.assertRaises(ValueError):
            self.open()
