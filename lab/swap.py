"""Bookshop #004 ablation. Swap only the printed picture and check raw RGB frames."""
import argparse
import ast
from pathlib import Path
import shutil
import tempfile

import numpy as np

from harness.runtime import execute
from harness.world import dump, sha, verify
from .build import movie, read


SOURCE = "aae8b3d0d1dfa2808ee1f595590c20af400d5b308d8cf945c8aad50dd2318c45"
# Frame numbers are zero-based. The pinned program cuts at 2.38 s and 4.22 s.
SHOTS = {"wide": (0, 58), "replay": (58, 102), "revisit": (102, 120)}


def variant(source, expr):
    tree = ast.parse(source)
    [binding] = [i for i, node in enumerate(tree.body)
                 if isinstance(node, ast.Assign) and ast.unparse(node) == "picture = lighthouse_photo()"]
    # Keep the original draw and all RNG advances before replacing its result.
    insert = ast.parse("Image.fromarray(picture).save('procedural.png')\npicture = " + expr)
    tree.body[binding + 1:binding + 1] = insert.body
    return ast.unparse(tree) + "\n"


def render(base, work, source, texture, expr):
    work.mkdir()
    for name in ("first_frame.png", "task_spec.json", "prompt.txt", "GENERATION_RULES.md"):
        shutil.copyfile(base/"workspace"/name, work/name)
    shutil.copyfile(texture, work/"texture.png")
    (work/"generate.py").write_text(variant(source, expr))
    result = execute(work)
    if not result["ok"]:
        raise RuntimeError(result["stderr"])
    verify(work/"frames.npy", work/"first_frame.png", read(work/"task_spec.json"))
    return np.load(work/"frames.npy", mmap_mode="r")


def diff(x, y):
    return np.any(x != y, axis=-1)


def run(data):
    base = data/"formal/human/session-1"
    first = base/"004"
    hybrid = data/"formal/hybrid/session-1"
    texture = hybrid/"workspace/texture.png"
    if sha(first/"generate.py") != SOURCE or sha(texture) != read(hybrid/"001/event.json")["texture"]["hashes"][0]:
        raise ValueError("This controlled ablation is specific to the recorded bookshop run")
    source = (first/"generate.py").read_text()
    frames = np.load(first/"frames.npy", mmap_mode="r")
    out = data/"swap"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as folder:
        temp = Path(folder)
        swapped = render(base, temp/"swap", source, texture, "np.asarray(Image.open('texture.png').convert('RGB'))")
        # Black/white endpoints identify the visible print, including subpixel edges.
        black = render(base, temp/"black", source, texture, "np.zeros_like(picture)")
        white = render(base, temp/"white", source, texture, "np.full_like(picture, 255)")
        changed, outside = [], []
        for a, b, low, high in zip(frames, swapped, black, white, strict=True):
            delta = diff(a, b)
            changed.append(int(delta.sum()))
            outside.append(int((delta & ~diff(low, high)).sum()))
        # Frame 57 is the last wide frame before the close-up replay.
        y, x = np.where(diff(black[57], white[57]))
        revisit = {name: [int(diff(arr[57], arr[i]).sum()) for i in range(*SHOTS["revisit"])]
                   for name, arr in (("original", frames), ("swapped", swapped))}
        summary = {name: dict(start=a, end_inclusive=b-1, changed_frames=sum(v > 0 for v in changed[a:b]),
                              changed_pixels=sum(changed[a:b])) for name, (a, b) in SHOTS.items()}
        report = dict(source_sha256=SOURCE, texture_sha256=sha(texture),
                      original_sha256=sha(first/"frames.npy"), swapped_sha256=sha(temp/"swap/frames.npy"),
                      changed_pixels=changed, outside_print_pixels=outside,
                      changed_total=sum(changed), total=len(frames)*frames.shape[1]*frames.shape[2],
                      shots=summary, settled_frame=57, settled_print_pixels=len(x),
                      settled_bbox_xyxy_inclusive=list(map(int, (x.min(), y.min(), x.max(), y.max()))),
                      revisit_changed_vs_settled=revisit)
        shutil.copyfile(temp/"swap/procedural.png", out/"procedural.png")
        movie(temp/"swap/frames.npy", out/"swapped.mp4")
        dump(out/"report.json", report)
        print(summary, sum(outside), revisit)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    run(cli.parse_args().data)
