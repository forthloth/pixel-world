"""Workspace shim for the paper's artifact_io.save(frames, case_dir) contract."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from PIL import Image


def save(frames, case_dir="."):
    """Validate RGB frames while writing them. Publish only a complete array."""
    root = Path(case_dir).resolve()
    if root != Path.cwd():
        raise ValueError("case_dir must be the current workspace")
    spec = json.loads((root / "task_spec.json").read_text())
    shape = (spec["frames"], spec["height"], spec["width"], 3)
    with Image.open(root / "first_frame.png") as im:
        first = np.array(im.convert("RGB"))
    with NamedTemporaryFile(dir=root, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        out = np.lib.format.open_memmap(path, mode="w+", dtype=np.uint8, shape=shape)
        count = 0
        for count, item in enumerate(frames, 1):
            image = np.asarray(item)
            if count > shape[0] or image.shape != shape[1:] or image.dtype != np.uint8:
                raise ValueError(f"Expected {shape[0]} RGB uint8 frames of shape {shape[1:]}, "
                                 f"got frame {count-1} with {image.shape} {image.dtype}")
            if count == 1 and not np.array_equal(image, first):
                raise ValueError("Frame 0 must match first_frame.png exactly")
            out[count - 1] = image
        if count != shape[0]:
            raise ValueError(f"Expected {shape[0]} frames, got {count}")
        out.flush()
        del out
        os.replace(path, root / "frames.npy")
    finally:
        path.unlink(missing_ok=True)
