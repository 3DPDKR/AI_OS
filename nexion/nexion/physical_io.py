"""Simulation-only boundary for ENGINE telemetry and proposed actions.

Single unit and single caller. No actuator, network, or device connection.
Review is a caller assertion, not authenticated authority. Times share one
monotonic clock domain; host must poll. Restart starts stopped; watermarks
are session-local unless a trusted last_sequence is supplied at construction.
The host must persist and authenticate this watermark before forwarding a
proposal; no storage or anti-rollback guarantee is provided here. Request IDs
are opaque UUID4 hex strings, not integers; adapters must echo them verbatim.
Only MOVE with a nonnegative linear_speed is supported.
"""
from collections import deque
from math import isfinite
from uuid import uuid4


def _number(value):
    try:
        return type(value) in (int, float) and isfinite(value)
    except OverflowError:
        return False


class SimulationGate:
    def __init__(self, unit_id, *, max_speed, max_age, log_limit=128, last_sequence=-1):
        if (type(unit_id) is not str or not 1 <= len(unit_id) <= 128 or
                not _number(max_speed) or max_speed <= 0 or
                not _number(max_age) or max_age <= 0 or
                type(log_limit) is not int or not 1 <= log_limit <= 10000 or
                type(last_sequence) is not int or not -1 <= last_sequence <= 2**63-1):
            raise ValueError('invalid simulation configuration')
        self._unit = unit_id
        self._speed = max_speed
        self._age = max_age
        self._stopped = True
        self._sequence = last_sequence
        self._clock = None
        self._pending = None
        self._log = deque(maxlen=log_limit)

    @property
    def stopped(self):
        return self._stopped

    @property
    def last_sequence(self):
        """Highest consumed telemetry sequence, including rejected commands."""
        return self._sequence

    def audit(self):
        return [dict(event) for event in self._log]

    def _event(self, status, reason, request_id=None):
        result = dict(status=status, reason=reason, request_id=request_id,
                      mode='SIMULATION', executed=False)
        self._log.append(dict(result))
        return result

    def arm(self, *, reviewed):
        if reviewed is not True or not self._stopped:
            raise ValueError('explicit stopped-state review required')
        self._stopped = False
        return self._event('ARMED', 'simulation_review')

    def stop(self, reason='operator'):
        self._stopped = True
        self._pending = None
        if type(reason) is not str or not 1 <= len(reason) <= 128:
            reason = 'invalid_stop_reason'
        return self._event('BLOCKED', reason)

    def _time(self, now):
        if not _number(now) or (self._clock is not None and now < self._clock):
            return False
        self._clock = now
        return True

    def _fresh(self, stamp, now):
        return _number(stamp) and stamp <= now and now - stamp <= self._age

    def request(self, frame, command, now):
        if self._stopped:
            return self._event('BLOCKED', 'estop_active')
        if not self._time(now):
            return self.stop('invalid_clock')
        if self._pending is not None:
            return self.stop('pending_feedback')
        if (type(frame) is not dict or frame.get('unit_id') != self._unit or
                type(frame.get('sequence')) is not int or frame['sequence'] < 0 or
                frame['sequence'] > 2**63-1 or frame.get('health') != 'healthy' or
                not self._fresh(frame.get('observed_at'), now)):
            return self.stop('invalid_or_unhealthy_telemetry')
        values = frame.get('values')
        if (type(values) is not dict or len(values) > 128 or any(
                type(k) is not str or not 1 <= len(k) <= 128 or not _number(v)
                for k, v in values.items())):
            return self.stop('invalid_telemetry_values')
        if frame['sequence'] <= self._sequence:
            return self.stop('replayed_telemetry')
        self._sequence = frame['sequence']
        if (type(command) is not dict or command.get('action') != 'MOVE' or
                command.get('target') != self._unit or
                not self._fresh(command.get('created_at'), now)):
            return self.stop('invalid_command')
        params = command.get('parameters')
        if type(params) is not dict or params.keys() != {'linear_speed'}:
            return self.stop('invalid_parameters')
        speed = params['linear_speed']
        if not _number(speed) or not 0 <= speed <= self._speed:
            return self.stop('speed_limit')
        request_id = uuid4().hex
        self._pending = (request_id, min(frame['observed_at'], command['created_at']))
        result = self._event('PROPOSED', 'simulation_only', request_id)
        result['command'] = dict(action='MOVE', target=self._unit,
                                 parameters={'linear_speed': speed},
                                 created_at=command['created_at'])
        return result

    def poll(self, now):
        if self._stopped:
            return self._event('BLOCKED', 'estop_active')
        if not self._time(now):
            return self.stop('invalid_clock')
        if self._pending is not None and not self._fresh(self._pending[1], now):
            return self.stop('feedback_timeout')
        return self._event('WAITING' if self._pending else 'READY', 'simulation_only')

    def feedback(self, request_id, accepted, now):
        state = self.poll(now)
        if state['status'] == 'BLOCKED':
            return state
        if (self._pending is None or type(request_id) is not str or
                request_id != self._pending[0] or accepted is not True):
            return self.stop('invalid_or_rejected_feedback')
        self._pending = None
        return self._event('ACKNOWLEDGED', 'simulation_feedback', request_id)
