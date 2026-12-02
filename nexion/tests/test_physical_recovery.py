import unittest
from nexion.physical_io import SimulationGate
from test_physical_io import frame, command


class RecoveryTests(unittest.TestCase):
    def test_old_feedback_cannot_acknowledge_new_instance(self):
        old = SimulationGate('r', max_speed=.5, max_age=1)
        old.arm(reviewed=True)
        before = old.request(frame(), command(), 10)
        new = SimulationGate('r', max_speed=.5, max_age=1)
        self.assertTrue(new.stopped)
        new.arm(reviewed=True)
        after = new.request(frame(seq=2), command(), 10)
        self.assertNotEqual(before['request_id'], after['request_id'])
        self.assertEqual(new.feedback(before['request_id'], True, 10.1)['status'], 'BLOCKED')
        self.assertTrue(new.stopped)

    def test_trusted_watermark_rejects_replay_after_restart(self):
        old = SimulationGate('r', max_speed=.5, max_age=1)
        old.arm(reviewed=True)
        old.request(frame(seq=7), command(), 10)
        new = SimulationGate('r', max_speed=.5, max_age=1,
                             last_sequence=old.last_sequence)
        self.assertTrue(new.stopped)
        new.arm(reviewed=True)
        self.assertEqual(new.request(frame(seq=7), command(), 10)['reason'], 'replayed_telemetry')
        new.arm(reviewed=True)
        result = new.request(frame(seq=8), command(), 10)
        self.assertEqual(result['status'], 'PROPOSED')
        self.assertEqual(new.last_sequence, 8)
        self.assertEqual(new.feedback(result['request_id'], True, 10.1)['status'], 'ACKNOWLEDGED')

    def test_watermark_bounds(self):
        for bad in (True, -2, 2**63, 1.5, '1', None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                SimulationGate('r', max_speed=.5, max_age=1, last_sequence=bad)
        gate = SimulationGate('r', max_speed=.5, max_age=1, last_sequence=2**63-1)
        gate.arm(reviewed=True)
        self.assertEqual(gate.request(frame(seq=2**63-1), command(), 10)['reason'], 'replayed_telemetry')

    def test_request_identifier_is_transport_safe_and_legacy_feedback_blocked(self):
        gate = SimulationGate('r', max_speed=.5, max_age=1)
        gate.arm(reviewed=True)
        result = gate.request(frame(), command(), 10)
        self.assertRegex(result['request_id'], r'^[0-9a-f]{32}$')
        self.assertEqual(gate.feedback(1, True, 10.1)['status'], 'BLOCKED')
