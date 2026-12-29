"""Offline text-to-texture worker. The only input on stdin is an image description."""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import sys
import time


def main(weights, repeats):
    task = json.load(sys.stdin)
    start = time.monotonic()
    import torch
    import diffusers
    from diffusers import Flux2KleinPipeline

    free, _ = torch.cuda.mem_get_info()
    if free < 22 * 1024**3:
        raise RuntimeError("Insufficient free GPU memory")
    loaded = time.monotonic()
    pipe = Flux2KleinPipeline.from_pretrained(
        str(weights), torch_dtype=torch.bfloat16, local_files_only=True).to("cuda")
    pipe.set_progress_bar_config(disable=True)
    torch.cuda.synchronize()
    ready = time.monotonic()
    stats = dict(model=weights.name, gpu=torch.cuda.get_device_name(), torch=torch.__version__,
                 diffusers=diffusers.__version__, import_s=round(loaded-start, 4),
                 load_s=round(ready-loaded, 4), seed=1107, steps=4, inference_s=[], hashes=[])
    with torch.inference_mode():
        for i in range(repeats):
            t = time.monotonic()
            image = pipe(prompt=task["description"], width=task["width"], height=task["height"],
                         num_inference_steps=stats["steps"], guidance_scale=1.0,
                         generator=torch.Generator("cpu").manual_seed(stats["seed"])).images[0]
            torch.cuda.synchronize()
            stats["inference_s"].append(round(time.monotonic()-t, 4))
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            stats["hashes"].append(hashlib.sha256(buf.getvalue()).hexdigest())
            if not i:
                first = base64.b64encode(buf.getvalue()).decode()
    stats["peak_mib"] = round(torch.cuda.max_memory_allocated() / 2**20)
    print(json.dumps(dict(metrics=stats, png=first)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("weights", type=Path)
    cli.add_argument("--repeats", type=int, default=1, choices=range(1, 11))
    args = cli.parse_args()
    main(args.weights, args.repeats)
