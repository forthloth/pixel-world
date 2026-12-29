"""Run `python audit.py /path/to/pixel-world` with numpy, opencv-python and Pillow.

Use the PixelWorld checkout at 2c9f00d2a230dfc842b847f04a611b579c981475.
Measurements and sample frames are written beside this script.
"""
from hashlib import sha1, sha256
import json
from pathlib import Path
import sys
import time
from types import ModuleType
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
CHECKOUT = Path(sys.argv[1]) if __name__ == "__main__" and len(sys.argv) > 1 else HERE.parent.parent / "pixel-world"
ROOT = CHECKOUT / "docs"
FRAMES = [0, 34, 45, 60, 74, 88, 100, 119]


def load(name, blob, movie, width):
    source = ROOT / "code" / (name + ".py")
    text = source.read_bytes()
    assert sha1(f"blob {len(text)}\0".encode() + text).hexdigest() == blob
    cap = cv2.VideoCapture(str(ROOT / "media" / (movie + ".mp4")))
    ok, raw = cap.read()
    assert ok
    cap.release()
    frame = cv2.resize(raw, (width, 720), interpolation=cv2.INTER_CUBIC)
    mod = ModuleType(name)
    mod.__file__ = str(source)
    with patch.dict(sys.modules, {"artifact_io": ModuleType("artifact_io")}), \
         patch.object(Image, "open", return_value=Image.fromarray(frame[:, :, ::-1])):
        exec(compile(text, str(source), "exec"), mod.__dict__)
    return mod


def sample_ball():
    b = load("astra_piq_0019", "dd33f9151e01647777cf2a94bf3c9f6e481e7bed", "astra_piq_19", 1280)
    times = {key:float(getattr(b, key)) for key in ("t1", "t2", "t3", "t4", "stop")}
    print("ball", times, flush=True)
    return dict(times=times, turn_points=[b.travel(b.t2+x)[2] for x in (-.05, 0, .05)])


def main():
    out = dict(ball=sample_ball())
    arm = load("astra_robojudge_0041", "b77aa1ad009ba8302be517f40a16adc2cae740fe", "astra_robojudge_0041", 1152)
    scene = arm.Scene()
    real_motion = arm.motion
    fixed_hands = real_motion(0)[1]

    def frozen(t):
        fruit, _, h, carry = real_motion(t)
        return fruit, fixed_hands, h, carry

    def track(motion):
        values = []
        for t in range(120):
            fruit, hands, _, _ = motion(t)
            center = arm.point(fruit, arm.origin)
            gaps = [np.linalg.norm(arm.point(hand[0], pad)-arm.point(fruit, (x, 450)))
                    for x, hand, pad in zip((511, 610), hands, arm.pads)]
            values.append([*center, *gaps])
        return np.array(values)

    base, test = track(real_motion), track(frozen)
    out.update(centers_identical=bool(np.array_equal(base[:, :2], test[:, :2])),
               max_gap_during_carry=float(base[46:89, 2:].max()),
               min_frozen_gap_during_carry=float(test[46:89, 2:].min()),
               poses=[dict(frame=i,center=base[i,:2].round(2).tolist(),normal=base[i,2:].round(2).tolist(),
                           fixed=test[i,2:].round(2).tolist()) for i in FRAMES])
    print(out, flush=True)
    for mode, motion in [("fixed", frozen), ("normal", real_motion)]:
        arm.motion = motion
        for i in FRAMES:
            frame = scene.render(i)
            thumb = cv2.resize(frame[:, :, ::-1], (448, 280), interpolation=cv2.INTER_AREA)
            cv2.imwrite(str(HERE / f"{mode}-{i}.jpg"), thumb, [cv2.IMWRITE_JPEG_QUALITY, 87])

    # One hand casts two shadows with different blur radii from the same projected mask.
    # Scope the one-entry projection cache to adjacent calls with identical inputs.
    original = arm.shadow
    previous = None
    counts = dict(calls=0, projections=0, hits=0)

    def shared(a, transform, radius):
        nonlocal previous
        counts["calls"] += 1
        if previous is not None and previous[0] is a and np.array_equal(previous[1], transform):
            tmp = previous[2]
            counts["hits"] += 1
        else:
            counts["projections"] += 1
            mat = transform[:2].copy()/4
            mat[:, :2] *= 2
            tmp = cv2.warpAffine(cv2.resize(a, (arm.W//2, arm.H//2), interpolation=cv2.INTER_AREA),
                                 mat, (arm.W//4, arm.H//4))
            previous = (a, transform.copy(), tmp)
        return cv2.resize(arm.gauss(tmp, max(.4, radius*.25)), (arm.W, arm.H))

    baseline, optimized = [], []
    for i in range(120):
        def replay(fn):
            arm.shadow = fn
            t = time.perf_counter()
            pixels = scene.render(i)
            return time.perf_counter() - t, sha256(pixels).digest()

        order = [original, shared] if i % 2 else [shared, original]
        previous = None
        results = {fn: replay(fn) for fn in order}
        assert results[original][1] == results[shared][1], i
        baseline.append(results[original][0])
        optimized.append(results[shared][0])
        if i % 30 == 29:
            print(i + 1, counts, flush=True)
    out["shadow_test"] = dict(**counts, identical_frames=len(baseline), baseline_s=sum(baseline),
                              shared_s=sum(optimized))
    print(out["shadow_test"], flush=True)
    (HERE/"audit.json").write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
