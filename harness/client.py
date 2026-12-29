"""Stateless Responses transport. Log the visible response, timings and metered usage only."""
import base64
import hashlib
import json
import os
import time
from pathlib import Path
from urllib import error, parse, request


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def encode(body, root):
    def resolve(item):
        data = (root / item["png"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError("Image digest mismatch")
        return {"type": "input_image", "image_url": "data:image/png;base64," + base64.b64encode(data).decode()}

    return json.dumps(
        {**body, "input": [{**m, "content": [resolve(v) if "png" in v else v for v in m["content"]]}
                           if isinstance(m.get("content"), list) else m for m in body["input"]]},
        ensure_ascii=False, separators=(",", ":")).encode()


def call(body, root, record):
    url = os.environ["PW_URL"]
    endpoint = parse.urlparse(url)
    if endpoint.scheme != "https" or not endpoint.hostname or endpoint.username or endpoint.query:
        raise ValueError("Set PW_URL to a trusted HTTPS Responses endpoint")
    key = Path(os.environ["PW_KEY_FILE"]).read_text().strip()
    payload = encode(body, root)
    record["request_sha256"] = hashlib.sha256(payload).hexdigest()
    req = request.Request(url, payload, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json",
        "User-Agent": "PixelExperiment/1.0", "Accept": "text/event-stream"})
    started = time.monotonic()
    result, partial = None, []
    try:
        with request.build_opener(NoRedirect).open(req, timeout=420) as response:
            if response.headers.get_content_type() == "application/json":
                result = json.load(response)
            else:
                for line in response:
                    if not line.startswith(b"data:") or not line[5:].strip().startswith(b"{"):
                        continue
                    event = json.loads(line[5:])
                    kind = event.get("type")
                    if kind == "response.output_text.delta":
                        record.setdefault("first_visible_s", round(time.monotonic() - started, 4))
                        partial.append(event["delta"])
                    if kind == "response.function_call_arguments.delta":
                        record.setdefault("first_visible_s", round(time.monotonic() - started, 4))
                    if kind in ("response.completed", "response.incomplete", "response.failed"):
                        result = event.get("response")
                        break
                    if kind == "error":
                        break
    except error.HTTPError as ex:
        record["error"] = f"HTTP {ex.code}"
    except (OSError, ValueError, EOFError) as ex:
        record["error"] = type(ex).__name__
    finally:
        record["model_s"] = round(time.monotonic() - started, 4)
    record["output"] = "".join(partial)
    if not result:
        record.setdefault("error", "incomplete stream")
        return
    record["model"] = result.get("model")
    record["status"] = result.get("status")
    text = "".join(c["text"] for m in result.get("output", []) if m["type"] == "message"
                   for c in m["content"] if c["type"] == "output_text")
    record["output"] = text or record["output"]
    if result.get("usage"):
        usage = result["usage"]
        record["usage"] = dict(input=usage["input_tokens"], output=usage["output_tokens"],
                               cached=(usage.get("input_tokens_details") or {}).get("cached_tokens"),
                               reasoning=(usage.get("output_tokens_details") or {}).get("reasoning_tokens"))
    actions = [{k: m[k] for k in ("type", "call_id", "name", "arguments")}
               for m in result.get("output", []) if m["type"] == "function_call"]
    if actions:
        record["functions"] = actions
    if result.get("status") != "completed" or not (record["output"] or actions):
        record["error"] = result.get("status") or "no output"
