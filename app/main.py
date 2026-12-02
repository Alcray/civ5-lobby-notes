"""Windows entry point for Civ V Lobby Notes."""
from __future__ import annotations

import argparse
import ctypes
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import messagebox

if __package__ in (None, "") and not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.feed import Monitor
from app.bootstrap import auto_connect, cancel_pending, finish_pending, game_running
from app.setup import read_paths, resources, run_bridge, save_paths, setup_window
from app.store import Store
from app.ui import Overlay


def data_directory():
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CivVLobbyNotes"


def already_running():
    if sys.platform != "win32":
        return False
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    create.restype = ctypes.c_void_p
    handle = create(None, False, r"Local\CivVLobbyNotesApp")
    # Keep the handle open for the lifetime of this process.
    return bool(handle) and ctypes.get_last_error() == 183


def safe_to_show():
    try:
        return not game_running()
    except OSError:
        return False


def main_window(only_if_idle=False, start_in_tray=False):
    if only_if_idle and not safe_to_show():
        return
    if already_running():
        if not only_if_idle and not start_in_tray:
            from app.tray import show_existing
            if show_existing():
                return
            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo("Журнал лобби", "Оверлей уже открыт. Его можно выбрать через Alt+Tab.",
                                parent=root)
            root.destroy()
        return
    root = tk.Tk()
    root.withdraw()
    directory = data_directory()
    store = Store(directory / "notes.sqlite3")
    paths = read_paths(directory)
    if paths.get("pending_connect"):
        # Resume a deferred install even if Windows restarted while the game was open.
        threading.Thread(target=finish_pending, args=(directory,), daemon=True).start()
    def setup():
        if "connection" in root.children:
            root.children["connection"].lift()
        else:
            setup_window(root, paths, directory, change_paths)
    ui = Overlay(root, store, on_setup=setup)
    tray = None
    if sys.platform == "win32":
        from app.tray import TrayIcon
        tray_commands = queue.SimpleQueue()
        icon = resources().parent / ("lobby.ico" if getattr(sys, "frozen", False) else "packaging/lobby.ico")
        def queue_tray_command(command):
            tray_commands.put((command, tray.last_anchor))
        tray = TrayIcon(icon, queue_tray_command)
        tray.start()
        def close_panel():
            if tray.registered:
                ui.hide()
            else:
                root.destroy()
        root.protocol("WM_DELETE_WINDOW", close_panel)
        def handle_tray():
            while not tray_commands.empty():
                command, anchor = tray_commands.get()
                if command == "quit":
                    root.destroy()
                    return
                if command == "show":
                    ui.show_at_tray(anchor)
                elif command == "hide":
                    ui.hide()
            root.after(100, handle_tray)
        root.after(100, handle_tray)
    monitor = None
    def change_paths(new):
        nonlocal paths, monitor
        if monitor is not None:
            monitor.finish_observation()
        paths = new
        ui.set_roster([])
        if paths.get("pending_connect"):
            waiting = "Подключение после выхода из Civ V"
        elif paths.get("connection_error") or not paths["connected"]:
            waiting = "Журнал → Подключение игры"
        else:
            waiting = "Ожидание сетевого лобби или матча"
        monitor = Monitor(Path(paths["user"]) / "Logs/Lua.log", store, ui, waiting,
                          on_lobby_ready=lambda: ui.show_at_tray(passive=True))
        monitor.poll()
    change_paths(paths)
    def poll():
        try:
            if paths.get("pending_connect"):
                new = read_paths(directory)
                if new != paths:
                    change_paths(new)
            monitor.poll()
        finally:
            root.after(650, poll)
    root.after(650, poll)
    try:
        root.update_idletasks()
        if only_if_idle and not safe_to_show():
            root.destroy()
            return
        if not start_in_tray or tray is None:
            ui.show_at_tray()
        root.mainloop()
    finally:
        if tray is not None:
            tray.close()
        monitor.finish_observation()
        store.close()


def remove_bridge(quiet=False):
    directory = data_directory()
    try:
        cancel_pending(directory)
        paths = read_paths(directory)
        if not paths["connected"]:
            return 0
        if Path(paths["game"]).exists():
            run_bridge(paths, True)
        paths["connected"] = False
        paths.pop("connection_error", None)
        save_paths(directory, paths)
    except (OSError, subprocess.SubprocessError) as err:
        if not quiet:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Отключение Civ V", str(err), parent=root)
            root.destroy()
        return 1
    return 0


def self_test():
    """Check Tcl, SQLite, decoder and resources without opening a desktop window."""
    from app.feed import decode_line
    if not tk.Tcl().eval("info patchlevel"):
        raise RuntimeError("Tcl unavailable")
    with tempfile.TemporaryDirectory() as tmp:
        db = Store(Path(tmp) / "test.sqlite3")
        try:
            item = decode_line(b"[1.0] LedgerGame: CIV5LN1|roster|game|2,76561198000000005,4D697261")
            if item is None:
                raise RuntimeError("Game record decoder is unavailable")
            db.record("Mira", item.players[0]["steam_id"], "agreed", "")
            if db.lookup("Mira", item.players[0]["steam_id"])["status"] != "agreed":
                raise RuntimeError("SQLite lookup failed")
            for name in ("Install-Bridge.ps1", "Civ5LedgerBridge.xml", "Civ5LedgerBridge.lua"):
                if not (resources() / name).is_file():
                    raise FileNotFoundError(name)
        finally:
            db.close()


def main():
    parser = argparse.ArgumentParser(description="Civ V Lobby Notes")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--remove-bridge", action="store_true")
    options.add_argument("--remove-bridge-quiet", action="store_true")
    options.add_argument("--auto-connect", action="store_true")
    options.add_argument("--finish-pending", action="store_true")
    options.add_argument("--cancel-pending", action="store_true")
    options.add_argument("--start-if-idle", action="store_true")
    options.add_argument("--start-in-tray", action="store_true")
    options.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.remove_bridge or args.remove_bridge_quiet:
        return remove_bridge(quiet=args.remove_bridge_quiet)
    elif args.auto_connect or args.finish_pending or args.cancel_pending:
        try:
            if args.auto_connect:
                return auto_connect(data_directory())
            if args.finish_pending:
                return finish_pending(data_directory())
            cancel_pending(data_directory())
        except OSError:
            return 1
    else:
        main_window(only_if_idle=args.start_if_idle, start_in_tray=args.start_in_tray)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
