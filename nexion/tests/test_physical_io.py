import unittest
from nexion.physical_io import SimulationGate


def frame(seq=1, observed=9.5, health='healthy'):
    return dict(unit_id='r', observed_at=observed, sequence=seq, health=health, values={'battery': 80})


def command(speed=.2, target='r', created=10):
    return dict(action='MOVE', target=target, parameters={'linear_speed': speed}, created_at=created)


class PhysicalIOTests(unittest.TestCase):
    def setUp(self):
        self.gate = SimulationGate('r', max_speed=.5, max_age=1)

    def test_default_stopped_and_explicit_review(self):
        self.assertEqual(self.gate.request(frame(), command(), 10)['status'], 'BLOCKED')
        with self.assertRaises(ValueError):
            self.gate.arm(reviewed=1)
        self.gate.arm(reviewed=True)
        r = self.gate.request(frame(), command(), 10)
        self.assertEqual(r['status'], 'PROPOSED')
        self.assertFalse(r['executed'])
        self.assertEqual(self.gate.feedback(r['request_id'], True, 10.1)['status'], 'ACKNOWLEDGED')

    def test_bad_frames_latch_stop(self):
        for f in (frame(observed=11), frame(observed=8), frame(health='failed'), frame(health='degraded'), frame(seq=True)):
            with self.subTest(f=f):
                g = SimulationGate('r', max_speed=.5, max_age=1)
                g.arm(reviewed=True)
                self.assertEqual(g.request(f, command(), 10)['status'], 'BLOCKED')
                self.assertTrue(g.stopped)

    def test_bad_commands_latch_stop(self):
        for c in (command(speed=float('nan')), command(speed='0.2'), command(speed=.8), command(target='other'), command(created=11), command(created=8), {**command(), 'parameters': {'linear_speed': .2, 'extra': 1}}):
            with self.subTest(c=c):
                g = SimulationGate('r', max_speed=.5, max_age=1)
                g.arm(reviewed=True)
                self.assertEqual(g.request(frame(), c, 10)['status'], 'BLOCKED')
                self.assertTrue(g.stopped)

    def test_replay_after_stop_and_review(self):
        self.gate.arm(reviewed=True)
        r = self.gate.request(frame(), command(), 10)
        self.gate.feedback(r['request_id'], True, 10.1)
        self.gate.stop('operator')
        self.gate.arm(reviewed=True)
        self.assertEqual(self.gate.request(frame(), command(created=10.2), 10.2)['reason'], 'replayed_telemetry')

    def test_feedback_mismatch_or_expiry_stops(self):
        for offset, now in ((1, 10.1), (0, 11.1), (0, 9.9)):
            g = SimulationGate('r', max_speed=.5, max_age=1)
            g.arm(reviewed=True)
            r = g.request(frame(), command(), 10)
            self.assertEqual(g.feedback(('wrong' if offset else r['request_id']), True, now)['status'], 'BLOCKED')
            self.assertTrue(g.stopped)

    def test_rejected_feedback_and_pending_request(self):
        self.gate.arm(reviewed=True)
        r = self.gate.request(frame(), command(), 10)
        self.assertEqual(self.gate.feedback(r['request_id'], False, 10.1)['status'], 'BLOCKED')
        self.gate.arm(reviewed=True)
        self.gate.request(frame(seq=2, observed=10.1), command(created=10.2), 10.2)
        self.assertEqual(self.gate.request(frame(seq=3, observed=10.2), command(created=10.3), 10.3)['reason'], 'pending_feedback')

    def test_limits_and_bounded_log(self):
        for bad in (float('nan'), float('inf'), True, 0, -1):
            with self.assertRaises(ValueError):
                SimulationGate('r', max_speed=bad, max_age=1)
        g = SimulationGate('r', max_speed=.5, max_age=1, log_limit=2)
        for _ in range(5):
            g.stop('operator')
        self.assertEqual(len(g.audit()), 2)
        g.audit()[0]['reason'] = 'tampered'
        self.assertEqual(g.audit()[0]['reason'], 'operator')

    def test_backward_clock_and_explicit_poll(self):
        self.gate.arm(reviewed=True)
        self.gate.request(frame(), command(), 10)
        self.assertEqual(self.gate.poll(11.1)['status'], 'BLOCKED')
        self.gate.arm(reviewed=True)
        self.assertEqual(self.gate.request(frame(seq=2), command(), 10)['reason'], 'invalid_clock')
