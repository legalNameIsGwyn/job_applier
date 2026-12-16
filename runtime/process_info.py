"""Is another program still running, and when did it start? Used to tell a live run from a crashed one."""

import os
from pathlib import Path


def _windows_kernel():
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    return kernel


def is_alive(pid: int) -> bool:
    """Is a process with this id running right now?"""
    if pid == os.getpid():
        return True
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel = _windows_kernel()
            handle = kernel.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return ctypes.get_last_error() == 5           # access denied: it exists, it is just not ours
            try:
                code = wintypes.DWORD()
                return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
            finally:
                kernel.CloseHandle(handle)
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return True      # can't tell: assume it is running (a run refusing to start is safer than two runs)


def process_start(pid: int) -> float | None:
    """When this process started (seconds since 1970), or None when that can't be found out."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            kernel = _windows_kernel()
            handle = kernel.OpenProcess(0x1000, False, pid)
            if not handle:
                return None
            try:
                times = [wintypes.FILETIME() for _ in range(4)]   # created, exited, kernel, user
                if not kernel.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                    return None
                ticks = (times[0].dwHighDateTime << 32) | times[0].dwLowDateTime   # 100 ns since 1601
                return ticks / 10_000_000 - 11_644_473_600
            finally:
                kernel.CloseHandle(handle)
        stat = Path(f"/proc/{pid}/stat").read_text()
        started_ticks = int(stat.rsplit(")", 1)[1].split()[19])
        boot = next(float(line.split()[1]) for line in Path("/proc/stat").read_text().splitlines() if line.startswith("btime"))
        return boot + started_ticks / os.sysconf("SC_CLK_TCK")
    except Exception:
        return None
