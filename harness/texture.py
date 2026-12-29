"""Optional single-use texture call. Only fixed dimensions and text go to the worker."""
import base64
import hashlib
import io
import json
import os
import shlex
import subprocess

from PIL import Image

from .prompts import function

TOOL = function("TEXTURE", "Synthesize one reusable, flat RGB surface texture from a self-contained text description. Returns the path texture.png. No reference image is sent to this tool. Choose landscape, square or portrait.",
                description={"type": "string"}, aspect={"type": "string", "enum": ["landscape", "square", "portrait"]})

EXCEPTION = """
- Appearance experiment: the only exception to the input and model restrictions is one TEXTURE call. Use it once to supply missing surface detail absent from the reference. Choose the surface and describe it yourself. Read the resulting texture.png in generate.py and reuse it across views. Keep motion, camera, contact, lighting, visibility and all other surfaces in code."""


def create(world, args):
    dest = world.work / "texture.png"
    if dest.exists() or dest.is_symlink():
        return dict(ok=False, feedback="texture.png already exists. Reuse it.")
    w, h = {"landscape": (768, 512), "portrait": (512, 768), "square": (640, 640)}[args["aspect"]]
    job = dict(width=w, height=h, description=args["description"])
    try:
        worker = shlex.split(os.environ["PW_TEXTURE_CMD"])
        proc = subprocess.run(worker, input=json.dumps(job), capture_output=True,
                              text=True, timeout=180, check=True)
        result = json.loads(proc.stdout)
        raw = base64.b64decode(result["png"], validate=True)
        digest = hashlib.sha256(raw).hexdigest()
        if digest != result["metrics"]["hashes"][0]:
            raise ValueError("Invalid worker digest")
        with Image.open(io.BytesIO(raw), formats=["PNG"]) as image:
            if image.mode != "RGB" or image.size != (w, h):
                raise ValueError("Unexpected image")
            image.verify()
        with dest.open("xb") as f:
            f.write(raw)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return dict(ok=False, feedback=f"Texture worker failed ({type(exc).__name__})")
    world.inputs[dest] = digest
    return dict(ok=True, feedback=f"Created texture.png ({w}x{h} RGB).", job=job,
                texture=result["metrics"])
