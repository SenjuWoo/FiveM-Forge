"""Programs that end together with the one that started them."""
from __future__ import annotations

import os
import subprocess
import weakref


def tied(proc: subprocess.Popen):
    """Windows: a job object that ends the whole tree when it is closed, also when this process crashes."""
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)

    class Limits(ctypes.Structure):
        _fields_ = [
            ("a", ctypes.c_int64 * 2),
            ("flags", wintypes.DWORD),
            ("b", ctypes.c_size_t * 2),
            ("c", wintypes.DWORD),
            ("d", ctypes.c_size_t),
            ("e", wintypes.DWORD * 2),
            ("io", ctypes.c_uint64 * 6),
            ("mem", ctypes.c_size_t * 4),
        ]

    k.CreateJobObjectW.restype = wintypes.HANDLE
    job = wintypes.HANDLE(k.CreateJobObjectW(None, None))
    lim = Limits()
    lim.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k.SetInformationJobObject(job, 9, ctypes.byref(lim), ctypes.sizeof(lim)) or not k.AssignProcessToJobObject(
        job, wintypes.HANDLE(int(proc._handle))
    ):
        k.CloseHandle(job)
        return None
    return lambda: k.CloseHandle(job)


def with_us(proc: subprocess.Popen) -> subprocess.Popen:
    """The same program, but on Windows it ends with this one, also when somebody ends this one from outside."""
    if os.name == "nt" and (close := tied(proc)):
        weakref.finalize(proc, close)
    return proc
