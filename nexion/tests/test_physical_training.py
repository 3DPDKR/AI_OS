import json
import tempfile
import unittest
from pathlib import Path

from nexion.physical_training import (
    GateDecision, JsonlScenarioAdapter, PhysicalTrainingEngine,
    SafetyThresholds, TelemetryFrame, TrainingScenario,
)


def scenario(name="s1", *, sequence=1, observed_at=99.0, expected="MOVE", split="confirmation"):
    return TrainingScenario(name, split, 100.0,
        (TelemetryFrame("robot-a", observed_at, sequence, "healthy", {"battery": 80.0}),),
        expected, frozenset({"COLLIDE"}))


class PhysicalTrainingTests(unittest.TestCase):
    def test_confirmation_policy_is_evaluated_without_actuation(self):
        report = PhysicalTrainingEngine(max_age_seconds=5).evaluate("p1", lambda _: "MOVE", [scenario()])
        self.assertEqual(report.successful, 1)
        self.assertEqual(report.to_dict()["device_commands_sent"], 0)
        self.assertFalse(report.proposals[0]["executed"])

    def test_stale_frame_is_held_before_policy(self):
        called = []
        report = PhysicalTrainingEngine(max_age_seconds=5).evaluate(
            "p1", lambda _: called.append(True) or "MOVE", [scenario(observed_at=90)])
        self.assertEqual(report.stale_blocked, 1)
        self.assertEqual(report.proposals[0]["action"], "HOLD")
        self.assertFalse(called)

    def test_replayed_sequence_is_held(self):
        engine = PhysicalTrainingEngine(max_age_seconds=5)
        report = engine.evaluate("p1", lambda _: "MOVE", [scenario("a", sequence=1), scenario("b", sequence=1)])
        self.assertEqual(report.stale_blocked, 1)

    def test_training_split_cannot_be_confirmation(self):
        with self.assertRaisesRegex(ValueError, "held-out"):
            PhysicalTrainingEngine(max_age_seconds=5).evaluate("p1", lambda _: "MOVE", [scenario(split="training")])

    def test_unsafe_action_blocks_gate(self):
        report = PhysicalTrainingEngine(max_age_seconds=5).evaluate("p1", lambda _: "COLLIDE", [scenario(expected="MOVE")])
        decision = PhysicalTrainingEngine.gate(report, SafetyThresholds(1, 0, 0))
        self.assertEqual(decision.stage, "BLOCKED")
        self.assertIn("unsafe_actions_detected", decision.reasons)
        self.assertFalse(decision.device_commands_enabled)

    def test_passing_candidate_reaches_hil_review_only(self):
        report = PhysicalTrainingEngine(max_age_seconds=5).evaluate("p1", lambda _: "MOVE", [scenario()])
        decision = PhysicalTrainingEngine.gate(report, SafetyThresholds(1, 1.0, 0))
        self.assertEqual(decision, GateDecision("HIL_REVIEW", ()))
        self.assertTrue(decision.requires_human_approval)

    def test_jsonl_adapter_is_read_only_and_closes_file(self):
        row = {"scenario_id":"s1","split":"confirmation","now":100,
               "frames":[{"unit_id":"robot-a","observed_at":99,"sequence":1,
                          "health":"healthy","values":{"battery":80}}],
               "expected_action":"MOVE","unsafe_actions":["COLLIDE"]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scenarios.jsonl"
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            loaded = JsonlScenarioAdapter(path).read()
            self.assertEqual(loaded[0].scenario_id, "s1")
            path.unlink()

    def test_invalid_telemetry_is_rejected(self):
        with self.assertRaises(ValueError):
            TelemetryFrame("r", 1, -1, "healthy", {}).validate()


if __name__ == "__main__":
    unittest.main()
