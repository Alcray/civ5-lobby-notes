"""Local, Russian-language desktop overlay for Civilization V."""

import ctypes
import os
import queue
import sqlite3
import sys
import threading
import tkinter as tk
import unicodedata
from collections import deque
from ctypes import wintypes
from itertools import islice
from pathlib import Path
from tkinter import messagebox, ttk

from . import flyout
from .store import player_id


BG = "#19201e"
SURFACE = "#222c28"
RAISED = "#2c3832"
LINE = "#405047"
INK = "#f3f0e4"
MUTED = "#b7c2b9"
GOLD = "#e6c888"
DARK = "#1e261f"
FONT = "Segoe UI"
STATES = {
    "leaver": ("Ливер", "#ffd0c3", "#603b34"),
    "agreed": ("Ушёл по договорённости", "#ffe4a9", "#51452c"),
    "stayed": ("Остался до конца", "#c5ecd3", "#304c3a"),
}


def _display_name(name):
    # Keep exact identities for matching. Player-provided controls must not break a row.
    visible = "".join(" " if unicodedata.category(ch) in {"Cc", "Cf", "Zl", "Zp"}
                      and ch not in "\u200c\u200d" else ch for ch in name)
    if not visible.replace("\u200c", "").replace("\u200d", "").strip():
        return "Игрок без видимого ника"
    return " ".join(visible.split())


def _label(parent, text="", size=10, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"),
                    fg=color, bg=parent["bg"], anchor="w", **kw)


def _button(parent, text, command, primary=False, **kw):
    return tk.Button(parent, text=text, command=command, font=(FONT, 9, "bold"),
                     relief="flat", bd=0, highlightthickness=1, highlightcolor=GOLD,
                     highlightbackground=LINE, cursor="hand2", padx=10, pady=5,
                     bg=GOLD if primary else RAISED, fg=DARK if primary else INK,
                     activebackground="#f4dcab" if primary else LINE,
                     activeforeground=DARK if primary else INK, **kw)


def _entry(parent, **kw):
    return tk.Entry(parent, bg=SURFACE, fg=INK, insertbackground=INK,
                    selectbackground=LINE, selectforeground=INK, relief="flat",
                    highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD,
                    font=(FONT, 11), **kw)


def _listen(widget, command):
    if isinstance(widget, tk.Button):
        return
    widget.configure(cursor="hand2")
    widget.bind("<Button-1>", lambda _event: command())
    for child in widget.winfo_children():
        _listen(child, command)


class _Rows(tk.Frame):
    def __init__(self, parent):
        super().__init__(parent, bg=BG)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0, bd=0)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._scroll_state)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = tk.Frame(self.canvas, bg=BG)
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda _: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.window, width=e.width))
        top = self.winfo_toplevel()
        self.wheel_bind = top.bind("<MouseWheel>", self._wheel, add="+")
        self.bind("<Destroy>", lambda e: top.unbind("<MouseWheel>", self.wheel_bind) if e.widget is self else None)

    def _scroll_state(self, start, end):
        if float(start) > 0.0 or float(end) < 1.0:
            self.bar.pack(side="right", fill="y")
        else:
            self.bar.pack_forget()
        self.bar.set(start, end)

    def _wheel(self, event):
        node = self.winfo_containing(event.x_root, event.y_root)
        while node is not None:
            if node is self:
                if self.bar.winfo_ismapped():
                    self.canvas.yview_scroll(-int(event.delta / 120) or (-1 if event.delta > 0 else 1), "units")
                return
            node = node.master

    def clear(self):
        for child in self.body.winfo_children():
            child.destroy()


def _start_hotkey(events, stopped):
    """Own the Windows hotkey queue in this thread. Never intercept game input."""
    from ctypes import windll
    user32 = windll.user32
    registered = user32.RegisterHotKey(None, 1, 0x4000 | 0x0002 | 0x0004, 0x78)  # Ctrl+Shift+F9
    if not registered:
        return
    try:
        events.put("enabled")
        msg = wintypes.MSG()
        while not stopped.wait(0.08):
            while user32.PeekMessageW(ctypes.byref(msg), None, 0x0312, 0x0312, 1):
                events.put("toggle")
    finally:
        user32.UnregisterHotKey(None, 1)


class Overlay:
    DEPARTURE_TIMEOUT_MS = 20_000

    def __init__(self, root, store, on_setup=None):
        self.root, self.store, self.on_setup = root, store, on_setup
        self.roster = []
        self.previous_roster = []
        self.manual = []
        self.tab = "lobby"
        self.pin = tk.BooleanVar(root, value=True)
        self.query = tk.StringVar(root)
        self.source = tk.StringVar(root, value="Ожидание данных лобби")
        self.departures = deque()
        self.alert_player = None
        self.departure_prompt = None
        self.departure_timer = None
        self.open_report = None
        self.open_report_id = None
        self.hotkeys = queue.SimpleQueue()
        self.stopped = threading.Event()
        self.compact = True
        self.fit_id = None
        self.tray_anchor = None
        self.preview = None
        self.preview_timer = None
        self.full_size = (468, 510)
        root.title("Civilization V · Журнал лобби")
        icon = (Path(sys._MEIPASS) / "lobby.ico" if getattr(sys, "frozen", False)
                else Path(__file__).resolve().parents[1] / "packaging" / "lobby.ico")
        if os.name == "nt" and icon.is_file():
            root.iconbitmap(default=str(icon))
        root.configure(bg=BG)
        root.attributes("-topmost", True)
        self.full = tk.Frame(root, bg=BG)
        header = tk.Frame(self.full, bg=BG)
        header.pack(fill="x", padx=16, pady=(12, 7))
        tk.Label(header, text="Журнал лобби", fg=INK, bg=BG, font=("Georgia", 19)).pack(side="left")
        tk.Checkbutton(header, text="Поверх окон", variable=self.pin, command=self._pin,
                       bg=BG, fg=MUTED, activebackground=BG, activeforeground=INK,
                       selectcolor=SURFACE, font=(FONT, 9), bd=0, highlightthickness=0).pack(side="right")
        _button(header, "Компактный вид", lambda: self.set_compact(True)).pack(side="right", padx=(0, 5))
        tabs = tk.Frame(self.full, bg=BG)
        tabs.pack(fill="x", padx=16)
        self.lobby_button = _button(tabs, "Состав", lambda: self._switch("lobby"))
        self.lobby_button.pack(side="left")
        self.journal_button = _button(tabs, "Мои отметки", lambda: self._switch("journal"))
        self.journal_button.pack(side="left", padx=5)
        self.matches_button = _button(tabs, "Матчи", lambda: self._switch("matches"))
        self.matches_button.pack(side="left")
        self.pending_button = _button(tabs, "Без оценки", lambda: self._switch("pending"))
        self.pending_button.pack(side="right")
        self.tab_help = _label(self.full, size=9, color=MUTED, justify="left")
        self.tab_help.pack(fill="x", padx=16, pady=(6, 0))
        self.tab_help.bind("<Configure>", lambda e: self.tab_help.configure(wraplength=max(100, e.width)))
        self.search_box = tk.Frame(self.full, bg=BG)
        _label(self.search_box, "Ник или SteamID", 9, MUTED).pack(side="left", padx=(0, 8))
        self.search_entry = _entry(self.search_box, textvariable=self.query)
        self.search_entry.pack(side="left", fill="x", expand=True, ipady=3)
        self.query.trace_add("write", lambda *_: self._render())
        bottom = tk.Frame(self.full, bg=BG)
        bottom.pack(side="bottom", fill="x", padx=16, pady=(0, 10))
        tk.Frame(bottom, bg=LINE, height=1).pack(fill="x", pady=(0, 7))
        self.source_label = _label(bottom, "", 9, MUTED, textvariable=self.source, justify="left")
        self.source_label.pack(fill="x", pady=(0, 7))
        bottom.bind("<Configure>", lambda e: self.source_label.configure(wraplength=max(280, e.width - 8)))
        actions = tk.Frame(bottom, bg=BG)
        actions.pack(fill="x")
        self.add_button = _button(actions, "Добавить игрока", self._add, True)
        self.add_button.pack(side="left")
        if on_setup:
            _button(actions, "Подключение игры", on_setup).pack(side="right")
        self.rows = _Rows(self.full)
        self.rows.pack(fill="both", expand=True, padx=16, pady=9)
        self.full_alert = tk.Frame(self.full, bg=SURFACE, padx=9, pady=7, highlightbackground=GOLD, highlightthickness=1)
        self.corner = tk.Frame(root, bg=BG, padx=8, pady=4)
        self.corner.pack(fill="both", expand=True)
        corner_header = tk.Frame(self.corner, bg=BG)
        corner_header.pack(fill="x")
        self.corner_title = _label(corner_header, "Журнал лобби", 10, GOLD, True)
        self.corner_title.pack(side="left")
        open_button = _button(corner_header, "Открыть журнал", lambda: self.set_compact(False))
        open_button.configure(padx=6, pady=0)
        open_button.pack(side="right")
        _label(self.corner, textvariable=self.source, size=9, color=MUTED).pack(fill="x")
        self.corner_rows = tk.Frame(self.corner, bg=BG)
        self.corner_rows.pack(fill="x")
        self.corner_alert = tk.Frame(self.corner, bg=SURFACE, padx=5, pady=3,
                                     highlightbackground=GOLD, highlightthickness=1)
        self.alert = self.corner_alert
        root.resizable(False, False)
        self.root.bind("<Control-f>", self._focus_search)
        root.bind("<Destroy>", self._destroyed, add="+")
        if os.name == "nt":
            threading.Thread(target=_start_hotkey, args=(self.hotkeys, self.stopped), daemon=True).start()
            root.after(150, self._hotkey_tick)
        self._render()

    def _destroyed(self, event):
        if event.widget is self.root:
            self.stopped.set()
            self._close_preview()
            self._close_departure_prompt()

    def _close_preview(self):
        if self.preview_timer is not None:
            self.root.after_cancel(self.preview_timer)
            self.preview_timer = None
        if self.preview is not None:
            self.preview.close()
            self.preview = None

    def _update_preview(self):
        if not self.roster:
            self._close_preview()
            return
        rows = [(name, short, color) for _player, name, short, color, _bg in islice(self._ranked(self.roster), 4)]
        self.preview.show(flyout.location(self.root), len(self.roster), rows)

    def show_at_tray(self, anchor=None, *, passive=False):
        """Open at the Explorer activation point, or passively preview a newly joined lobby."""
        if passive:
            if (os.name == "nt" and self.roster
                    and self.root.state() in ("iconic", "withdrawn")):
                self._close_preview()
                self.preview = flyout.LobbyPreview()
                self._update_preview()
                self.preview_timer = self.root.after(15_000, self._close_preview)
            return
        self._close_preview()
        self._close_departure_prompt()
        self.tray_anchor = anchor
        self._position_panel()
        self.root.deiconify()
        self.root.lift()
        # The decoration size is measurable after an initially hidden root maps.
        self.root.after_idle(self._position_panel)

    def hide(self):
        self._close_preview()
        self.root.withdraw()
        if self.alert_player:
            self._popup_departure(self.alert_player)

    def set_compact(self, enabled):
        if self.compact == enabled:
            return
        current_alert = self.alert_player
        if current_alert:
            self._hide_alert()
        self.compact = enabled
        self.root.resizable(not enabled, not enabled)
        if enabled:
            self.full_size = self.root.winfo_width(), self.root.winfo_height()
            self.full.pack_forget()
            self.root.minsize(1, 1)
            self.corner.pack(fill="both", expand=True)
            self.alert = self.corner_alert
        else:
            self.corner.pack_forget()
            self.full.pack(fill="both", expand=True)
            self.root.minsize(396, 305)
            self._position_panel()
            self.alert = self.full_alert
        self._render()
        if current_alert:
            self._show_alert(current_alert)

    def _queue_fit(self):
        if self.compact and self.fit_id is None:
            self.fit_id = self.root.after_idle(self._fit_corner)

    def _fit_corner(self):
        if self.compact and self.root.state() == "normal":
            self._position_panel()
        self.fit_id = None

    def _position_panel(self):
        self.root.update_idletasks()
        where = flyout.location(self.root, self.tray_anchor)
        if self.compact:
            width, height = round(312 * where.scale), self.corner.winfo_reqheight()
        else:
            width, height = self.full_size
        fw, fh = flyout.frame_size(self.root)
        outer_w, outer_h = where.fit(width + fw, height + fh)
        x, y = where.position(outer_w, outer_h)
        # Tk parses the leading '+' as absolute orientation, including "+-1920".
        self.root.geometry(f"{max(1, outer_w-fw)}x{max(1, outer_h-fh)}+{x}+{y}")

    def _open_tab(self, tab):
        self.set_compact(False)
        self._switch(tab)

    def _ranked(self, players):
        ranked = [(p, self.store.lookup(p["name"], p.get("steam_id")) or {}) for p in players]
        # All marked players take precedence over unmarked players in the two compact views.
        ranked.sort(key=lambda item: -1 if item[1].get("annotation")
                    else {"leaver": 0, "agreed": 1, "stayed": 1}.get(item[1].get("status"), 2))
        for player, profile in ranked:
            status = profile.get("status")
            label, color, bg = STATES.get(status, ("Без отметки", MUTED, RAISED))
            short = {"agreed": "По договорённости", "stayed": "Остался"}.get(status, label)
            if profile.get("count"):
                short += f"  {profile['leaver_count']}/{profile['count']}"
            if profile.get("annotation"):
                short, color, bg = profile["annotation"], GOLD, "#51452c"
            yield player, _display_name(player["name"]), short, color, bg

    def _render_corner(self, players, pending):
        for child in self.corner_rows.winfo_children():
            child.destroy()
        self.corner_title.configure(text=f"Игроки · {len(players)}" if players else "Журнал лобби")
        for player, name, short, color, bg in islice(self._ranked(players), 4):
            row = tk.Frame(self.corner_rows, bg=SURFACE, padx=4, pady=1)
            row.pack(fill="x", pady=(1, 0))
            tk.Label(row, text=short, font=(FONT, 8, "bold"), bg=bg, fg=color,
                     padx=4, pady=0).pack(side="right")
            _label(row, name, 9, bold=True, width=1).pack(
                side="left", fill="x", expand=True)
            _listen(row, lambda p=player: self._detail(p))

        links = tk.Frame(self.corner_rows, bg=BG)
        if len(players) > 4 or self.previous_roster or pending:
            links.pack(fill="x", pady=(3, 0))
        if len(players) > 4 or self.previous_roster:
            text = f"Все игроки · {len(players)}" if len(players) > 4 else "Итоги матча"
            button = _button(links, text, lambda: self._open_tab("lobby"))
            button.configure(padx=5, pady=0)
            button.pack(side="left")
        if pending:
            button = _button(links, f"Без оценки · {len(pending)}", lambda: self._open_tab("pending"))
            button.configure(padx=5, pady=0)
            button.pack(side="right")
        self._queue_fit()

    def _pin(self):
        self.root.attributes("-topmost", self.pin.get())

    def _hotkey_tick(self):
        while not self.hotkeys.empty():
            event = self.hotkeys.get()
            if event == "enabled":
                self.root.title("Civilization V · Журнал лобби · Ctrl+Shift+F9")
            elif self.root.state() in ("iconic", "withdrawn"):
                self.show_at_tray()
            else:
                self.hide()
        self.root.after(150, self._hotkey_tick)

    def _focus_search(self, _event):
        self._open_tab("journal")
        self.search_entry.focus_set()
        return "break"

    def set_source(self, text):
        if self.source.get() != text:
            self.source.set(text)
            self._queue_fit()

    def set_roster(self, players):
        players = [dict(p) for p in players if p.get("name")]
        if self.previous_roster or players != self.roster:
            if self.previous_roster:
                self.previous_roster = []
            self.roster = players
            self._render()

    def end_roster(self, remember=True):
        self.previous_roster = self._players() if remember else []
        self.roster = []
        self.manual = []
        self._render()

    def _players(self):
        players = list(self.roster)
        keys = {player_id(p["name"], p.get("steam_id"))[0] for p in players}
        for candidate in self.manual:
            key, _, _ = player_id(candidate["name"], candidate.get("steam_id"))
            if key not in keys:
                keys.add(key)
                players.append(candidate)
        return players

    def _switch(self, tab):
        if self.tab != tab:
            self.rows.canvas.yview_moveto(0)
        self.tab = tab
        self._render()

    def _render(self):
        players = self._players()
        pending = self.store.pending()
        if self.preview is not None:
            self._update_preview()
        if self.compact:
            self._render_corner(players, pending)
            return
        self.lobby_button.configure(text=f"Состав · {len(players)}")
        self.pending_button.configure(text=f"Без оценки · {len(pending)}" if pending else "Без оценки")
        self.tab_help.configure(text={
            "lobby": "Игроки лобби или матча. Нажмите на имя, чтобы открыть карточку.",
            "journal": "Ваши личные отметки. Нажмите на игрока, чтобы исправить или снять отметку.",
            "matches": "Состав сетевых матчей сохраняется автоматически. Выберите матч, чтобы увидеть игроков.",
            "pending": "Игра заметила отключение. Только вы решаете, была ли договорённость.",
        }[self.tab])
        for button, tab in [(self.lobby_button, "lobby"), (self.journal_button, "journal"),
                            (self.matches_button, "matches"), (self.pending_button, "pending")]:
            selected = tab == self.tab
            button.configure(bg=GOLD if selected else RAISED, fg=DARK if selected else INK)
        self.add_button.configure(text="Записать результат" if self.tab == "journal" else "Добавить игрока")
        if self.tab in ("pending", "matches"):
            self.add_button.pack_forget()
        elif not self.add_button.winfo_manager():
            self.add_button.pack(side="left")
        if self.tab == "journal":
            self.search_box.pack(fill="x", padx=16, pady=(9, 0), before=self.rows)
        else:
            self.search_box.pack_forget()
        self.rows.clear()
        if self.tab == "lobby":
            if not players and not self.previous_roster:
                self._empty("Лобби пока пусто", "Подключите игру для автоматического списка или добавьте игрока вручную.")
            for p in players:
                profile = self.store.lookup(p["name"], p.get("steam_id"))
                self._player_row(p, profile)
            if self.previous_roster:
                _label(self.rows.body, "Последний состав матча", 11, GOLD, bold=True).pack(fill="x", pady=(4, 5))
                for player in self.previous_roster:
                    profile = self.store.lookup(player["name"], player.get("steam_id"))
                    self._player_row(player, profile)
        elif self.tab == "journal":
            found = self.store.search(self.query.get().strip())
            if not found:
                if self.query.get().strip():
                    self._empty("Совпадений нет", "Проверьте написание ника или SteamID.")
                else:
                    self._empty("История пока пуста", "Здесь появятся игроки, для которых вы записали результат.")
            for profile in found:
                self._player_row(profile, profile)
        elif self.tab == "matches":
            matches = self.store.matches()
            if not matches:
                self._empty("Матчей пока нет", "Первый состав появится после входа в сетевой матч.")
            for match in matches:
                row = tk.Frame(self.rows.body, bg=SURFACE, padx=10, pady=6)
                row.pack(fill="x", pady=(0, 4))
                state = {"active": "Идёт матч", "closed": "Матч закрыт", "dispersed": "Возможный распад",
                         "interrupted": "Связь с игрой прервалась"}[match["state"]]
                _button(row, "Состав матча", lambda m=match: self._match_detail(m)).pack(side="right")
                _label(row, match["date"], 10, bold=True).pack(fill="x")
                _label(row, f"{state} · других игроков {match['players']}", 9, MUTED).pack(fill="x")
        else:
            if not pending:
                self._empty("Нет выходов без оценки", "Когда игрок отключится от матча, здесь появится его имя.")
            for p in pending:
                row = tk.Frame(self.rows.body, bg=SURFACE, padx=10, pady=6)
                row.pack(fill="x", pady=(0, 4))
                _button(row, "Выбрать отметку…", lambda item=p: self._report(item)).pack(side="right")
                _label(row, _display_name(p["name"]), 11, bold=True).pack(fill="x", expand=True)
                _label(row, p.get("date") or "Выход из игры", 9, MUTED).pack(fill="x")

    def _empty(self, title, hint):
        box = tk.Frame(self.rows.body, bg=SURFACE, padx=16, pady=17)
        box.pack(fill="x")
        _label(box, title, 12, bold=True).pack(fill="x")
        _label(box, hint, 10, MUTED, justify="left", wraplength=322).pack(fill="x", pady=(4, 0))

    def _match_detail(self, match):
        dialog = self._dialog("Состав матча")
        _label(dialog, "Матч от " + match["date"], 13, bold=True).pack(fill="x", padx=14, pady=8)
        rows = _Rows(dialog)
        rows.pack(fill="both", expand=True, padx=14, pady=(0, 10))
        for p in self.store.participants(match["id"]):
            _button(rows.body, _display_name(p["name"]), lambda item=p: self._detail(item),
                    anchor="w").pack(fill="x", pady=(0, 3))
        self._place(dialog, height=330)
        dialog.bind("<Escape>", lambda _: dialog.destroy())

    def _player_row(self, player, profile):
        row = tk.Frame(self.rows.body, bg=SURFACE, padx=10, pady=7, takefocus=1,
                       highlightthickness=1, highlightcolor=GOLD, highlightbackground=SURFACE)
        row.pack(fill="x", pady=(0, 4))
        status = (profile or {}).get("status")
        label, fg, bg = STATES.get(status, ("Без отметки", MUTED, RAISED))
        right = tk.Frame(row, bg=SURFACE)
        right.pack(side="right", padx=(4, 0))
        annotation = (profile or {}).get("annotation")
        if annotation:
            _label(right, annotation, 9, GOLD, True).pack(anchor="e")
        if status or not annotation:
            tk.Label(right, text=label, fg=fg, bg=bg, font=(FONT, 9, "bold"), padx=6, pady=3).pack(anchor="e")
        _label(row, _display_name(player["name"]), 11, bold=True).pack(fill="x")
        details = []
        if profile and profile.get("count"):
            details.append(f"Ливов {profile['leaver_count']} из {profile['count']} отметок")
        if player in self.manual:
            details.append("Добавлен вручную")
        if not details:
            details.append("SteamID" if player.get("steam_id") else "По нику")
        _label(row, "  ·  ".join(details), 9, MUTED).pack(fill="x")
        command = lambda: self._detail(player)
        _listen(row, command)
        row.bind("<Return>", lambda _: command())
        row.bind("<space>", lambda _: command())

    def _dialog(self, title):
        dialog = tk.Toplevel(self.root)
        dialog.withdraw()
        dialog.title(title)
        dialog.configure(bg=BG)
        dialog.attributes("-topmost", self.pin.get())
        if self.root.state() == "normal":
            dialog.transient(self.root)
        return dialog

    def _place(self, dialog, width=413, height=None):
        dialog.update_idletasks()
        height = height or dialog.winfo_reqheight()
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        left, top, right, bottom = flyout.location(self.root, (rx, ry, rx+1, ry+1)).work
        x = self.root.winfo_rootx() + self.root.winfo_width() - width
        y = self.root.winfo_rooty() + 40
        x = max(left, min(x, right - width - 16))
        y = max(top, min(y, bottom - height - 45))
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        dialog.minsize(min(width, 370), min(height, 310))
        dialog.deiconify()
        dialog.lift()

    def _add(self):
        dialog = self._dialog("Добавить игрока" if self.tab != "journal" else "Записать результат")
        body = tk.Frame(dialog, bg=BG, padx=16, pady=14)
        body.pack(fill="both", expand=True)
        _label(body, "Ник игрока", 10, bold=True).pack(fill="x")
        name_entry = _entry(body)
        name_entry.pack(fill="x", ipady=4, pady=(3, 10))
        _label(body, "SteamID64, если известен", 10, bold=True).pack(fill="x")
        steam_entry = _entry(body)
        steam_entry.pack(fill="x", ipady=4, pady=(3, 3))
        _label(body, "Без SteamID одинаковые ники будут совпадать.", 9, MUTED).pack(fill="x")
        error = _label(body, "", 9, "#ffd0c3")
        error.pack(fill="x")
        journal = self.tab == "journal"

        def accept():
            try:
                _, name, sid = player_id(name_entry.get(), steam_entry.get())
            except ValueError as exc:
                error.configure(text=str(exc), wraplength=355)
                return
            player = {"name": name, "steam_id": sid or None}
            if journal:
                dialog.destroy()
                self._editor(player)
            else:
                if player not in self.manual and player not in self.roster:
                    self.manual.append(player)
                dialog.destroy()
                self._switch("lobby")
        _button(body, "Дальше" if journal else "Добавить в лобби", accept, True).pack(anchor="e", pady=(4, 0))
        self._place(dialog)
        name_entry.focus_set()
        dialog.bind("<Return>", lambda _: accept())
        dialog.bind("<Escape>", lambda _: dialog.destroy())

    def _detail(self, player):
        dialog = self._dialog("Карточка игрока")
        body = tk.Frame(dialog, bg=BG, padx=14, pady=12)
        body.pack(fill="both", expand=True)
        _label(body, _display_name(player["name"]), 15, bold=True).pack(fill="x")
        _label(body, player.get("steam_id") or "По нику · одинаковые ники совпадают", 9, MUTED).pack(fill="x")
        actions = tk.Frame(body, bg=BG)
        actions.pack(fill="x", pady=10)
        _button(actions, "Записать результат", lambda: self._editor(player, on_saved=history), True).pack(side="left")
        _button(actions, "Пометка", lambda: self._annotation_editor(player, history)).pack(side="left", padx=4)
        if player in self.manual:
            def remove():
                if player in self.manual:
                    self.manual.remove(player)
                dialog.destroy()
                self._render()
            _button(actions, "Убрать из лобби", remove).pack(side="right")
        rows = _Rows(body)
        rows.pack(fill="both", expand=True)

        def history():
            if not dialog.winfo_exists():
                return
            rows.clear()
            profile = self.store.lookup(player["name"], player.get("steam_id"))
            entries = self.store.history(profile["key"]) if profile else []
            if profile and profile.get("annotation"):
                _label(rows.body, profile["annotation"], 11, GOLD, True).pack(fill="x")
                if profile["annotation_details"]:
                    _label(rows.body, profile["annotation_details"], 10, justify="left",
                           wraplength=320).pack(fill="x", pady=(0, 8))
            elif not entries:
                _label(rows.body, "У этого игрока ещё нет записей.", 10, MUTED).pack(fill="x", pady=8)
            for item in entries:
                row = tk.Frame(rows.body, bg=SURFACE, padx=9, pady=7)
                row.pack(fill="x", pady=(0, 5))
                title, fg, _ = STATES.get(item["status"], ("Без отметки", INK, SURFACE))
                _button(row, "Изменить…", lambda entry=item: self._editor(player, entry=entry, on_saved=history)).pack(side="right")
                _label(row, title, 10, fg, True).pack(fill="x")
                _label(row, str(item["date"]), 9, MUTED).pack(fill="x")
                if item.get("note"):
                    _label(row, item["note"], 10, justify="left", wraplength=245).pack(fill="x", pady=(3, 0))
        history()
        self._place(dialog, height=376)
        dialog.bind("<Escape>", lambda _: dialog.destroy())

    def _annotation_editor(self, player, refresh):
        name, sid = player["name"], player.get("steam_id")
        profile = self.store.lookup(name, sid) or {}
        dialog = self._dialog("Личная пометка")
        body = tk.Frame(dialog, bg=BG, padx=14, pady=12)
        body.pack(fill="both", expand=True)
        _label(body, _display_name(name), 14, bold=True).pack(fill="x")
        _label(body, "Пометка в лобби · до 24 символов", 10, MUTED).pack(fill="x", pady=(8, 2))
        label = _entry(body)
        label.pack(fill="x")
        label.insert(0, profile.get("annotation", ""))
        _label(body, "Подробности", 10, MUTED).pack(fill="x", pady=(8, 2))
        details = tk.Text(body, height=4, wrap="word", bg=SURFACE, fg=INK, insertbackground=INK)
        details.pack(fill="x")
        details.insert("1.0", profile.get("annotation_details", ""))
        error = _label(body, "", 9, "#ffd0c3")
        error.pack(fill="x")

        def save(clear=False):
            try:
                self.store.set_annotation(name, sid, "" if clear else label.get(),
                                          "" if clear else details.get("1.0", "end-1c"))
            except (ValueError, sqlite3.Error) as exc:
                error.configure(text=str(exc))
                return
            dialog.destroy()
            self._render()
            refresh()

        _button(body, "Сохранить", save, True).pack(side="left")
        if profile.get("annotation"):
            _button(body, "Убрать пометку", lambda: save(True)).pack(side="right")
        self._place(dialog)
        label.focus_set()
        dialog.bind("<Escape>", lambda _: dialog.destroy())

    def notify_departure(self, player):
        self._render()
        if player["id"] in (self.open_report_id, (self.alert_player or {}).get("id")) or any(
                item["id"] == player["id"] for item in self.departures):
            return
        self.departures.append(dict(player))
        self._next_report()

    def _next_report(self):
        if self.open_report is not None or self.alert_player is not None:
            return
        pending_ids = {p["id"] for p in self.store.pending()}
        while self.departures:
            player = self.departures.popleft()
            if player["id"] in pending_ids:
                self._show_alert(player)
                return

    def _hide_alert(self):
        self._close_departure_prompt()
        if self.departure_timer is not None:
            self.root.after_cancel(self.departure_timer)
            self.departure_timer = None
        self.alert.pack_forget()
        for child in self.alert.winfo_children():
            child.destroy()
        self.alert_player = None
        self._queue_fit()

    def _close_departure_prompt(self):
        if self.departure_prompt is not None:
            self.departure_prompt.close()
            self.departure_prompt = None

    def _popup_departure(self, player):
        if os.name != "nt" or self.departure_prompt:
            return
        self._close_preview()
        def clicked(choice):
            self.root.after_idle(lambda: self._answer_departure(player, choice))
        self.departure_prompt = flyout.DeparturePrompt(clicked)
        if not self.departure_prompt.show(flyout.location(self.root), _display_name(player["name"])):
            self._close_departure_prompt()

    def cancel_departure(self, entry_id):
        # Keep an editor the user has already opened and any note being typed.
        if entry_id == self.open_report_id:
            return
        self.store.dismiss(entry_id)
        if self.alert_player and self.alert_player["id"] == entry_id:
            self._hide_alert()
        self._render()
        self._next_report()

    def _answer_departure(self, player, choice):
        if not self.alert_player or self.alert_player["id"] != player["id"]:
            return
        if choice == "yes":
            if self.departure_prompt is not None:
                self.show_at_tray()
            self._report(player, initial="leaver")
            return
        if choice == "no":
            try:
                self.store.dismiss(player["id"])
            except sqlite3.Error as error:
                messagebox.showerror("Не удалось пропустить выход", str(error), parent=self.root)
                return
        self._hide_alert()
        self._render()
        self._next_report()

    def _show_alert(self, player):
        self.alert_player = player
        header = tk.Frame(self.alert, bg=SURFACE)
        header.pack(fill="x")
        _label(header, "Вышел из матча. Отметить как ливера?", 9, GOLD, True).pack(fill="x")
        _label(header, _display_name(player["name"]), 10 if self.compact else 12, bold=True,
               width=1).pack(fill="x")
        actions = tk.Frame(self.alert, bg=SURFACE)
        actions.pack(fill="x", pady=(5, 0))

        for caption, choice in (("Да, ливер", "yes"), ("Нет", "no"), ("Позже", "later")):
            _button(actions, caption, lambda c=choice: self._answer_departure(player, c)).pack(side="left", padx=2)
        if self.compact:
            for button in actions.winfo_children():
                button.configure(padx=4, pady=0)
            self.alert.pack(fill="x", pady=(3, 1), before=self.corner_rows)
            self._queue_fit()
        else:
            self.alert.pack(fill="x", padx=16, pady=(7, 0), before=self.rows)
        if os.name == "nt" and (self.root.state() in ("withdrawn", "iconic")
                or flyout.user.GetForegroundWindow() != flyout.user.GetAncestor(self.root.winfo_id(), 2)):
            self._popup_departure(player)
        self.departure_timer = self.root.after(self.DEPARTURE_TIMEOUT_MS,
            lambda: self._answer_departure(player, "later"))

    def _report(self, player, initial=""):
        if self.alert_player is not None and self.alert_player["id"] == player["id"]:
            self._hide_alert()
        if self.open_report is not None:
            if player["id"] == self.open_report_id:
                self.open_report.deiconify()
                self.open_report.lift()
                return
            self.open_report.destroy()
        self._editor(player, pending=True, initial=initial)

    def _editor(self, player, entry=None, pending=False, on_saved=None, initial=""):
        title = "Как игрок вышел из матча?" if pending else ("Изменить отметку" if entry else "Чем закончился матч для игрока?")
        dialog = self._dialog(title)
        body = tk.Frame(dialog, bg=BG, padx=16, pady=12)
        body.pack(fill="both", expand=True)
        _label(body, title, 10, GOLD, True).pack(fill="x")
        _label(body, _display_name(player["name"]), 16, bold=True, wraplength=375).pack(fill="x", pady=(1, 6))
        selection = tk.StringVar(dialog, value=entry["status"] if entry else initial)
        controls = {}

        def selected():
            for code, button in controls.items():
                active = selection.get() == code
                button.configure(bg=STATES[code][2] if active else SURFACE,
                                 fg=STATES[code][1] if active else MUTED,
                                 text=("●   " if active else "○   ") + STATES[code][0])
            save.configure(state="normal" if selection.get() else "disabled")

        for code in (("agreed", "leaver") if pending else ("stayed", "agreed", "leaver")):
            def choose(value=code):
                selection.set(value)
                selected()
            button = _button(body, STATES[code][0], choose, anchor="w")
            controls[code] = button
            button.pack(fill="x", pady=(0, 3))
        _label(body, "«Ливер» — вышел без договорённости. Если причина неизвестна, можно оставить выход без оценки."
               if pending else "«Ливер» — вышел без договорённости с другими игроками.",
               9, MUTED, wraplength=365, justify="left").pack(fill="x", pady=(3, 3))
        _label(body, "Заметка (по желанию)", 9, MUTED).pack(fill="x", pady=(4, 2))
        note = tk.Text(body, height=2, wrap="word", font=(FONT, 10), fg=INK, bg=SURFACE,
                       insertbackground=INK, relief="flat", padx=6, pady=4, highlightthickness=1,
                       highlightcolor=GOLD, highlightbackground=LINE, undo=True)
        note.pack(fill="x")
        if entry or pending:
            note.insert("1.0", (entry or player).get("note") or "")
        footer = tk.Frame(body, bg=BG)
        footer.pack(fill="x", pady=(10, 0))

        def close():
            dialog.destroy()

        def write(action):
            try:
                if action == "dismiss":
                    self.store.dismiss(player["id"])
                elif action == "unmark":
                    self.store.unmark(entry["id"], entry["status"])
                else:
                    status = selection.get()
                    if not status:
                        return
                    value = note.get("1.0", "end-1c").strip()
                    if pending:
                        self.store.resolve(player["id"], status, value)
                    elif entry:
                        self.store.edit(entry["id"], status, value)
                    else:
                        self.store.record(player["name"], player.get("steam_id"), status, value)
            except (sqlite3.Error, OSError, ValueError, KeyError) as error:
                messagebox.showerror("Не удалось сохранить отметку", str(error), parent=dialog)
                return
            self._render()
            close()
            if on_saved:
                on_saved()

        save = _button(footer, "Сохранить отметку", lambda: write("save"), True)
        save.pack(side="right")
        if pending:
            _button(footer, "Позже", close).pack(side="left")
            _button(footer, "Пропустить выход", lambda: write("dismiss")).pack(side="left", padx=5)
            self.open_report = dialog
            self.open_report_id = player["id"]
            def destroyed(event):
                if event.widget is dialog and self.open_report is dialog:
                    self.open_report = None
                    self.open_report_id = None
                    self.root.after_idle(self._next_report)
            dialog.bind("<Destroy>", destroyed)
        else:
            _button(footer, "Отмена", close).pack(side="left")
            if entry:
                _button(footer, "Снять отметку", lambda: write("unmark")).pack(side="left", padx=4)
                text = ("После снятия этот выход вернётся в «Без оценки»." if entry["event_token"]
                        else "Снятая отметка исчезнет из истории игрока.")
                _label(body, text, 9, MUTED, wraplength=365, justify="left").pack(fill="x", pady=(5, 0))
        selected()
        dialog.bind("<Escape>", lambda _: close())
        self._place(dialog)
