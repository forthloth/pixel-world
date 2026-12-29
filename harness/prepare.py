"""Fetch only benchmark prompts and initial images: python -m harness.prepare OUTPUT.

Physics-IQ, Google DeepMind (CC BY 4.0), public switch frame + base description.
RoboJudge-Bench, HuggingFriends (CC BY-NC 4.0), Shared-50 generation inputs.
No reference continuations, demo captions or generated code enter either case.
"""
import argparse
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

BALL = "https://storage.googleapis.com/physics-iq-benchmark/switch-frames/0019_switch-frames_anyFPS_perspective-left_trimmed-ball-ramp.jpg"
CSV = ("https://raw.githubusercontent.com/google-deepmind/physics-IQ-benchmark/"
       "4d3a79acc3e4c1ed12c8a8824997260762fc1ac1/descriptions/best_practice/descriptions_base.csv")
HF = os.getenv("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
ROBO = HF + "/datasets/HuggingFriends/RoboJudge-Bench/{}/43399a4e50643d23c4d3f387be6a9925b71a0066/shared50/"
JPEG_SHA = "6e08ef103b05fa466b5f9935d12141584bec8a87a63f7f72199470ab024fcbfb"
PNG_SHA = "679f9fa4eddddd0e6cd5f4e14014d612a8d57aa76e5ff29b2ab333195478ebd7"
PROMPT_SHA = {
    "ball": "08a960b71bc0ec2ad22c015ed39536b7f41b7f1b828e3cf561a2b49146d73730",
    "grasp": "9a3a7bdf87de2c32737cfa0fad4f1a0f5d998e70e4a684d8bd36bed70171c8ff",
}
BALL_RGB = {
    "af39cb8d79665b30532f19c20d0fc50c4be98f5813eafcae21a81865aad9d1cc": "macOS sips",
    "bdb269a2f64ccd1617227961a3311c6bb6fa8663a3aadf0f99f03d255430a158": "Pillow",
}


def fetch(url):
    # Row 0019 is within the first 16 KiB of this pinned CSV.
    subset = ["--range", "0-16383"] if url == CSV else []
    with tempfile.TemporaryDirectory() as tmp:
        asset = Path(tmp) / "download"
        subprocess.run(["curl", "-q", "--proto", "=https", "-fsSL", "--retry", "2",
                        "--retry-all-errors", "--max-filesize", str(4 << 20),
                        "--max-time", "90", *subset, "-o", asset, url], check=True)
        return asset.read_bytes()


def check(data, expected):
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected:
        raise ValueError(f"Unexpected SHA-256 {digest}, expected {expected}")


def prepare(case, root):
    dest = root / case
    image, prompt = dest / "first_frame.png", dest / "prompt.txt"
    if any(p.is_symlink() for p in (dest, image, prompt)):
        raise ValueError(f"Refusing symlink in {dest}")
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp)
        if not prompt.exists():
            if case == "ball":
                rows = csv.DictReader(io.StringIO(fetch(CSV).decode()))
                text = next(r["description"] for r in rows if r["scenario"].startswith("0019_"))
            else:
                tasks = map(json.loads, fetch(ROBO.format("raw") + "tasks.jsonl").splitlines())
                text = next(t["generation_prompt"] for t in tasks if t["item_id"] == "common50_0041")
            (stage / prompt.name).write_text(text, encoding="utf-8")
        check((prompt if prompt.exists() else stage / prompt.name).read_bytes().strip(), PROMPT_SHA[case])

        png = image if image.exists() else stage / image.name
        if case == "grasp":
            if not image.exists():
                png.write_bytes(fetch(ROBO.format("resolve") + "init_frames/common50_0041.png"))
            check(png.read_bytes(), PNG_SHA)
            decoder = "original PNG"
        else:
            if not image.exists():
                jpeg = fetch(BALL)
                check(jpeg, JPEG_SHA)
                if sys.platform == "darwin":
                    src = stage / "original.jpg"
                    src.write_bytes(jpeg)
                    subprocess.run(["sips", "-s", "format", "png", src, "--out", png],
                                   check=True, stdout=subprocess.DEVNULL)
                else:
                    Image.open(io.BytesIO(jpeg)).convert("RGB").save(png)
            with Image.open(png, formats=["PNG"]) as im:
                decoder = BALL_RGB.get(hashlib.sha256(im.convert("RGB").tobytes()).hexdigest())
                if not decoder or im.size != (3840, 2160):
                    raise ValueError(f"Unrecognized decoded Physics-IQ image in {png}")

        dest.mkdir(exist_ok=True)
        for path in (prompt, image):
            staged = stage / path.name
            if staged.exists():
                os.link(staged, path)  # Atomic, never replace pre-existing data.
    print(f"{dest} verified ({decoder})")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    root = cli.parse_args().output
    root.mkdir(parents=True, exist_ok=True)
    for case in ("ball", "grasp"):
        prepare(case, root)
