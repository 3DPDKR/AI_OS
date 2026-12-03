"""Single-writer, simulation-only authenticated telemetry watermark.

Separate HMAC domain from the adaptation checkpoint. The host must serialize
access, protect the key and path, and maintain a trusted external sequence
floor to detect rollback. No automatic initialization, actuator or device IO.
POSIX directory sync is attempted; physical power-loss safety is unverified.
"""
import hashlib
import hmac
import json
import os
import tempfile
from pathlib import Path

from .physical_io import SimulationGate

_MAX_BYTES = 16384
_DOMAIN = b'NEXION-physical-watermark-v1\x00'


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=True, allow_nan=False).encode('ascii')


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON member')
        result[key] = value
    return result


def _sequence(value):
    if type(value) is not int or not -1 <= value <= 2**63-1:
        raise ValueError('invalid watermark')
    return value


def _sync_parent(path):
    if os.name == 'posix':
        fd = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


class PersistentSimulationGate:
    """Recover stopped; persist each consumed sequence before returning a proposal.

    A failed write latches this instance; explicit recovery and review are
    required. An external trusted floor is mandatory on recovery. It is not
    updated by this library; the host must advance it before forwarding any
    proposal. A valid old file cannot otherwise be distinguished from current.
    """
    def __init__(self, path, *, unit_id, scope, max_speed, max_age, auth_key,
                 min_sequence):
        self._configure(path, unit_id, scope, max_speed, max_age, auth_key)
        floor = _sequence(min_sequence)
        with self._path.open('rb') as stream:
            raw = stream.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise ValueError('watermark too large')
        try:
            doc = json.loads(raw, object_pairs_hook=_unique)
            state = doc['state']
            seq = _sequence(state['sequence'])
            if (set(doc) != {'state', 'hmac_sha256'} or
                    not hmac.compare_digest(doc['hmac_sha256'], self._tag(state)) or
                    _encode(state) != _encode(self._state(seq)) or seq < floor):
                raise ValueError('watermark authentication or context mismatch')
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
            raise ValueError('invalid watermark') from exc
        self._gate = SimulationGate(unit_id, max_speed=max_speed, max_age=max_age,
                                    last_sequence=seq)

    @classmethod
    def initialize(cls, path, *, unit_id, scope, max_speed, max_age, auth_key):
        """Explicit provisioning only; never overwrite an existing file."""
        obj = cls.__new__(cls)
        obj._configure(path, unit_id, scope, max_speed, max_age, auth_key)
        with obj._path.open('xb') as stream:
            stream.write(obj._raw(-1))
            stream.flush()
            os.fsync(stream.fileno())
        _sync_parent(obj._path)
        return obj

    def _configure(self, path, unit_id, scope, max_speed, max_age, auth_key):
        if type(auth_key) is not bytes or len(auth_key) < 32:
            raise ValueError('auth_key must be at least 32 bytes')
        if type(scope) is not str or not 1 <= len(scope) <= 128:
            raise ValueError('invalid scope')
        self._gate = SimulationGate(unit_id, max_speed=max_speed, max_age=max_age)
        self._path = Path(path)
        self._context = dict(version=1, unit_id=unit_id, scope=scope,
                             max_speed=max_speed, max_age=max_age)
        self._key = auth_key
        self._faulted = False

    def _state(self, sequence):
        return dict(self._context, sequence=sequence)

    def _tag(self, state):
        return hmac.new(self._key, _DOMAIN + _encode(state), hashlib.sha256).hexdigest()

    def _raw(self, sequence):
        state = self._state(sequence)
        return _encode(dict(state=state, hmac_sha256=self._tag(state)))

    def _persist(self):
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self._path.parent, delete=False) as stream:
                temp = stream.name
                stream.write(self._raw(self.last_sequence))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self._path)
            temp = None
            _sync_parent(self._path)
        finally:
            if temp is not None:
                try:
                    os.unlink(temp)
                except FileNotFoundError:
                    pass

    @property
    def stopped(self):
        return self._gate.stopped

    @property
    def last_sequence(self):
        return self._gate.last_sequence

    def arm(self, *, reviewed):
        if self._faulted:
            raise ValueError('storage failure requires recovery')
        return self._gate.arm(reviewed=reviewed)

    def stop(self, reason='operator'):
        return self._gate.stop(reason)

    def poll(self, now):
        return self._gate.poll(now)

    def feedback(self, request_id, accepted, now):
        return self._gate.feedback(request_id, accepted, now)

    def request(self, frame, command, now):
        previous = self.last_sequence
        result = self._gate.request(frame, command, now)
        if self.last_sequence != previous:
            try:
                self._persist()
            except (OSError, ValueError):
                self._faulted = True
                return self._gate.stop('watermark_storage_failure')
        return result
