"""POSIX syscall ordering and injected failures, not a power-cut test."""
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from nexion import checkpoint
from nexion.adaptive import AdaptiveEngine, Policy, HealthMonitor


@unittest.skipUnless(os.name == 'posix', 'requires POSIX directory fsync')
class CheckpointDurabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'state.json'
        self.engine = AdaptiveEngine(Policy(window=3, min_samples=2))
        self.health = HealthMonitor(2)
        self.key = bytes(range(32))  # test fixture only
        self.save()

    def save(self):
        checkpoint.save_checkpoint(self.path, self.engine, self.health,
                                   scope='app/model', auth_key=self.key)

    def test_sync_order(self):
        events = []
        real_sync, real_replace = os.fsync, os.replace

        def sync(fd):
            events.append('directory' if stat.S_ISDIR(os.fstat(fd).st_mode) else 'file')
            real_sync(fd)

        def replace(src, dst):
            events.append('replace')
            real_replace(src, dst)

        with patch.object(os, 'fsync', side_effect=sync), patch.object(os, 'replace', side_effect=replace):
            self.save()
        self.assertEqual(events, ['file', 'replace', 'directory'])

    def test_file_sync_failure_preserves_previous(self):
        old = self.path.read_bytes()
        self.engine.observe(1, 0.8, 0.1)
        with patch.object(os, 'fsync', side_effect=OSError('file sync failed')):
            with self.assertRaises(OSError) as caught:
                self.save()
        self.assertEqual(type(caught.exception), OSError)
        self.assertEqual(self.path.read_bytes(), old)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_directory_sync_failure_reports_uncertain_durability(self):
        old = self.path.read_bytes()
        self.engine.observe(1, 0.8, 0.1)
        real_sync = os.fsync
        directory_fds = []

        def sync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                directory_fds.append(fd)
                raise OSError('directory sync failed')
            real_sync(fd)

        with patch.object(os, 'fsync', side_effect=sync):
            with self.assertRaises(OSError) as caught:
                self.save()
        self.assertEqual(type(caught.exception).__name__, 'CheckpointDurabilityError')
        self.assertIn('replaced', str(caught.exception))
        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertNotEqual(self.path.read_bytes(), old)
        restored, _ = checkpoint.load_checkpoint(self.path, policy=self.engine.policy,
                                                 limit=2, scope='app/model',
                                                 auth_key=self.key, min_sequence=1)
        self.assertEqual(restored.assess(), self.engine.assess())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(len(directory_fds), 1)
        with self.assertRaises(OSError):
            os.fstat(directory_fds[0])
