"""Contract tests use the plain adapter to isolate publication and restore behavior."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from engines import Plain
from evaluate import check_restore, fixture, inventory, put_snapshot, restore, write_batch


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name) / "test"
        fixture(root)
        self.writer = Plain(root, "primary")
        self.reader = Plain(root, "secondary")
        self.writer.init()
        self.reader.init()
        self.locations = {}
        self.first = inventory(1)
        put_snapshot(self.writer, 1, self.first, self.locations)

    def test_interrupted_ingest_stays_unpublished(self):
        def interrupted():
            yield "one", b"partial"
            raise InterruptedError("download stopped")

        with self.assertRaisesRegex(InterruptedError, "download stopped"):
            write_batch(self.writer, "data-2", interrupted())
        self.assertTrue((self.writer.root / "batch" / "one").exists())
        self.assertFalse((self.writer.path / "data-2").exists())
        check_restore(self.reader, 1, self.first)

    def test_interrupted_copy_preserves_history(self):
        original = self.writer.copy

        def stop(tag):
            if tag == "map-2":
                raise InterruptedError("copy stopped")
            original(tag)

        second = inventory(2)
        with patch.object(self.writer, "copy", stop), self.assertRaisesRegex(InterruptedError, "copy stopped"):
            put_snapshot(self.writer, 2, second, self.locations)
        self.assertTrue((self.reader.path / "data-2").is_dir())
        with self.assertRaisesRegex(FileNotFoundError, "map-2"):
            restore(self.reader, 2)
        check_restore(self.reader, 1, self.first)
        original("map-2")
        check_restore(self.reader, 2, second)

    def test_missing_shared_object_blocks_both(self):
        put_snapshot(self.writer, 2, inventory(2), self.locations)
        shared = self.first[0]["sha256"]
        (self.reader.path / "data-1" / shared).unlink()
        for generation in (1, 2):
            with self.subTest(generation=generation), self.assertRaisesRegex(FileNotFoundError, shared):
                restore(self.reader, generation)

    def test_invalid_locator_blocks_restore(self):
        path = self.reader.path / "map-1" / "manifest.json"
        doc = json.loads(path.read_bytes())
        doc["locations"][self.first[0]["sha256"]] = "../primary"
        path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, "unknown batch"):
            restore(self.reader, 1)
