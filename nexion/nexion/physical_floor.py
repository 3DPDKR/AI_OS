"""Simulation-only external watermark coordination; no trusted store included.

The host supplies read_floor() and advance_floor(expected, new). The latter
must be a durable atomic compare-and-set, returning exactly True on success.
Both must be bound to the same authenticated unit/scope/policy, independent of
local checkpoint rollback. Calls must be serialized by a single writer;
callbacks must not reenter the gate. No distributed lock or device IO exists.
A mismatch on recovery requires external reconciliation; never auto-repair.
"""
from .physical_checkpoint import PersistentSimulationGate, _sequence


class TrustedFloorSimulationGate:
    """Withhold proposals until local persistence and external CAS/readback.

    The two stores are not a transaction. A crash between writes can leave a
    mismatch; recovery fails closed. The host must independently provision
    both stores at -1, protect their integrity, and review before arming.
    A callback is a contract, not proof of durability or trusted hardware.
    """
    def __init__(self, path, *, read_floor, advance_floor, **config):
        if not callable(read_floor) or not callable(advance_floor):
            raise ValueError('external watermark callbacks required')
        self._read_floor = read_floor
        self._advance_floor = advance_floor
        self._faulted = False
        try:
            floor = _sequence(read_floor())
        except Exception as exc:
            raise ValueError('external watermark unavailable') from exc
        self._gate = PersistentSimulationGate(path, min_sequence=floor, **config)
        if self.last_sequence != floor:
            raise ValueError('external/local watermark mismatch; reconcile offline')

    @property
    def stopped(self):
        return self._gate.stopped

    @property
    def last_sequence(self):
        return self._gate.last_sequence

    def _fault(self, reason):
        self._faulted = True
        return self._gate.stop(reason)

    def _matches(self):
        if self._faulted:
            return False
        try:
            return _sequence(self._read_floor()) == self.last_sequence
        except Exception:
            return False

    def arm(self, *, reviewed):
        if not self._matches():
            self._fault('external_watermark_mismatch')
            raise ValueError('external watermark fault requires recovery')
        return self._gate.arm(reviewed=reviewed)

    def stop(self, reason='operator'):
        return self._gate.stop(reason)

    def poll(self, now):
        if not self._matches():
            return self._fault('external_watermark_mismatch')
        return self._gate.poll(now)

    def feedback(self, request_id, accepted, now):
        if not self._matches():
            return self._fault('external_watermark_mismatch')
        return self._gate.feedback(request_id, accepted, now)

    def request(self, frame, command, now):
        if not self._matches():
            return self._fault('external_watermark_mismatch')
        previous = self.last_sequence
        result = self._gate.request(frame, command, now)
        if result['reason'] == 'watermark_storage_failure':
            return self._fault('watermark_storage_failure')
        current = self.last_sequence
        if current != previous:
            try:
                committed = self._advance_floor(previous, current) is True
                matched = committed and _sequence(self._read_floor()) == current
            except Exception:
                matched = False
            if not matched:
                return self._fault('external_watermark_commit_failure')
        return result
