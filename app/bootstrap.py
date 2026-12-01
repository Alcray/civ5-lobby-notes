"""Connect the game during installation, or once the active game has exited."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import errno
import os
from pathlib import Path
import subprocess
import sys
import time

from app.setup import read_paths, run_bridge, save_paths


GAME_IMAGES = {"civilizationv.exe", "civilizationv_dx11.exe", "civilizationv_tablet.exe",
               "civilizationv_vulkan.exe"}
GAME_STARTED = "Закройте Civilization V и повторите настройку интеграции"
POLL_SECONDS = 2


def game_running():
    """Read the Windows process list without opening any game handle or window."""
    if os.name != "nt":
        return False

    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    snapshot = kernel.CreateToolhelp32Snapshot
    snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    snapshot.restype = wintypes.HANDLE
    first, advance = kernel.Process32FirstW, kernel.Process32NextW
    for fn in (first, advance):
        fn.argtypes = (wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
        fn.restype = wintypes.BOOL
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    handle = snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        available = first(handle, ctypes.byref(entry))
        while available:
            if entry.szExeFile.casefold() in GAME_IMAGES:
                return True
            available = advance(handle, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(ctypes.get_last_error())
        return False
    finally:
        close(handle)


@contextmanager
def _lock(directory, name, timeout):
    """The OS releases the byte lock if a helper crashes or Windows shuts down."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / name).open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            def acquire():
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            def acquire():
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        until = time.monotonic() + timeout
        while True:
            try:
                acquire()
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= until:
                    yield False
                    return
                time.sleep(0.05)
        yield True


def _launch_worker():
    if getattr(sys, "frozen", False):
        command = [sys.executable, "--finish-pending"]
    else:
        command = [sys.executable, str(Path(__file__).with_name("main.py")), "--finish-pending"]
    # The installer only waits for this launch. The child owns no console window.
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _finish_attempt(directory, paths, error=None):
    paths.pop("pending_connect", None)
    paths.pop("connection_error", None)
    if error is not None:
        paths["connection_error"] = str(error)
    else:
        paths["connected"] = True
    save_paths(directory, paths)
    return int(error is not None)


def _attempt(directory, paths, start_worker):
    try:
        if not (Path(paths["game"]) / "CivilizationV.exe").is_file():
            raise OSError("Игра не найдена. Укажите папку с CivilizationV.exe в «Подключение игры».")
        if not (Path(paths["user"]) / "config.ini").is_file():
            raise OSError("Не найден config.ini. Запустите Civ V один раз или выберите папку профиля в «Подключение игры».")
        defer = game_running()
        if not defer:
            try:
                run_bridge(paths, False)
            except OSError as error:
                # Civ can start after the snapshot. The installer script checks again
                # just before planning any game-file changes.
                if GAME_STARTED not in str(error):
                    raise
                defer = True
        if not defer:
            return _finish_attempt(directory, paths)
        if not paths.get("pending_connect"):
            paths["pending_connect"] = True
            paths.pop("connection_error", None)
            save_paths(directory, paths)
        if start_worker:
            with _lock(directory, "worker.lock", 0) as idle:
                if idle:
                    _launch_worker()
        return 0
    except (OSError, subprocess.SubprocessError) as error:
        return _finish_attempt(directory, paths, error)


def auto_connect(directory: Path):
    with _lock(directory, "connection.lock", 130) as acquired:
        if not acquired:
            return 1
        return _attempt(directory, read_paths(directory), start_worker=True)


def finish_pending(directory: Path):
    # Only one worker can wait for this user's game. Acquire after the launcher
    # has released its brief existence probe.
    with _lock(directory, "worker.lock", 1) as owner:
        if not owner:
            return 0
        while True:
            with _lock(directory, "connection.lock", 130) as acquired:
                if not acquired:
                    return 1
                paths = read_paths(directory)
                if not paths.get("pending_connect"):
                    return 0
                result = _attempt(directory, paths, start_worker=False)
                if result or not paths.get("pending_connect"):
                    return result
            time.sleep(POLL_SECONDS)


def cancel_pending(directory: Path):
    """Allow uninstall or manual setup to cancel and wait out a previous worker."""
    if not (directory / "paths.json").exists():
        return
    with _lock(directory, "connection.lock", 130) as acquired:
        if not acquired:
            raise OSError("Не удалось дождаться завершения настройки игры.")
        paths = read_paths(directory)
        if paths.pop("pending_connect", None):
            save_paths(directory, paths)
    # Wait outside the transaction so the worker can observe the cancellation.
    with _lock(directory, "worker.lock", POLL_SECONDS + 5) as done:
        if not done:
            raise OSError("Не удалось остановить отложенное подключение игры.")
