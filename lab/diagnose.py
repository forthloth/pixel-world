"""Replay a recorded patch without an API call and time a resident texture worker."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import statistics
import subprocess
import tempfile

from harness.world import World, dump, sha
from .build import read, stats


def patch(data):
    session = data/"formal/human/session-1"
    events = [read(session/f"{i:03}/event.json") for i in range(1, 16)]
    with tempfile.TemporaryDirectory(dir=data) as tmp:
        root = Path(tmp)
        w = World(session/"workspace", root, 1280)
        shutil.copyfile(session/"004/generate.py", w.program)
        (root/"result").mkdir()
        e = w.act(events[5]["output"], root/"result")
        if not e["ok"] or sha(w.program) != sha(session/"014/generate.py"):
            raise RuntimeError("The fixed patch and recorded final source differ")
        return dict(patch=6, matches_final=e["program"], repair=stats(events[6:13]),
                    elapsed=round(events[12]["end_s"]-events[6]["start_s"], 4))


def warm(data):
    event = read(data/"formal/hybrid/session-1/001/event.json")
    command = [*shlex.split(os.environ["PW_TEXTURE_CMD"]), "--repeats", "6"]
    result = subprocess.run(command, input=json.dumps(event["job"]), text=True, timeout=180,
                            capture_output=True, check=True)
    m = json.loads(result.stdout)["metrics"]
    return dict(**m, warm_median_s=statistics.median(m["inference_s"][1:]),
                identical=sum(h == event["texture"]["hashes"][0] for h in m["hashes"]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    data = cli.parse_args().data
    cached = data/"diagnostics.json"
    result = dict(patch=patch(data), warm=read(cached)["warm"] if cached.exists() else warm(data))
    dump(data/"diagnostics.json", result)
    print(result)
