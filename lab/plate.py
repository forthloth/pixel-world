"""Replay the recorded shot with one generated close-up plate. Keep the original runs untouched."""
import argparse
import ast
from pathlib import Path
import shutil
import tempfile
import time

import numpy as np

from harness.runtime import execute
from harness.world import dump, sha, verify
from .build import movie, read


SOURCE = "4dbc8773985ba6a5756827ef67bd1e99e1e08e5e44ff1554a093874a51518b65"
PLATE = Path(__file__).parent / "bookshop/close_plate.png"


def insert_plate(source):
    """Keep the original shot clock, projection, photo drawing and hand occlusion mask."""
    tree = ast.parse(source)
    [frame] = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "frame"]
    [start] = [i for i, n in enumerate(frame.body) if ast.unparse(n) == "before = dst.copy()"]
    [end] = [i for i, n in enumerate(frame.body) if ast.unparse(n).startswith("dst = dst * (1 - ha")]
    frame.body[end:end] = ast.parse("if close: hp = plate").body
    frame.body[start:start+1] = ast.parse("if close: dst = plate.copy()").body
    tree.body[-1:-1] = ast.parse(
        "plate = np.float32(Image.open('plate.png').convert('RGB').resize((W,H),Image.Resampling.LANCZOS))"
    ).body
    return ast.unparse(tree) + "\n"


def revisit(frames, stop, resume):
    """Only wide shots contain the face. The crop is fixed for this reference."""
    face = frames[:, 40:220, 335:500]
    same = [bool(np.array_equal(face[i], face[0])) for i in range(len(face))
            if i < stop or i >= resume]
    delta = np.abs(frames[-1].astype(np.int16) - frames[stop - 1])
    return dict(pre_cut=stop - 1, return_frame=resume, wide_frames=len(same),
                face_roi_xyxy_exclusive=[335, 40, 500, 220], same_face_as_first=sum(same),
                matching_pre_cut=[i for i in range(resume, len(frames))
                                  if np.array_equal(frames[i], frames[stop-1])],
                last_changed_pixels=int(np.any(delta, axis=2).sum()), last_max_error=int(delta.max()))


def run(data):
    root = data/"formal/spatial-flux/session-1"
    baseline = root/"032"
    if sha(baseline/"generate.py") != SOURCE:
        raise ValueError("This diagnostic is for the pinned program only")
    out = data/"plate"
    out.mkdir(exist_ok=True)
    original = np.load(baseline/"frames.npy", mmap_mode="r")
    pure = np.load(data/"formal/spatial/session-1/027/frames.npy", mmap_mode="r")
    with tempfile.TemporaryDirectory(dir=out) as folder:
        work = Path(folder)
        for name in ("first_frame.png", "task_spec.json", "prompt.txt", "GENERATION_RULES.md", "texture.png"):
            shutil.copyfile(root/"workspace"/name, work/name)
        shutil.copyfile(PLATE, work/"plate.png")
        (work/"generate.py").write_text(insert_plate((baseline/"generate.py").read_text()))
        start = time.monotonic()
        result = execute(work)
        if not result["ok"]:
            raise RuntimeError(result["stderr"])
        replay_s = time.monotonic() - start
        verify(work/"frames.npy", work/"first_frame.png", read(work/"task_spec.json"))
        raw = np.load(work/"frames.npy", mmap_mode="r")
        changed = [i for i, (a, b) in enumerate(zip(original, raw, strict=True))
                   if not np.array_equal(a, b)]
        if changed != list(range(56, 91)):
            raise ValueError("Unexpected change outside the insert or missing close-up frames")
        report = dict(source_sha256=SOURCE, variant_sha256=sha(work/"generate.py"),
                      original_sha256=sha(baseline/"frames.npy"), variant_rgb_sha256=sha(work/"frames.npy"),
                      changed_frames=changed, equal_wide_frames=len(raw)-len(changed),
                      replay_s=round(replay_s, 4), replay_excludes="Image generation and video encoding",
                      plate=dict(model="ImageGen (built-in)", calls=1, usage=None, model_s=None,
                                 sha256=sha(PLATE), camera_reference=sha(root/"033/view-2.png"),
                                 subject_reference=sha(root/"workspace/first_frame.png"),
                                 description="Post hoc single frozen plate, original projected occluder and print."),
                      original_wide=dict(spatial=revisit(pure, 68, 104),
                                         spatial_flux=revisit(original, 56, 91)))
        movie(work/"frames.npy", out/"plate.mp4")
        shutil.copyfile(work/"generate.py", out/"plate.py")
        dump(out/"plate.json", report)
        print(report)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    run(cli.parse_args().data)
