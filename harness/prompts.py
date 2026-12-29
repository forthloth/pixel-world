"""Appendix A.3 session and contract, with a text protocol for the four actions."""

SESSION = """Generate the RGB video requested in `prompt.txt`, following `GENERATION_RULES.md`. `first_frame.png` is attached visually. Visual image tools are available. Choose your own approach. You must produce the required output artifacts before finishing.

Aim for high-quality output while considering efficiency."""

RULES = """# PixelWorld generation contract v2
- Use only `first_frame.png`, `prompt.txt` and `task_spec.json`. Work inside this workspace. No network, other cases, reference continuations, masks, scores, memory, external AI models, learned weights, external simulation/rendering engines, or subagents.
- Generate {frames} RGB frames at {width} x {height}, {fps} fps, for {seconds:g} seconds. Frame 00 must be pixel-identical to `first_frame.png`.
- You must create `generate.py`, run it, and call `artifact_io.save(frames, case_dir)` at least once before finishing. Finish only after the required output artifacts exist. Keep `generate.py` runnable so it regenerates the submitted RGB video.
- Local Python/numpy/PIL, mathematical geometry, motion, lighting, copying and warping pixels are allowed.
- If you revise the video, save each revised candidate before continuing. Avoid repeated revision without a clear expected improvement; aim for high-quality output while considering efficiency."""

TOOLS = """You are an autonomous pixel programming agent in an offline Python workspace. The working directory contains the supplied files. Python has numpy, scipy, cv2, PIL and artifact_io. Use artifact_io.save(frames, '.') for uint8 RGB arrays (T,H,W,3) or an iterable of frames. No shell, internet, or external tools.

Send exactly one action per response. First line is the command below. Put any body on the following lines without Markdown fences. Wait for the tool result to choose the next action.

EDIT
<complete new contents of generate.py>

EDIT PATCH
<unique old text>
===REPLACE===
<replacement text>

EXEC
Run the current generate.py by sending the single line EXEC. For a temporary Python probe instead, add the Python source on following lines. Each execution is a fresh process. Probes can print measurements or write preview PNGs, but cannot modify generate.py or submit a candidate.

INSPECT
<JSON array of filenames or integer frame indices, up to 8 per call, e.g. ["first_frame.png"] or [0,30,119]. Optional crop via {"source":"first_frame.png","box":[left,top,right,bottom]} as an array item. Frame indices refer to the current saved output.>

FINISH
<brief factual submission note>

Editing invalidates the previous output. A submission requires successful EXEC of the current standalone program. Do not write reasoning or commentary outside these actions."""

AGENT = """You are an autonomous pixel programming agent in an offline Python workspace. Use one tool per turn. The working directory contains the supplied files. Python has numpy, scipy, cv2, PIL and artifact_io. Use artifact_io.save(frames, '.') for uint8 RGB arrays (T,H,W,3) or an iterable of frames. No shell, internet, or external tools. Each execution is a fresh Python process. Editing invalidates the previous output."""

SPATIAL = """
- Shared world experiment: infer geometry from the image. Evaluate a single world-space event as a function of event time. Reuse its exact poses for any replay, and persist the settled state. Use explicit 3D coordinates, perspective cameras with distinct centers, depth-dependent parallax, occlusion and surface contact. Use anatomically grounded articulation for a person and rigid transforms for held objects. Avoid flat image deformation, zoom-only replay or a single homography on the entire image. Keep the shot schedule and projections legible in the source."""


def function(name, help_text, **properties):
    schema = {"type": "object", "properties": properties, "required": list(properties),
              "additionalProperties": False}
    return dict(type="function", name=name, description=help_text, parameters=schema, strict=True)


FUNCTIONS = [
    function("EDIT", "Write generate.py. For a full rewrite set old to the empty string and supply the full source as code. For a patch replace unique old text with code.",
             old={"type": "string"}, code={"type": "string"}),
    function("EXEC", "Use an empty probe string to run generate.py and save a candidate. Otherwise execute a temporary Python probe. Probes can print measurements or write preview PNGs but cannot modify generate.py or submit a candidate.",
             probe={"type": "string"}),
    function("INSPECT", "View up to 8 images. Use a file name such as first_frame.png, a current output frame number (0-119), or {\"source\":\"first_frame.png\",\"box\":[left,top,right,bottom]} for a crop.",
             images={"type": "array", "items": {"anyOf": [
                 {"type": "string"}, {"type": "integer"},
                 {"type": "object", "additionalProperties": False, "required": ["source", "box"],
                  "properties": {"source": {"anyOf": [{"type": "string"}, {"type": "integer"}]},
                                 "box": {"type": "array", "items": {"type": "integer"}}}}]}}),
    function("FINISH", "Submit the current executed program and video with a brief factual note.",
             note={"type": "string"}),
]
