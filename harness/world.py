"""Case-local edit, probe, run and visual inspection tools. Never expose a stale candidate."""
import hashlib
import json
import re
import shutil
from pathlib import Path

import numpy as np
from PIL import Image

from . import prompts
from .runtime import execute


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def image(root, path):
    return dict(png=str(path.relative_to(root)), sha256=sha(path))


def message(text, *images):
    return dict(role="user", content=[dict(type="input_text", text=text), *images])


def verify(path, first, spec):
    if path.is_symlink() or not path.is_file():
        raise ValueError("No complete output. Call artifact_io.save(frames, '.') from generate.py.")
    frames = np.load(path, mmap_mode="r", allow_pickle=False)
    if frames.dtype != np.uint8 or frames.shape != (spec["frames"], spec["height"], spec["width"], 3):
        raise ValueError("Invalid frame array")
    if not np.array_equal(frames[0], np.asarray(Image.open(first).convert("RGB"))):
        raise ValueError("Initial RGB mismatch")


class World:
    @classmethod
    def resume(cls, root, history):
        state = cls.__new__(cls)
        state.root, state.work = root, root/"workspace"
        state.first = state.work/"first_frame.png"
        state.program = state.work/"generate.py"
        state.spec = json.loads((state.work/"task_spec.json").read_text())
        state.history, state.candidate = history, None
        state.inputs = {p: sha(p) for p in (state.first, state.work/"prompt.txt", state.work/"task_spec.json",
                                             state.work/"GENERATION_RULES.md")}
        if (state.work/"texture.png").exists():
            state.inputs[state.work/"texture.png"] = sha(state.work/"texture.png")
        return state

    def __init__(self, src: Path, root: Path, width: int, texture=False, spatial=False):
        self.root, self.work = root, root / "workspace"
        self.work.mkdir(parents=True)
        self.program = self.work / "generate.py"
        self.candidate = None
        self.first = self.work / "first_frame.png"
        self.spec = dict(width=width, height=720, frames=120, fps=24)
        Image.open(src/"first_frame.png").convert("RGB").resize((width, 720), Image.Resampling.LANCZOS).save(self.first)
        task = (src / "prompt.txt").read_text().strip()
        (self.work / "prompt.txt").write_text(task)
        rules = prompts.RULES.format(**self.spec, seconds=self.spec["frames"]/self.spec["fps"])
        if texture:
            from .texture import EXCEPTION
            rules += EXCEPTION
        if spatial:
            rules += prompts.SPATIAL
        (self.work / "GENERATION_RULES.md").write_text(rules)
        dump(self.work / "task_spec.json", self.spec)
        request = (f"{prompts.SESSION}\n\n--- prompt.txt ---\n{task}\n\n--- GENERATION_RULES.md ---\n{rules}"
                   f"\n\n--- task_spec.json ---\n{json.dumps(self.spec)}")
        self.history = [dict(role="system", content=prompts.TOOLS), message(request, image(root, self.first))]
        self.inputs = {p: sha(p) for p in self.work.iterdir()}

    def inspect(self, value, log):
        selections = json.loads(value)
        if not isinstance(selections, list) or not 1 <= len(selections) <= 8:
            raise ValueError("Use an array of 1 to 8 images")
        images = []
        for i, item in enumerate(selections):
            source = item["source"] if isinstance(item, dict) else item
            if isinstance(source, int):
                if self.candidate is None or not 0 <= source < self.spec["frames"]:
                    raise ValueError("No such current candidate frame")
                frame = np.load(self.candidate / "frames.npy", mmap_mode="r")[source]
                im = Image.fromarray(frame)
            else:
                path = (self.work / source).resolve(strict=True)
                if not path.is_relative_to(self.work.resolve()) or path.stat().st_size > 32 << 20:
                    raise ValueError("Image must be in the workspace and under 32 MiB")
                im = Image.open(path, formats=("PNG", "JPEG"))
                if im.width * im.height > 8_000_000:
                    raise ValueError("Preview too large")
                im = im.convert("RGB")
            if isinstance(item, dict):
                x, y, w, h = item["box"]
                if not (0 <= x < w <= im.width and 0 <= y < h <= im.height):
                    raise ValueError(f"Crop exceeds image bounds {im.size}")
                im = im.crop((x, y, w, h))
            dest = log / f"view-{i}.png"
            im.save(dest)
            images.append(image(self.root, dest))
        return images

    def act(self, text, log):
        header, _, body = text.lstrip().partition("\n")
        header = header.strip()
        if header != "EDIT PATCH":
            body = re.sub(r"^```(?:python|json|py)?\s*\n(.*)\n```$", r"\1", body.strip(), flags=re.S)
        event = dict(action=header, ok=True, feedback="", images=[])
        try:
            if header in ("EDIT", "EDIT PATCH"):
                if header == "EDIT PATCH":
                    old, new = body.split("\n===REPLACE===\n")
                    code = self.program.read_text()
                    if not old or code.count(old) != 1:
                        raise ValueError("Patch target must occur exactly once")
                    body = code.replace(old, new)
                if not body or self.program.is_symlink():
                    raise ValueError("Expected Python source")
                self.program.write_text(body.rstrip() + "\n")
                self.candidate = None
                shutil.copyfile(self.program, log / "generate.py")
                event["feedback"] = f"Wrote generate.py ({len(body.splitlines())} lines). Output invalidated."
            elif header == "EXEC":
                probe = bool(body) and body not in ("python generate.py", "python3 generate.py")
                event["action"] = "PROBE" if probe else "EXEC"
                code_hash = sha(self.program) if self.program.exists() else None
                result = self.work / "frames.npy"
                result.unlink(missing_ok=True)
                if not probe:
                    self.candidate = None
                r = execute(self.work, body if probe else None)
                if any(p.is_symlink() or sha(p) != digest for p, digest in self.inputs.items()):
                    raise RuntimeError("Input changed")
                if self.program.is_symlink() or (sha(self.program) if self.program.exists() else None) != code_hash:
                    raise RuntimeError("Program changed outside EDIT")
                event["ok"] = r["ok"]
                event["returncode"] = r["returncode"]
                event["feedback"] = f"Exit {r['returncode']}\n{r['stdout']}\n{r['stderr']}".strip()
                if not probe and r["ok"]:
                    verify(result, self.first, self.spec)
                    result.rename(log / "frames.npy")
                    shutil.copyfile(self.program, log / "generate.py")
                    self.candidate = log
                    event["valid"] = True
                    event["feedback"] += "\nSaved. Format and exact initial RGB passed."
            elif header == "INSPECT":
                event["images"] = self.inspect(body, log)
                event["feedback"] = f"INSPECT {body}"
            elif header == "FINISH":
                if not self.candidate:
                    raise ValueError("No valid output for the current program")
                event["finished"] = True
                event["feedback"] = "Accepted"
            else:
                raise ValueError("Use one of EDIT, EXEC, INSPECT or FINISH as the first line.")
        except (ValueError, KeyError, OSError, TypeError, IndexError) as e:
            event["ok"] = False
            event["feedback"] += f"\n{type(e).__name__}: {e}"
        event["feedback"] = event["feedback"].replace(str(self.work), ".").replace(str(Path.home()), "~")
        if self.program.exists():
            event["program"] = sha(self.program)
            event["lines"] = len(self.program.read_text().splitlines())
        if self.candidate:
            event["candidate"] = self.candidate.name
        return event
