"""Run a single offline Python action using macOS Seatbelt or a Linux jail."""
import ctypes
import json
from pathlib import Path
import resource
import subprocess
import sys
from threading import Thread


def _isolate(probe):
    # Activate after Python starts but before adding the workspace to sys.path.
    # No exec/fork, network, other cases, host credentials or external renderers.
    root = Path.cwd()
    readable = {"/usr/lib", "/System/Library", sys.base_prefix, sys.prefix, str(root)}
    roots = " ".join(f"(subpath {json.dumps(path)})" for path in readable)
    locked = ("first_frame.png", "task_spec.json", "prompt.txt",
              "GENERATION_RULES.md", "generate.py", "artifact_io.py", "texture.png")
    if probe:
        locked += ("frames.npy",)
    files = " ".join(f"(literal {json.dumps(str(root/name))})" for name in locked)
    profile = f"""(version 1)
      (deny default)
      (allow sysctl-read)
      (allow file-read* file-map-executable {roots}
        (literal "/dev/null") (literal "/dev/urandom") (literal "/dev/random"))
      (allow file-write* (subpath {json.dumps(str(root))}))
      (deny file-write* {files})"""
    resource.setrlimit(resource.RLIMIT_FSIZE, (512 << 20, 512 << 20))
    error = ctypes.c_char_p()
    lib = ctypes.CDLL("/usr/lib/libsandbox.dylib")
    if lib.sandbox_init(profile.encode(), 0, ctypes.byref(error)):
        raise RuntimeError(f"Seatbelt initialization failed: {error.value!r}")


def _capture(stream, result, name):
    """Drain each pipe continuously, retaining bounded head and tail bytes."""
    data = b""
    with stream:
        for chunk in iter(lambda: stream.read(16384), b""):
            data += chunk
            if len(data) > 16384:
                data = data[:8100] + b"\n... [truncated] ...\n" + data[-8100:]
    text = data.decode("utf-8", "replace")
    result[name] = text.replace(str(Path.home()), "~")


def execute(work: Path, probe: str | None = None, timeout: int = 150) -> dict:
    """Run generate.py or an inline probe. Unsupported platforms fail closed."""
    if sys.platform not in ("darwin", "linux") or sys.prefix == sys.base_prefix:
        raise RuntimeError("Offline execution requires macOS or Linux and a dedicated venv")
    work = work.resolve(strict=True)
    shim = work / "artifact_io.py"
    shim.unlink(missing_ok=True)
    with shim.open("xb") as f:
        f.write(Path(__file__).with_name(shim.name).read_bytes())
    if sys.platform == "linux":
        from .linux import workspace
        with workspace(work, probe is not None) as root:
            return _launch(root, probe, timeout)
    return _launch(work, probe, timeout)


def _launch(work, probe, timeout):
    env = {"HOME": str(work), "TMPDIR": str(work), "OMP_NUM_THREADS": "1",
           "OPENBLAS_NUM_THREADS": "1", "VECLIB_MAXIMUM_THREADS": "1"}
    cmd = [sys.executable, "-IBu", str(Path(__file__).resolve())]
    if sys.platform == "linux":
        env.update(HOME="/case", TMPDIR="/case")
        cmd.append(str(work))
        work = "/"
    result = {}
    with subprocess.Popen(cmd, cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as proc:
        streams = [Thread(target=_capture, args=(getattr(proc, name), result, name))
                   for name in ("stdout", "stderr")]
        for thread in streams:
            thread.start()
        try:
            with proc.stdin:
                proc.stdin.write(json.dumps(probe).encode())
        except BrokenPipeError:
            pass
        try:
            proc.wait(timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            timed_out = True
        for thread in streams:
            thread.join()
        if timed_out:
            result["stderr"] += f"\nTimeout after {timeout} seconds"
        result.update(returncode=proc.returncode, ok=proc.returncode == 0 and not timed_out)
    return result


if __name__ == "__main__":
    code = json.load(sys.stdin)
    if sys.platform == "linux":
        sys.path.insert(0, str(Path(__file__).parent))
        from linux import isolate
        isolate(sys.argv[1])
    else:
        _isolate(code is not None)
    sys.path.insert(0, str(Path.cwd()))
    name = str(Path.cwd() / "generate.py") if code is None else "<probe>"
    sys.argv[:] = [name]
    if code is None:
        code = Path(name).read_bytes()
    exec(compile(code, name, "exec"), {"__name__": "__main__", "__file__": name})
