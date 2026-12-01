"""Game paths and configuration for the local UI bridge."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, messagebox


def resources():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "integration"


def default_paths():
    docs = Path.home() / "Documents"
    steam = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam"
    if os.name == "nt":
        import winreg
        buf = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:
            docs = Path(buf.value)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
        except OSError:
            pass
    libraries = [steam]
    try:
        vdf = (steam / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8-sig")
        for value in re.findall(r'"path"\s*"([^"]+)"', vdf):
            libraries.append(Path(value.replace("\\\\", "\\")))
    except (OSError, UnicodeError):
        pass
    games = [lib / "steamapps" / "common" / "Sid Meier's Civilization V" for lib in libraries]
    game = next((p for p in games if (p / "Assets" / "UI").is_dir()), games[0])
    return {"game": str(game), "user": str(docs / "My Games" / "Sid Meier's Civilization 5"),
            "connected": False}


def read_paths(data_dir):
    paths = default_paths()
    try:
        saved = json.loads((data_dir / "paths.json").read_text(encoding="utf-8"))
        if isinstance(saved, dict) and all(isinstance(saved.get(k), str)
                                           and saved[k] for k in ("game", "user")):
            paths.update(game=saved["game"], user=saved["user"],
                         connected=saved.get("connected") is True)
            if saved.get("pending_connect") is True:
                paths["pending_connect"] = True
            if isinstance(saved.get("connection_error"), str) and saved["connection_error"]:
                paths["connection_error"] = saved["connection_error"]
    except (OSError, ValueError):
        pass
    return paths


def save_paths(data_dir, paths):
    data_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=data_dir, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(paths, stream, ensure_ascii=False)
        os.replace(tmp, data_dir / "paths.json")
    finally:
        Path(tmp).unlink(missing_ok=True)


def run_bridge(paths, remove):
    script = resources() / "Install-Bridge.ps1"
    if not script.is_file():
        raise OSError("В установке отсутствует Install-Bridge.ps1. Переустановите оверлей.")
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    args = [str(ps), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", str(script), "-GamePath", paths["game"], "-UserPath", paths["user"]]
    if remove:
        args.append("-Uninstall")
    result = subprocess.run(args, capture_output=True, timeout=120,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        output = (result.stderr or result.stdout).decode("utf-8", errors="replace").strip()
        raise OSError(output[:1400] or "Скрипт подключения завершился с ошибкой.")


def setup_window(root, initial, data_dir, on_saved):
    from app.ui import BG, INK, MUTED, _button, _entry, _label
    dialog = tk.Toplevel(root, name="connection")
    dialog.title("Подключение Civilization V")
    dialog.configure(bg=BG, padx=18, pady=15)
    dialog.resizable(True, False)
    dialog.transient(root)
    dialog.attributes("-topmost", bool(root.attributes("-topmost")))
    dialog.columnconfigure(0, weight=1)
    _label(dialog, "Подключение к игре", 16, INK, True).grid(row=0, column=0, columnspan=2, sticky="w")
    intro = ("Закройте Civ V. Подключение добавит модуль к локальному интерфейсу игры "
             "и включит запись Lua.log. Запустите игру после подключения.")
    _label(dialog, intro, 10, MUTED, wraplength=525, justify="left").grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(6, 14))
    inputs = {}
    for row, key, label in [(2, "game", "Папка установки игры (с каталогом Assets)"),
                            (4, "user", "Папка настроек игры (с файлом config.ini)")]:
        _label(dialog, label, 10, INK, True).grid(row=row, column=0, columnspan=2, sticky="w")
        var = tk.StringVar(dialog, value=initial[key])
        inputs[key] = var
        _entry(dialog, textvariable=var, width=48).grid(
            row=row+1, column=0, sticky="ew", ipady=3, pady=(4, 12))
        def choose(field=var):
            start = Path(field.get())
            directory = filedialog.askdirectory(parent=dialog, mustexist=True,
                                                initialdir=str(start) if start.is_dir() else None)
            if directory:
                field.set(directory)
        _button(dialog, "Обзор…", choose).grid(row=row+1, column=1, padx=(8, 0), pady=(4, 12))
    info = tk.StringVar(dialog, value=initial.get("connection_error", ""))
    _label(dialog, textvariable=info, color=MUTED, wraplength=520, justify="left").grid(
        row=6, column=0, columnspan=2, sticky="w")
    actions = tk.Frame(dialog, bg=BG)
    actions.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(9, 0))
    answers = queue.SimpleQueue()
    busy = False

    def apply(remove):
        nonlocal busy
        if busy:
            return
        paths = {key: var.get().strip() for key, var in inputs.items()}
        for key, marker in [("game", "Assets/UI"), ("user", "config.ini")]:
            if not Path(paths[key], marker).exists():
                messagebox.showerror("Проверьте путь", f"В выбранной папке отсутствует {marker}.", parent=dialog)
                return
        busy = True
        paths["connected"] = not remove
        info.set("Отключаю модуль…" if remove else "Подключаю модуль…")
        for widget in actions.winfo_children():
            widget.configure(state="disabled")
        def work():
            try:
                from app.bootstrap import cancel_pending
                cancel_pending(data_dir)
                run_bridge(paths, remove)
                save_paths(data_dir, paths)
                answers.put(None)
            except (OSError, subprocess.SubprocessError) as err:
                answers.put(str(err))
        def finish():
            nonlocal busy
            if answers.empty():
                dialog.after(100, finish)
                return
            error = answers.get()
            busy = False
            for widget in actions.winfo_children():
                widget.configure(state="normal")
            if error:
                info.set("Проверьте пути, закройте игру и повторите подключение.")
                messagebox.showerror("Подключение игры", error, parent=dialog)
                return
            on_saved(paths)
            dialog.destroy()
            messagebox.showinfo("Подключение игры",
                                "Модуль отключён. Ваши отметки сохранены." if remove else
                                "Модуль подключён. Запустите Civ V и откройте сетевое лобби.",
                                parent=root)
        threading.Thread(target=work, daemon=True).start()
        dialog.after(100, finish)
    def close():
        if not busy:
            dialog.destroy()
    dialog.protocol("WM_DELETE_WINDOW", close)
    _button(actions, "Подключить / обновить", lambda: apply(False), True).pack(side="left")
    _button(actions, "Отключить", lambda: apply(True)).pack(side="right")
    dialog.grab_set()
    return dialog
