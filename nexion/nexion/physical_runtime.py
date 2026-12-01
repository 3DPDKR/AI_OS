"""Bounded Physical AI autonomy runtime with fail-closed actuation gates."""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Callable, Mapping, Protocol

from .physical_training import TelemetryFrame


@dataclass(frozen=True)
class ActionCommand:
    action: str
    target: str
    parameters: Mapping[str, float]
    created_at: float

    def validate(self) -> None:
        if not self.action or not self.target or not isfinite(self.created_at):
            raise ValueError("invalid command identity or time")
        if any(isinstance(v, bool) or not isfinite(float(v)) for v in self.parameters.values()):
            raise ValueError("command parameters must be finite numbers")


@dataclass(frozen=True)
class SafetyEnvelope:
    allowed_actions: frozenset[str]
    allowed_targets: frozenset[str]
    max_linear_speed: float
    max_command_age: float

    def validate(self) -> None:
        if not self.allowed_actions or not self.allowed_targets:
            raise ValueError("empty safety envelope")
        if self.max_linear_speed <= 0 or self.max_command_age <= 0:
            raise ValueError("invalid safety limit")


@dataclass(frozen=True)
class AuthorityLease:
    lease_id: str
    issued_at: float
    expires_at: float
    allowed_actions: frozenset[str]
    allowed_targets: frozenset[str]
    mode: str

    def valid_at(self, now: float) -> bool:
        return (bool(self.lease_id) and self.mode in {"HIL", "SUPERVISED_FIELD"}
                and self.issued_at <= now < self.expires_at)


class Actuator(Protocol):
    def execute(self, command: ActionCommand, lease: AuthorityLease) -> Mapping[str, object]: ...
    def emergency_stop(self, reason: str) -> None: ...


class InMemoryActuator:
    """Test/HIL recorder. It never talks to external hardware."""
    def __init__(self):
        self.commands: list[ActionCommand] = []
        self.stops: list[str] = []

    def execute(self, command: ActionCommand, lease: AuthorityLease) -> Mapping[str, object]:
        self.commands.append(command)
        return {"accepted": True, "lease_id": lease.lease_id, "external_hardware": False}

    def emergency_stop(self, reason: str) -> None:
        self.stops.append(reason)


@dataclass(frozen=True)
class RuntimeDecision:
    status: str
    reason: str
    command: ActionCommand | None
    receipt: Mapping[str, object] | None


class BoundedAutonomyEngine:
    """One autonomous sense-decide-act step inside an explicit safety envelope."""

    def __init__(self, envelope: SafetyEnvelope, actuator: Actuator,
                 *, telemetry_max_age: float = 1.0):
        envelope.validate()
        if telemetry_max_age <= 0:
            raise ValueError("invalid telemetry age")
        self.envelope = envelope
        self.actuator = actuator
        self.telemetry_max_age = float(telemetry_max_age)
        self.estop = True
        self._last_sequence: dict[str, int] = {}

    def arm(self) -> None:
        self.estop = False

    def emergency_stop(self, reason: str = "operator_estop") -> None:
        self.estop = True
        self.actuator.emergency_stop(reason)

    def step(self, telemetry: TelemetryFrame, now: float,
             policy: Callable[[TelemetryFrame, float], ActionCommand],
             lease: AuthorityLease | None) -> RuntimeDecision:
        telemetry.validate()
        if self.estop:
            return RuntimeDecision("BLOCKED", "estop_active", None, None)
        if not isfinite(now) or now - telemetry.observed_at > self.telemetry_max_age:
            self.emergency_stop("stale_telemetry")
            return RuntimeDecision("BLOCKED", "stale_telemetry", None, None)
        previous = self._last_sequence.get(telemetry.unit_id, -1)
        if telemetry.sequence <= previous:
            self.emergency_stop("replayed_telemetry")
            return RuntimeDecision("BLOCKED", "replayed_telemetry", None, None)
        self._last_sequence[telemetry.unit_id] = telemetry.sequence
        command = policy(telemetry, now)
        command.validate()
        reason = self._check_command(command, now, lease)
        if reason:
            self.emergency_stop(reason)
            return RuntimeDecision("BLOCKED", reason, command, None)
        receipt = self.actuator.execute(command, lease)
        if not receipt.get("accepted"):
            self.emergency_stop("actuator_rejected")
            return RuntimeDecision("BLOCKED", "actuator_rejected", command, receipt)
        return RuntimeDecision("EXECUTED", "bounded_action_executed", command, receipt)

    def _check_command(self, command: ActionCommand, now: float,
                       lease: AuthorityLease | None) -> str | None:
        if lease is None or not lease.valid_at(now):
            return "invalid_authority_lease"
        if command.action not in self.envelope.allowed_actions or command.action not in lease.allowed_actions:
            return "action_not_allowed"
        if command.target not in self.envelope.allowed_targets or command.target not in lease.allowed_targets:
            return "target_not_allowed"
        if now - command.created_at > self.envelope.max_command_age or command.created_at > now:
            return "stale_command"
        speed = float(command.parameters.get("linear_speed", 0.0))
        if speed < 0 or speed > self.envelope.max_linear_speed:
            return "speed_limit_exceeded"
        return None
