"""Re-run a candidate from only the initial inputs and the exact submitted source."""
import argparse
import json
import shutil
import tempfile
import time
from pathlib import Path

import numpy as np

from .runtime import execute
from .world import dump, sha, verify


def replay(run):
    a = json.loads((run / "accepted.json").read_text())
    base = run / f"session-{a['session']}"
    checks = {}
    for i in sorted({a["first"], a["final"]}):
        src = base / f"{i:03}"
        with tempfile.TemporaryDirectory(dir=run) as folder:
            dest = Path(folder)
            for name in ("first_frame.png", "task_spec.json", "prompt.txt", "GENERATION_RULES.md"):
                shutil.copyfile(base/"workspace"/name, dest/name)
            if (base/"workspace"/"texture.png").exists():
                shutil.copyfile(base/"workspace"/"texture.png", dest/"texture.png")
            shutil.copyfile(src/"generate.py", dest/"generate.py")
            t = time.monotonic()
            status = execute(dest)
            if not status["ok"]:
                raise RuntimeError(status["stderr"])
            elapsed = time.monotonic()-t
            p = dest / "frames.npy"
            verify(p, dest/"first_frame.png", json.loads((dest/"task_spec.json").read_text()))
            original = np.load(src/"frames.npy", mmap_mode="r")
            regenerated = np.load(p, mmap_mode="r")
            equal = sum(np.array_equal(x, y) for x, y in zip(original, regenerated, strict=True))
            checks[i] = dict(seconds=round(elapsed, 4), equal=equal, frames=len(original),
                             source_sha256=sha(src/"generate.py"), original_sha256=sha(src/"frames.npy"),
                             replay_sha256=sha(p))
    return checks


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("run", type=Path)
    cli.add_argument("--save", default="replay.json")
    args = cli.parse_args()
    result = replay(args.run)
    dump(args.run / args.save, result)
    print(result)
