"""Windows: starting a program whose windows nobody sees.

The Legacy server shows its fatal errors in a message box and waits for a click, also when it runs without a console. Here it gets a
desktop of its own, one that is never on the screen. subprocess cannot name a desktop, so CreateProcessW is called directly.
"""
from __future__ import annotations

import ctypes
import functools
import os
import subprocess
from ctypes import wintypes as w
from pathlib import Path

from ..util import NO_WINDOW


@functools.cache
def _desktop() -> str | None:
    """The name of the desktop, which lives as long as this process or one started on it; None where Windows does not allow one."""
    u = ctypes.WinDLL("user32")
    u.CreateDesktopW.restype = w.HANDLE
    return "fivemforge" if u.CreateDesktopW("fivemforge", None, None, 0, 0x01FF, None) else None


class _Startup(ctypes.Structure):
    _fields_ = [
        ("cb", w.DWORD),
        ("reserved", w.LPWSTR),
        ("desktop", w.LPWSTR),
        ("title", w.LPWSTR),
        ("place", w.DWORD * 7),
        ("flags", w.DWORD),
        ("show", w.WORD),
        ("reserved2", w.WORD),
        ("reserved3", ctypes.c_void_p),
        ("stdin", w.HANDLE),
        ("stdout", w.HANDLE),
        ("stderr", w.HANDLE),
    ]


class _Info(ctypes.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class Program:
    """The part of subprocess.Popen that Child uses."""

    def __init__(self, argv: list[str], cwd: Path, env: dict | None, console: bool):
        import msvcrt
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        ends = [os.pipe() for _ in range(3)]  # (read, write) of stdin, stdout, stderr
        theirs = [ends[0][0], ends[1][1], ends[2][1]]
        for fd in theirs:
            os.set_inheritable(fd, True)
        start = _Startup(cb=ctypes.sizeof(_Startup), desktop=_desktop(), flags=0x100,  # STARTF_USESTDHANDLES
                         **{name: msvcrt.get_osfhandle(fd) for name, fd in zip(("stdin", "stdout", "stderr"), theirs, strict=True)})
        block = ctypes.create_unicode_buffer("".join(f"{a}={b}\0" for a, b in sorted((env or os.environ).items())) + "\0")
        info = _Info()
        ok = k.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(argv)), None, None, True, NO_WINDOW | 0x400,  # unicode env
                              block, str(cwd), ctypes.byref(start), ctypes.byref(info))
        error = ctypes.get_last_error()
        for fd in theirs:
            os.close(fd)
        self.stdin, self.stdout, self.stderr = open(ends[0][1], "wb"), open(ends[1][0], "rb"), open(ends[2][0], "rb")
        if not console or not ok:
            self.stdin.close()
        if not ok:
            self.stdout.close()
            self.stderr.close()
            raise OSError(None, ctypes.FormatError(error).strip(), str(argv[0]), error)
        k.CloseHandle(w.HANDLE(info.thread))
        self._k, self._handle, self.pid, self.returncode = k, info.process, info.pid, None

    def poll(self) -> int | None:
        return self._ended(0)

    def wait(self, timeout: float) -> int:
        code = self._ended(int(timeout * 1000))
        if code is None:
            raise subprocess.TimeoutExpired(self.pid, timeout)
        return code

    def _ended(self, ms: int) -> int | None:
        if self.returncode is None and self._k.WaitForSingleObject(w.HANDLE(self._handle), ms) == 0:
            code = w.DWORD()
            self._k.GetExitCodeProcess(w.HANDLE(self._handle), ctypes.byref(code))
            self.returncode = code.value
        return self.returncode

    def __del__(self):
        if getattr(self, "_handle", None):
            self._k.CloseHandle(w.HANDLE(self._handle))
