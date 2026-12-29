"""Export an allowlisted, integrity-checked subset of the audit for Cloudflare Pages."""
import argparse
import difflib
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from harness.client import encode
from harness.world import dump, sha


HERE = Path(__file__).parent


def read(path):
    return json.loads(path.read_text())


def movie(path, target):
    source = np.load(path, mmap_mode="r")
    n, h, w, c = source.shape
    assert n == 120 and h == 720 and c == 3 and source.dtype == np.uint8
    args = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-y",
            "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", f"{w}x{h}",
            "-framerate", "24", "-i", "-", "-an", "-pix_fmt", "yuv420p",
            "-vcodec", "libx264", "-threads", "4", "-preset", "fast", "-crf", "15",
            "-movflags", "+faststart", str(target)]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as p:
        with p.stdin:
            for frame in source:
                p.stdin.write(frame)
    if p.returncode:
        raise RuntimeError("Video encoding failed")


def stats(events):
    totals = {}
    for name in ("input", "output", "cached", "reasoning"):
        vals = [e.get("usage", {}).get(name) for e in events]
        totals[name] = sum(vals) if None not in vals else None
    for name in ("model_s", "tool_s"):
        totals[name] = round(sum(e[name] for e in events), 4)
    return dict(calls=len(events), **totals)


def measure(events, root):
    seen = {sha(root/"workspace"/"first_frame.png"): 0}
    repeats = []
    for e in events:
        for im in e.get("images", []):
            digest = im["sha256"]
            if digest in seen:
                repeats.append([seen[digest], e["index"]])
            seen.setdefault(digest, e["index"])
    result = {"same_png": repeats, "failed_actions": [e["index"] for e in events if not e["ok"]]}
    for name, actions in (("prepare", ("INSPECT", "PROBE")), ("edit", ("EDIT", "EDIT PATCH")),
                          ("texture", ("TEXTURE",)), ("exec", ("EXEC",))):
        result[name] = stats([e for e in events if e["action"] in actions])
    # A pasted program inside an invalid text block can still inform the next EDIT.
    for e in events:
        if not e["ok"] and "\nEDIT\n" in e["output"]:
            pasted = e["output"].split("\nEDIT\n", 1)[1].split("\nEXEC", 1)[0].splitlines()
            source = (root/f"{events[-1]['index']:03}"/"generate.py").read_text().splitlines()
            clean = lambda lines: [s for s in lines if s.strip()]
            matches = difflib.SequenceMatcher(None, clean(pasted), clean(source), autojunk=False)
            result["failed_draft_lines"] = {"same": sum(m.size for m in matches.get_matching_blocks()),
                                             "first": len(clean(source)), "prior": len(clean(pasted))}
    return result


def repeats(events):
    """Track only successful writes. A return to a source version is not a time saving."""
    seen, previous, matches = {}, None, []
    for e in events:
        if not e["ok"] or e["action"] not in ("EDIT", "EDIT PATCH"):
            continue
        sha256 = e["program"]
        if sha256 in seen:
            matches.append(dict(index=e["index"], same_as=seen[sha256], unchanged=sha256 == previous))
        seen[sha256] = e["index"]
        previous = sha256
    return matches


def publish(run, dest, entry):
    a = read(run / "accepted.json")
    if a["session"] != 1:
        raise ValueError("This audit expects a single session, never omit a prior failed run.")
    root = run / "session-1"
    events = []
    dest.mkdir(parents=True, exist_ok=True)
    for i in range(1, a["calls"]+1):
        src = root / f"{i:03}"
        out = dest / src.name
        out.mkdir(exist_ok=True)
        req, e = read(src/"input.json"), read(src/"event.json")
        if hashlib.sha256(encode(req, root)).hexdigest() != e["request_sha256"]:
            raise ValueError(f"{src} request mismatch")
        e["note"] = entry["steps"][i-1]
        if e["index"] != i or e.get("model", req["model"]) != req["model"]:
            raise ValueError("Request order or model mismatch")
        for im in e.get("images", []):
            rel = im["png"]
            if not re.fullmatch(r"[0-9]{3}/view-[0-7]\.png", rel) or sha(root/rel) != im["sha256"]:
                raise ValueError("Unverified preview")
            shutil.copyfile(root/rel, dest/rel)
        shutil.copyfile(src/"input.json", out/"input.json")
        events.append(e)
    assert len(events) == len(entry["steps"])
    first = a["first"]
    assert next(e["index"] for e in events if e.get("valid")) == first
    for key in ("first", "final"):
        src = root/f"{a[key]:03}"
        assert sha(src/"generate.py") == events[a[key]-1]["program"]
        shutil.copyfile(src/"generate.py", dest/f"{key}.py")
        if key == "final" and first == a["final"]:
            shutil.copyfile(dest/"first.mp4", dest/"final.mp4")
        else:
            movie(src/"frames.npy", dest/f"{key}.mp4")
    (dest/"workspace").mkdir(exist_ok=True)
    shutil.copyfile(root/"workspace"/"first_frame.png", dest/"workspace"/"first_frame.png")
    for e in events:
        if e.get("texture"):
            texture = root/"workspace"/"texture.png"
            assert sha(texture) == e["texture"]["hashes"][0]
            shutil.copyfile(texture, dest/"texture.png")
    head = dict(id=dest.name, title=entry["title"], benchmark=entry["benchmark"],
                model=req["model"], summary=entry["summary"], first_s=events[first-1]["end_s"],
                **{k: a[k] for k in ("first", "final", "elapsed_s")}, **stats(events))
    replay = read(run/"replay.json")
    report = {**head, **{k: entry[k] for k in ("source", "source_url", "findings", "notes")},
              "effort": req["reasoning"]["effort"], "events": events,
              "prompt": (root/"workspace"/"prompt.txt").read_text(), "before": stats(events[:first]),
              "after": stats(events[first:]), "audit": measure(events[:first], root),
              "repeated_sources": repeats(events), "replay": replay}
    dump(dest/"report.json", report)
    print(dest.name, report["before"], report["audit"])
    return head


def build(data, site):
    site.mkdir(parents=True, exist_ok=True)
    shutil.copytree(HERE/"web", site, dirs_exist_ok=True)
    cases = []
    for entry in read(HERE / "cases.json"):
        rec = publish(data/entry["run"], site/"runs"/entry["id"], entry)
        cases.append(rec)
    dump(site / "runs" / "index.json", dict(cases=cases))
    debug = {}
    for name in ("ball", "grasp"):
        root = data/"native"/name/"session-1"
        records = []
        for src in sorted(root.glob("[0-9][0-9][0-9]")):
            event = src/"event.json"
            records.append(dict(request=read(src/"input.json"), response=read(event) if event.exists()
                                else {"status": "interrupted", "usage": None}))
        debug[name] = dict(image=f"{name}/workspace/first_frame.png", calls=records)
    dump(site / "runs" / "debug.json", debug)
    if any(c["id"] == "human" for c in cases):
        extra = site/"bookshop"
        for name in ("procedural.png", "swapped.mp4", "report.json"):
            shutil.copyfile(data/"swap"/name, extra/name)
        shutil.copyfile(data/"diagnostics.json", extra/"diagnostics.json")
        for name in ("plate.mp4", "plate.json", "plate.py"):
            shutil.copyfile(data/"plate"/name, extra/name)
        shutil.copyfile(HERE/"bookshop"/"close_plate.png", extra/"plate.png")
        plate = read(extra/"plate.json")
        if (plate["source_sha256"] != sha(site/"runs/spatial-flux/final.py")
                or plate["variant_sha256"] != sha(extra/"plate.py")
                or plate["plate"]["sha256"] != sha(extra/"plate.png")):
            raise ValueError("The published close-up differs from the measured replay")
    for p in site.rglob("*"):
        if not p.is_file():
            continue
        if p.stat().st_size >= 25 << 20 or p.suffix in (".npy", ".env"):
            raise ValueError(f"Unpublishable file {p}")
        if p.suffix in (".json", ".html", ".js", ".py") and re.search(
                r"/Users/|/root/|sk-[A-Za-z0-9_]{24,}|Bearer [A-Za-z0-9]", p.read_text()):
            raise ValueError(f"Review possible local data in {p}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("data", type=Path)
    cli.add_argument("site", type=Path)
    args = cli.parse_args()
    build(args.data, args.site)
