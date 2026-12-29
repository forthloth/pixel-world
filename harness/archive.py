"""Transfer frames losslessly. Run `pack OUTPUT [formal/ball ...]`, then
copy OUTPUT/archive along with the logs and run `restore OUTPUT` there.
"""
import argparse
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pack(raw, packed):
    frames = np.load(raw, mmap_mode="r", allow_pickle=False)
    if frames.dtype != np.uint8 or frames.ndim != 4 or not frames.flags.c_contiguous:
        raise ValueError(f"Expected contiguous uint8 frames at {raw}")
    packed.parent.mkdir(parents=True, exist_ok=True)
    # Adjacent frames often agree across the entire static background.
    delta = np.empty_like(frames, subok=False)
    delta[0] = frames[0]
    np.bitwise_xor(frames[1:], frames[:-1], out=delta[1:])
    with raw.open("rb") as f, NamedTemporaryFile(dir=packed.parent) as tmp:
        header = np.frombuffer(f.read(frames.offset), dtype=np.uint8)
        np.savez_compressed(tmp, header=header, delta=delta, sha256=digest(raw))
        tmp.flush()
        os.link(tmp.name, packed)


def restore(archive, raw, expected):
    raw.parent.mkdir(parents=True, exist_ok=True)
    delta = archive["delta"]
    with NamedTemporaryFile(dir=raw.parent) as tmp:
        tmp.write(archive["header"].tobytes())
        for i, frame in enumerate(delta):
            if i:
                np.bitwise_xor(frame, delta[i-1], out=frame)
            tmp.write(frame)
        tmp.flush()
        if digest(Path(tmp.name)) != expected:
            raise ValueError(f"Failed integrity check for {raw}")
        os.link(tmp.name, raw)


def transfer(root, mode, cases):
    base = root if mode == "pack" else root / "archive"
    suffix = ".npy" if mode == "pack" else ".npz"
    for folder in cases:
        path = (base / folder).resolve()
        path.relative_to(base.resolve())
        for source in sorted(path.rglob(f"session-*/[0-9][0-9][0-9]/frames{suffix}")):
            rel = source.relative_to(base.resolve())
            raw = root / rel.with_suffix(".npy")
            packed = root / "archive" / rel.with_suffix(".npz")
            if mode == "pack" and not packed.exists():
                pack(raw, packed)
            with np.load(packed, allow_pickle=False) as archive:
                expected = str(archive["sha256"])
                if mode == "restore" and not raw.exists():
                    restore(archive, raw, expected)
                elif digest(raw) != expected:
                    raise ValueError(f"Refusing to overwrite mismatching file at {raw}")
            print(rel, packed.stat().st_size, expected, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=["pack", "restore"])
    cli.add_argument("output", type=Path)
    cli.add_argument("cases", nargs="*", default=["."])
    args = cli.parse_args()
    transfer(args.output.resolve(), args.mode, args.cases)
