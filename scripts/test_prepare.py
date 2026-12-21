"""Protect local edits when updating previously prepared sources."""

import tempfile
import unittest
from pathlib import Path

from prepare import digest, validate_update


class PreparedSources(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.target = self.root / "desktop_runtime.py"
        self.target.write_bytes(b"previous")
        self.previous = {self.target.name: digest(self.target)}
        self.target.write_bytes(b"incoming")
        self.incoming = {self.target.name: digest(self.target)}

    def test_checkout_already_matches_updated_overlay(self):
        validate_update(self.root, self.previous, self.incoming)

    def test_previous_copy_can_be_updated_or_removed(self):
        self.target.write_bytes(b"previous")
        validate_update(self.root, self.previous, self.incoming)
        validate_update(self.root, self.previous, {})

    def test_edited_copy_cannot_be_overwritten_or_removed(self):
        self.target.write_bytes(b"local edit")
        for incoming in (self.incoming, {}):
            with self.subTest(incoming=incoming), self.assertRaisesRegex(RuntimeError, "Generated file was edited"):
                validate_update(self.root, self.previous, incoming)

    def test_unrelated_file_is_protected(self):
        self.target.write_bytes(b"unrelated")
        with self.assertRaisesRegex(RuntimeError, "did not make it"):
            validate_update(self.root, {}, self.incoming)
