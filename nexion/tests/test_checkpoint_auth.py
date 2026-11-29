import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from nexion.adaptive import AdaptiveEngine, Policy, HealthMonitor
from nexion.checkpoint import save_checkpoint, load_checkpoint


class AuthenticatedCheckpointTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'state.json'
        self.policy = Policy(window=3, min_samples=2)
        self.engine = AdaptiveEngine(self.policy)
        self.health = HealthMonitor(2)
        self.key = bytes(range(32))  # deterministic fixture, never a production key
        self.engine.observe(5, 0.7, 0.1)
        self.health.record(False)
        self.health.record(False)

    def save(self, **kwargs):
        save_checkpoint(self.path, self.engine, self.health, scope='app/model', **kwargs)

    def load(self, **kwargs):
        return load_checkpoint(self.path, policy=self.policy, limit=2,
                               scope='app/model', **kwargs)

    def test_authenticated_roundtrip(self):
        self.save(auth_key=self.key)
        e, h = self.load(auth_key=self.key, min_sequence=5)
        self.assertEqual(e.assess(), self.engine.assess())
        self.assertEqual(h.status(), self.health.status())
        with self.assertRaises(ValueError):
            e.observe(5, 0, 0)
        self.assertNotIn(self.key.hex(), self.path.read_text())

    def test_wrong_or_missing_key(self):
        self.save(auth_key=self.key)
        for kwargs in ({}, {'auth_key': b'x' * 32}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.load(**kwargs)

    def test_tamper_and_checksum_downgrade(self):
        self.save(auth_key=self.key)
        doc = json.loads(self.path.read_bytes())
        doc['state']['health'].update(failures=0, open=False)
        self.path.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            self.load(auth_key=self.key)
        state = json.dumps(doc['state'], sort_keys=True, separators=(',', ':'),
                           ensure_ascii=True, allow_nan=False).encode('ascii')
        forged = dict(state=doc['state'], sha256=hashlib.sha256(state).hexdigest())
        self.path.write_text(json.dumps(forged))
        with self.assertRaises(ValueError):
            self.load(auth_key=self.key)

    def test_legacy_requires_explicit_unkeyed_mode(self):
        self.save()
        self.load()
        with self.assertRaises(ValueError):
            self.load(auth_key=self.key)

    def test_bad_key_does_not_overwrite(self):
        self.save()
        original = self.path.read_bytes()
        for key in (b'', b'x' * 31, 'x' * 32, 32, bytearray(32)):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    self.save(auth_key=key)
                self.assertEqual(self.path.read_bytes(), original)
                with self.assertRaises(ValueError):
                    self.load(auth_key=key)

    def test_duplicate_json_member_rejected(self):
        self.save()
        raw = self.path.read_bytes()
        self.path.write_bytes(raw.replace(b'"open":true', b'"open":false,"open":true'))
        self.assertNotEqual(raw, self.path.read_bytes())
        with self.assertRaises(ValueError):
            self.load()

    def test_authenticated_old_sequence_rejected(self):
        self.save(auth_key=self.key)
        with self.assertRaises(ValueError):
            self.load(auth_key=self.key, min_sequence=6)
