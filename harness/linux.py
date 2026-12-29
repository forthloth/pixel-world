"""Linux worker: preload trusted libraries, enter a private root, drop privileges and filter syscalls."""
from contextlib import contextmanager
import ctypes
import errno
import os
from pathlib import Path
import resource
import shutil
import sys
import tempfile
import termios


@contextmanager
def workspace(work, probe):
    """Keep the original workspace out of the child. Export only data files."""
    if os.geteuid() != 0:
        raise RuntimeError("Linux isolation needs a privileged launcher with chroot and setuid")
    locked = {"first_frame.png", "task_spec.json", "prompt.txt",
              "GENERATION_RULES.md", "generate.py", "artifact_io.py"}
    if (work / "texture.png").is_file():
        locked.add("texture.png")
    if probe:
        locked.add("frames.npy")
    with tempfile.TemporaryDirectory(dir=work.parent, prefix=".jail-") as tmp:
        root = Path(tmp)
        case = root / "case"
        case.mkdir()
        for src in work.iterdir():
            if not src.is_file() or src.is_symlink() or src.name == "frames.npy":
                continue
            dst = case / src.name
            shutil.copyfile(src, dst)
            if src.name not in locked:
                os.chown(dst, 65534, 65534)
        for name in locked:
            (case / name).touch(exist_ok=True)
            (case / name).chmod(0o444)
        root.chmod(0o711)
        case.chmod(0o1777)  # Sticky bit protects the launcher's read-only inputs.
        yield root
        for src in case.iterdir():
            if src.name not in locked and src.is_file() and not src.is_symlink():
                src.replace(work / src.name)


def _filter(lib):
    # Default EPERM. No sockets, process creation, signals to other processes,
    # external executables, device creation, links or changes of privilege.
    calls = """
        read write readv writev close fcntl fstat stat lstat newfstatat statx lseek
        readlink readlinkat
        pread64 pwrite64 openat getdents64 access getcwd mkdir mkdirat
        rename renameat renameat2 unlink unlinkat rmdir ftruncate fsync fdatasync
        brk mmap munmap mprotect mremap msync madvise
        clock_gettime clock_nanosleep gettimeofday nanosleep getrandom
        getpid gettid getuid geteuid getgid getegid getrusage
        futex sched_yield sched_getaffinity rt_sigaction rt_sigreturn rt_sigprocmask
        exit exit_group
    """
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x00050000 | errno.EPERM))
    if not ctx:
        raise RuntimeError("seccomp initialization failed")
    for name in calls.split():
        number = lib.seccomp_syscall_resolve_name(name.encode())
        if number < 0 or lib.seccomp_rule_add(ctx, 0x7fff0000, number, 0):
            raise RuntimeError(f"Unable to allow {name}")
    # CPython sets close-on-exec on handles returned by custom file openers.
    class Compare(ctypes.Structure):
        _fields_ = [("arg", ctypes.c_uint), ("op", ctypes.c_int),
                    ("value", ctypes.c_uint64), ("mask", ctypes.c_uint64)]
    cloexec = Compare(1, 4, termios.FIOCLEX, 0)  # SCMP_CMP_EQ
    ioctl = lib.seccomp_syscall_resolve_name(b"ioctl")
    if lib.seccomp_rule_add_array(ctx, 0x7fff0000, ioctl, 1, ctypes.byref(cloexec)):
        raise RuntimeError("Unable to allow FIOCLEX")
    if lib.seccomp_load(ctx):
        raise RuntimeError("Unable to activate seccomp")
    lib.seccomp_release(ctx)


def isolate(root):
    # No host paths are mounted in the jail. Only preloaded modules are available.
    import cv2
    import numpy as np
    import scipy.ndimage, scipy.interpolate, scipy.optimize, scipy.spatial.transform
    import socket, colorsys, dataclasses, fractions, random, mmap
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageFont

    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    Image.init()
    np.random.default_rng()
    lib = ctypes.CDLL("libseccomp.so.2")
    if len(os.listdir("/proc/self/task")) != 1:
        raise RuntimeError("Expected single-threaded bootstrap")
    resource.setrlimit(resource.RLIMIT_FSIZE, (512 << 20, 512 << 20))
    os.closerange(3, os.sysconf("SC_OPEN_MAX"))
    os.chroot(root)
    os.chdir("/case")
    os.setgroups([])
    os.setgid(65534)
    os.setuid(65534)
    if os.getresuid() != (65534,) * 3 or os.getresgid() != (65534,) * 3:
        raise RuntimeError("Unable to drop privileges")
    sys.path.clear()
    tempfile.tempdir = "/case"
    _filter(lib)
