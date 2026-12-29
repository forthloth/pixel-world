"""Exercise the actual interpreter boundary and the RGB save contract."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

from harness.runtime import execute


@unittest.skipUnless(sys.platform == "darwin" or
                     (sys.platform == "linux" and os.geteuid() == 0),
                     "requires Seatbelt or a privileged Linux launcher")
class RuntimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="pw-test-")
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve() / "case"
        self.work.mkdir()
        (self.work / "task_spec.json").write_text(json.dumps(
            dict(frames=3, width=8, height=6, fps=24)))
        Image.new("RGB", (8, 6), color=(0, 0, 0)).save(self.work / "first_frame.png")

    def test_submit(self):
        (self.work / "generate.py").write_text("""
from pathlib import Path
import numpy as np
import artifact_io
from PIL import Image

first = Image.open("first_frame.png")
artifact_io.save((i for i in [first, np.asarray(first)+1, first]), Path(__file__).parent)
""")
        result = execute(self.work)
        self.assertTrue(result["ok"], result)
        data = np.load(self.work / "frames.npy")
        self.assertEqual(data.shape, (3, 6, 8, 3))
        self.assertTrue(np.all(data[1] == 1))

    def test_invalid_video_never_published(self):
        for array in ("np.ones((3,6,8,3),'uint8')", "np.zeros((2,6,8,3),'uint8')",
                      "np.zeros((3,8,6,3),'uint8')", "np.zeros((3,6,8,3))"):
            result = execute(self.work, f"import numpy as np, artifact_io; artifact_io.save({array})")
            self.assertIn("ValueError", result["stderr"])
            self.assertFalse((self.work / "frames.npy").exists())

    def test_isolation(self):
        (self.work.parent / "private.txt").write_text("outside")
        for code in ('open("../private.txt")', 'open("../outside.txt","w")',
                     'open("first_frame.png","wb")', 'open("frames.npy","wb")',
                     'open("generate.py","w")', 'import os; os.fork()',
                     'import socket; socket.socket().bind(("127.0.0.1",0))'):
            with self.subTest(code=code):
                result = execute(self.work, code)
                # The Linux jail doesn't contain the parent file at all.
                hidden = sys.platform == "linux" and code == 'open("../private.txt")'
                self.assertIn("FileNotFoundError" if hidden else "PermissionError", result["stderr"])
                self.assertNotIn(str(Path.home()), result["stderr"])

    def test_limits(self):
        result = execute(self.work, 'print("begin" + "x"*100000 + "end")')
        self.assertLessEqual(len(result["stdout"]), 16384)
        self.assertTrue(result["stdout"].startswith("begin"))
        self.assertTrue(result["stdout"].endswith("end\n"))
        result = execute(self.work, "import time; time.sleep(2)", timeout=0.2)
        self.assertFalse(result["ok"])
        self.assertIn("Timeout", result["stderr"])
