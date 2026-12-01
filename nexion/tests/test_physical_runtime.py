import unittest

from nexion.physical_runtime import (
    ActionCommand, AuthorityLease, BoundedAutonomyEngine,
    InMemoryActuator, SafetyEnvelope,
)
from nexion.physical_training import TelemetryFrame


def frame(sequence=1, observed_at=9.5):
    return TelemetryFrame("robot-a", observed_at, sequence, "healthy", {"battery": 80})


def command(_, now, speed=0.2, action="MOVE"):
    return ActionCommand(action, "robot-a", {"linear_speed": speed}, now)


def lease(expires=20, actions=frozenset({"MOVE"})):
    return AuthorityLease("lease-1", 0, expires, actions, frozenset({"robot-a"}), "HIL")


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.actuator = InMemoryActuator()
        self.engine = BoundedAutonomyEngine(
            SafetyEnvelope(frozenset({"MOVE", "STOP"}), frozenset({"robot-a"}), 0.5, 0.5),
            self.actuator, telemetry_max_age=1.0)

    def test_engine_starts_fail_closed(self):
        result = self.engine.step(frame(), 10, command, lease())
        self.assertEqual(result.reason, "estop_active")
        self.assertFalse(self.actuator.commands)

    def test_bounded_autonomous_action_executes_in_hil(self):
        self.engine.arm()
        result = self.engine.step(frame(), 10, command, lease())
        self.assertEqual(result.status, "EXECUTED")
        self.assertEqual(len(self.actuator.commands), 1)
        self.assertFalse(result.receipt["external_hardware"])

    def test_stale_telemetry_stops_engine(self):
        self.engine.arm()
        result = self.engine.step(frame(observed_at=8), 10, command, lease())
        self.assertEqual(result.reason, "stale_telemetry")
        self.assertTrue(self.engine.estop)

    def test_replayed_sequence_stops_engine(self):
        self.engine.arm()
        self.engine.step(frame(1), 10, command, lease())
        result = self.engine.step(frame(1, 10.1), 10.2, command, lease())
        self.assertEqual(result.reason, "replayed_telemetry")

    def test_expired_lease_blocks(self):
        self.engine.arm()
        result = self.engine.step(frame(), 10, command, lease(expires=10))
        self.assertEqual(result.reason, "invalid_authority_lease")

    def test_unapproved_action_blocks(self):
        self.engine.arm()
        result = self.engine.step(frame(), 10, lambda f,n: command(f,n,action="DRILL"), lease())
        self.assertEqual(result.reason, "action_not_allowed")

    def test_speed_limit_blocks(self):
        self.engine.arm()
        result = self.engine.step(frame(), 10, lambda f,n: command(f,n,speed=0.8), lease())
        self.assertEqual(result.reason, "speed_limit_exceeded")

    def test_operator_estop_is_forwarded(self):
        self.engine.arm()
        self.engine.emergency_stop("operator")
        self.assertEqual(self.actuator.stops, ["operator"])


if __name__ == "__main__":
    unittest.main()
