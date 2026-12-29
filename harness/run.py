"""Run one independent model session at a time per task (Algorithm 1)."""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .client import call
from .prompts import AGENT, FUNCTIONS
from .texture import TOOL, create
from .world import World, dump, message, sha, verify


def restore(root, settings):
    """Resume an interrupted request, retaining the incomplete request separately."""
    dirs = sorted(root.glob("[0-9][0-9][0-9]"))
    pending = dirs[-1]
    if len(dirs) < 2 or (pending / "response.json").exists():
        raise ValueError("Restore requires a saved, unanswered request after a complete event")
    events = [json.loads((d/"event.json").read_text()) for d in dirs[:-1]]
    last = events[-1]
    request = json.loads((pending/"input.json").read_text())
    if not all(request[k] == v for k, v in settings.items()):
        raise ValueError("Restore settings changed")
    world = World.resume(root, request["input"])
    if sha(world.program) != last["program"]:
        raise ValueError("Refusing to resume a different source")
    if last.get("candidate"):
        world.candidate = root/last["candidate"]
        verify(world.candidate/"frames.npy", world.first, world.spec)
    interrupted = root / ("interrupted-" + pending.name)
    pending.rename(interrupted)
    dump(interrupted/"status.json", {"status": "incomplete, usage unknown", "after": last["index"],
                                    "resumed": datetime.now(timezone.utc).isoformat()})
    return world, last["index"], sum(e.get("usage", {}).get("output", 0) for e in events), last["end_s"]


def interact(world, rec, dest, mode, texture=False):
    if mode == "text":
        rec.update(world.act(rec["output"], dest))
        world.history.extend([dict(role="assistant", content=rec["output"]),
                              message(rec["feedback"], *rec["images"])])
        return
    calls = rec.get("functions", [])
    if rec["output"]:
        world.history.append(dict(role="assistant", content=rec["output"]))
        rec["comment"] = rec["output"]
    if len(calls) != 1:
        rec.update(action="PROTOCOL", ok=False, images=[], feedback="Send exactly one function call.")
        if not calls:
            world.history.append(message(rec["feedback"]))
    else:
        fn = calls[0]
        args = json.loads(fn["arguments"])
        match fn["name"]:
            case "EDIT":
                command = ("EDIT PATCH\n" + args["old"] + "\n===REPLACE===\n" if args["old"] else "EDIT\n") + args["code"]
            case "EXEC":
                command = "EXEC\n" + args["probe"]
            case "INSPECT":
                command = "INSPECT\n" + json.dumps(args["images"])
            case "FINISH":
                command = "FINISH\n" + args["note"]
            case "TEXTURE" if texture:
                command = "TEXTURE\n" + json.dumps(args, ensure_ascii=False)
            case _:
                raise ValueError(fn["name"])
        rec["output"] = command
        if fn["name"] == "TEXTURE":
            rec.update(action="TEXTURE", images=[], **create(world, args))
        else:
            rec.update(world.act(command, dest))
    for fn in calls:
        world.history.extend([fn, dict(type="function_call_output", call_id=fn["call_id"], output=rec["feedback"])])
    if rec["images"]:
        world.history.append(message("Images from INSPECT, in requested order.", *rec["images"]))


def run(args):
    args.out.mkdir(parents=True, exist_ok=args.resume)
    settings = dict(model=args.model, reasoning={"effort": args.effort}, stream=True, store=False)
    if args.mode == "native":
        settings.update(tools=FUNCTIONS, tool_choice="required", parallel_tool_calls=False)
    if args.texture:
        if args.mode != "native":
            raise ValueError("Texture mode requires native tools")
        settings["tools"] = [*FUNCTIONS, TOOL]
    config = {**settings, "attempts": args.attempts, "token_budget": args.budget,
              "call_guard": args.calls, "total_output_guard": args.total}
    if args.spatial:
        config["spatial"] = True
    if args.resume:
        if (args.out/"accepted.json").exists() or json.loads((args.out/"config.json").read_text()) != config:
            raise ValueError("Can only resume an incomplete run with identical configuration")
    else:
        dump(args.out / "config.json", config)
    n = spent = 0
    for k in range(1, args.attempts + 1):
        root = args.out / f"session-{k}"
        if args.resume and k == 1:
            world, n, spent, offset = restore(root, settings)
            total = spent
        else:
            world = World(args.input, root, args.width, texture=args.texture, spatial=args.spatial)
            if args.mode == "native":
                world.history[0]["content"] = AGENT
            total, offset = 0, 0
        start = time.monotonic() - offset
        retries = 0
        while total < args.budget and spent < args.total and n < args.calls:
            n += 1
            dest = root / f"{n:03}"
            dest.mkdir()
            req = {**settings, "input": world.history,
                   "max_output_tokens": min(32768, args.budget-total, args.total-spent)}
            dump(dest / "input.json", req)
            rec = dict(index=n, session=k, started=datetime.now(timezone.utc).isoformat(),
                       start_s=round(time.monotonic()-start, 4))
            call(req, root, rec)
            dump(dest / "response.json", rec)
            tokens = rec.get("usage", {}).get("output", 0)
            spent += tokens
            total += tokens
            if rec.get("error"):
                rec.update(action="API", ok=False, tool_s=0, feedback=rec["error"])
                retries += 1
            else:
                if rec.get("model") != args.model:
                    raise ValueError(f"Unexpected model label {rec.get('model')}")
                t = time.monotonic()
                interact(world, rec, dest, args.mode, args.texture)
                rec["tool_s"] = round(time.monotonic()-t, 4)
                retries = 0
            rec["end_s"] = round(time.monotonic()-start, 4)
            dump(dest / "event.json", rec)
            print(args.out.name, n, rec["action"], rec["ok"], rec["model_s"], rec["tool_s"],
                  rec.get("usage"), rec.get("error", ""), flush=True)
            if rec.get("finished"):
                break
            if retries:
                if retries >= 3 or rec["error"] in ("HTTP 401", "HTTP 403", "HTTP 400"):
                    raise RuntimeError(rec["error"])
                time.sleep(2**retries)
        valid = sorted(root.glob("[0-9]*/frames.npy"))
        if world.candidate:
            dump(args.out / "accepted.json", dict(session=k, first=int(valid[0].parent.name),
                 final=int(world.candidate.name), calls=n, elapsed_s=rec["end_s"],
                 finished=bool(rec.get("finished"))))
            return
        if spent >= args.total or n >= args.calls:
            break
    raise SystemExit("No accepted session")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path, help="directory with first_frame.png and prompt.txt")
    cli.add_argument("out", type=Path, help="new, private run directory outside the repository")
    cli.add_argument("--width", type=int, default=1280)
    cli.add_argument("--model", default="gpt-6.2-sol")
    cli.add_argument("--effort", default="high")
    cli.add_argument("--mode", choices=("native", "text"), default="native")
    cli.add_argument("--resume", action="store_true", help="retry unanswered request in session 1")
    cli.add_argument("--texture", action="store_true", help="enable a single optional appearance asset")
    cli.add_argument("--spatial", action="store_true", help="request a shared 3D event and camera reprojection")
    cli.add_argument("--attempts", type=int, default=5)
    cli.add_argument("--budget", type=int, default=1_000_000)
    cli.add_argument("--calls", type=int, default=80)
    cli.add_argument("--total", type=int, default=100_000)
    run(cli.parse_args())
