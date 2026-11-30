"""Experimental single-writer, offline checkpoint for adaptation and health.

Unkeyed SHA-256 detects corruption, not malicious changes. Optional HMAC
authenticates state with a caller-provided secret; it does not encrypt state.
Use a securely generated key kept outside the file and require it on every load.
Callers must serialize access, supply the expected scope/policy/limit, and
maintain any trusted anti-rollback watermark outside the checkpoint.
"""
import hashlib
import hmac
import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path
from .adaptive import AdaptiveEngine, HealthMonitor

MAX_BYTES = 1024 * 1024


class CheckpointDurabilityError(OSError):
    """Replacement succeeded, but persistence of the directory entry is uncertain."""


def _sync_parent(path):
    # POSIX rename durability also requires synchronizing the containing directory.
    # Windows has no equivalent directory-fsync guarantee through this API.
    if os.name != 'posix':
        return
    fd = os.open(path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      allow_nan=False, ensure_ascii=True).encode('ascii')



def _validate_key(auth_key):
    if auth_key is not None and (type(auth_key) is not bytes or len(auth_key) < 32):
        raise ValueError('auth_key must be at least 32 bytes or None')


def _tag(state, auth_key):
    raw = _encode(state)
    if auth_key is None:
        return 'sha256', hashlib.sha256(raw).hexdigest()
    return 'hmac_sha256', hmac.new(auth_key, b'NEXION-checkpoint-v1\x00' + raw,
                                  hashlib.sha256).hexdigest()


def _unique_members(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate JSON member')
        obj[key] = value
    return obj


def _restore(state, policy, limit, scope, min_sequence):
    if (type(scope) is not str or not scope or type(min_sequence) is not int
            or min_sequence < -1):
        raise ValueError('invalid checkpoint context')
    if (state['version'] != 1 or type(state['version']) is not int
            or state['scope'] != scope or _encode(state['policy']) != _encode(asdict(policy))):
        raise ValueError('checkpoint context mismatch')
    last, pairs = state['last'], state['pairs']
    if (type(last) is not int or last < min_sequence or type(pairs) is not list
            or len(pairs) > policy.window or len(pairs) > last + 1):
        raise ValueError('invalid checkpoint history')
    engine = AdaptiveEngine(policy)
    for seq, pair in enumerate(pairs, last - len(pairs) + 1):
        if type(pair) is not list or len(pair) != 2:
            raise ValueError('invalid checkpoint pair')
        engine.observe(seq, *pair)
    engine._last = last
    health = HealthMonitor(limit)
    h = state['health']
    if (type(h['limit']) is not int or h['limit'] != limit
            or type(h['failures']) is not int or not 0 <= h['failures'] <= limit
            or type(h['open']) is not bool or h['open'] != (h['failures'] == limit)):
        raise ValueError('invalid checkpoint circuit state')
    health.failures, health.open = h['failures'], h['open']
    return engine, health


def save_checkpoint(path, engine, health, *, scope, auth_key=None):
    """Flush and replace a validated checkpoint, then sync its parent on POSIX.

    CheckpointDurabilityError means replacement already occurred; reload and
    review before advancing any external watermark or retrying. A successful
    call is not proof of power-loss safety on every filesystem or platform.
    """
    _validate_key(auth_key)
    state = dict(version=1, scope=scope, policy=asdict(engine.policy),
                 last=engine._last, pairs=[list(p) for p in engine._pairs],
                 health=dict(limit=health.limit, failures=health.failures, open=health.open))
    _restore(state, engine.policy, health.limit, scope, -1)
    field, tag = _tag(state, auth_key)
    raw = _encode({'state': state, field: tag})
    if len(raw) > MAX_BYTES:
        raise ValueError('checkpoint too large')
    path = Path(path)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = stream.name
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        temp = None
        try:
            _sync_parent(path)
        except OSError as exc:
            raise CheckpointDurabilityError(
                'checkpoint replaced; directory durability uncertain') from exc
    finally:
        if temp is not None:
            try:
                os.unlink(temp)
            except FileNotFoundError:
                pass


def load_checkpoint(path, *, policy, limit, scope, min_sequence=-1, auth_key=None):
    """Return new objects; corrupt or missing state never silently resets."""
    _validate_key(auth_key)
    with open(path, 'rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('checkpoint too large')
    try:
        doc = json.loads(raw, object_pairs_hook=_unique_members)
        state = doc['state']
        field, tag = _tag(state, auth_key)
        if set(doc) != {'state', field} or not hmac.compare_digest(doc[field], tag):
            raise ValueError('checkpoint authentication or checksum mismatch')
        return _restore(state, policy, limit, scope, min_sequence)
    except (TypeError, KeyError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError('invalid checkpoint') from exc
