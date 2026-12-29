"""Verify candidate invalidation, image containment, and the message replay representation."""
import json
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from .client import encode
from .world import World, verify


class WorldTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(os.path.relpath(tmp.name))
        Image.new("RGB", (22, 16)).save(p / "first_frame.png")
        (p / "prompt.txt").write_text("Test")
        self.world = World(p, p / "run", 22)
        self.log = p / "run" / "001"
        self.log.mkdir()

    def test_preview_access(self):
        w = self.world
        picture = {"source": "first_frame.png", "box": [0, 0, 15, 20]}
        self.assertTrue(w.act("INSPECT\n" + json.dumps([picture]), self.log)["ok"])
        self.assertFalse(w.act('INSPECT\n["../../first_frame.png"]', self.log)["ok"])
        (w.work / "secret.png").symlink_to((w.work / "../../first_frame.png").resolve())
        self.assertFalse(w.act('INSPECT\n["secret.png"]', self.log)["ok"])

    def test_edit_invalidates(self):
        w = self.world
        w.candidate = self.log
        w.act("EDIT\nprint(2)", self.log)
        self.assertIsNone(w.candidate)
        self.assertFalse(w.act("FINISH", self.log)["ok"])

    def test_patch_preserves_indentation(self):
        w = self.world
        w.act("EDIT\ndef f():\n    x = 1\n    return x", self.log)
        e = w.act("EDIT PATCH\n    x = 1\n===REPLACE===\n    x = 2", self.log)
        self.assertTrue(e["ok"])
        self.assertEqual(w.program.read_text(), "def f():\n    x = 2\n    return x\n")
        e = w.act("EDIT PATCH\n    x = 2\n\n===REPLACE===\n", self.log)
        self.assertTrue(e["ok"])
        self.assertEqual(w.program.read_text(), "def f():\n    return x\n")

    def test_reconstruct_input(self):
        w = self.world
        body = {"input": [*w.history, {"type": "function_call_output", "output": "test"}]}
        self.assertIn(b"data:image/png;base64,", encode(body, w.root))
        w.first.write_bytes(b"tamper")
        with self.assertRaises(ValueError):
            encode(body, w.root)

    def test_reject_mismatch(self):
        w = self.world
        path = self.log / "frames.npy"
        np.save(path, np.ones((120, 720, 22, 3), dtype=np.uint8))
        with self.assertRaises(ValueError):
            verify(path, w.first, w.spec)
