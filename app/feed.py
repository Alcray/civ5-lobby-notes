"""Read only the small, versioned events emitted by the optional game UI bridge."""
from __future__ import annotations

import os
import re
import time
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.store import player_id


_LINE = re.compile(
    rb"^(?:\[[\d.]+\]\s*)?(Civ5LedgerBridge|LedgerLobby|LedgerGame|StagingRoom|MPList)"
    rb":\s*CIV5LN1\|(roster|left|closed)\|(lobby|game)\|([^\r\n]*)$")
MAX_LINE = 32768


@dataclass(frozen=True)
class Event:
    kind: str
    phase: str
    players: list[dict]


def decode_line(raw: bytes):
    if len(raw) > MAX_LINE:
        return None
    match = _LINE.fullmatch(raw.rstrip(b"\r\n"))
    if not match:
        return None
    context, kind, phase, data = match.groups()
    if (context in (b"LedgerLobby", b"StagingRoom") and phase != b"lobby"
            or context in (b"LedgerGame", b"MPList") and phase != b"game"):
        return None
    if (kind == b"closed" and data) or (kind == b"left" and phase != b"game"):
        return None
    players, slots = [], set()
    try:
        for entry in data.split(b";") if data else ():
            slot, steam, hex_name = entry.split(b",")
            if (not slot.isdigit() or int(slot) > 63 or int(slot) in slots
                    or not re.fullmatch(b"[0-9A-Fa-f]{2,1280}", hex_name)):
                return None
            raw_name = bytes.fromhex(hex_name.decode("ascii")).decode("utf-8")
            # Keep one unusual Steam persona from hiding everyone else in a snapshot.
            name = "".join(" " if unicodedata.category(c) in {"Cc", "Zl", "Zp"}
                           else c for c in raw_name).strip()
            if not name:
                continue
            name = name[:160]
            _, name, steam_id = player_id(name, None if steam == b"-" else steam.decode("ascii"))
            slots.add(int(slot))
            players.append({"slot": int(slot), "name": name, "steam_id": steam_id})
    except (ValueError, UnicodeError):
        return None
    if kind == b"left" and len(players) != 1:
        return None
    return Event(kind.decode(), phase.decode(), players)


class Tail:
    """Start at EOF on attach. On rotation/truncation, consume the new generation."""
    def __init__(self, path: Path):
        self.path = Path(path)
        self.identity = None
        self._rewind()
        self.attach = True

    def _rewind(self):
        self.offset = 0
        self.partial = b""
        self.anchor = b""
        self.skip_long = False
        self.generation = uuid.uuid4().hex

    def poll(self):
        events = []
        reset = False
        try:
            stream = self.path.open("rb")
        except FileNotFoundError:
            reset = self.identity is not None
            self.attach = False
            self.identity = None
            if reset:
                self._rewind()
            return reset, events
        with stream:
            stat = os.fstat(stream.fileno())
            identity = (stat.st_dev, stat.st_ino, getattr(stat, "st_birthtime_ns", None))
            if self.attach:
                self.offset = stat.st_size
                self.attach = False
                self.identity = identity
                stream.seek(max(0, self.offset - 96))
                self.anchor = stream.read(self.offset - stream.tell())
                self.skip_long = bool(self.anchor and not self.anchor.endswith(b"\n"))
            if self.identity != identity or stat.st_size < self.offset:
                self._rewind()
                reset = True
            elif self.anchor:
                stream.seek(self.offset - len(self.anchor))
                if stream.read(len(self.anchor)) != self.anchor:
                    self._rewind()
                    reset = True
            self.identity = identity
            stream.seek(self.offset)
            chunk = stream.read(256 * 1024)
        if not chunk:
            return reset, events
        start = self.offset - len(self.partial)
        self.offset += len(chunk)
        self.anchor = (self.anchor + chunk)[-96:]
        parts = (self.partial + chunk).split(b"\n")
        self.partial = parts.pop()
        for line in parts:
            if not self.skip_long:
                event = decode_line(line)
                if event:
                    events.append((self.generation + "/" + str(start), event))
            self.skip_long = False
            start += len(line) + 1
        if len(self.partial) > MAX_LINE:
            self.partial = b""
            self.skip_long = True
        return reset, events


class Monitor:
    # The bridge repeats a live roster every 12 seconds. Wait for an actual
    # subsequent roster before presenting a classification to the user.
    GRACE_SECONDS = 12

    def __init__(self, path, store, ui, waiting, on_lobby_ready=None):
        self.tail = Tail(path)
        self.store = store
        self.ui = ui
        self.waiting = waiting
        self.phase = None
        self.players = None
        self.seen = 0
        self.message = None
        self.on_lobby_ready = on_lobby_ready
        self.lobby_presented = False
        self.match_id = None
        self.members = set()
        self.leaves = {}
        self.burst_size = 0
        self.quiet_since = 0
        self.broke_up = False
        self.lobby_empty = False

    @staticmethod
    def member(p):
        return player_id(p["name"], p.get("steam_id"))[0]

    def reset_leaves(self):
        self.leaves.clear()
        self.burst_size = 0

    def game_roster(self, players, now):
        if self.match_id is None:
            self.match_id = self.store.start_match()
        present = {self.member(p) for p in players}
        before = {self.member(p) for p in self.players or []} if self.phase == "game" else set()
        if self.phase != "game" or self.players != players:
            self.store.observe_players(self.match_id, players)
        self.members.update(present)
        for key in present:
            self.leaves.pop(key, None)
        missing = before - present
        if (before and not present) or (len(missing) >= 2 and len(missing) * 2 >= len(before)):
            self.broke_up = True
            self.quiet_since = now
            self.reset_leaves()
        if self.broke_up:
            if present and now - self.quiet_since >= self.GRACE_SECONDS:
                self.broke_up = False

    def confirm_leaves(self, now):
        if self.broke_up or not self.leaves or not self.players or now - self.quiet_since < self.GRACE_SECONDS:
            return
        for token, player in self.leaves.values():
            pending = self.store.queue(player["name"], player["steam_id"], token)
            if pending:
                self.ui.notify_departure(pending)
        self.reset_leaves()

    def departed(self, token, player, now):
        key = self.member(player)
        if self.phase != "game" or self.match_id is None or key not in self.members or self.broke_up or key in self.leaves:
            return
        if not self.leaves:
            self.burst_size = max(1, len(self.players or []))
        self.quiet_since = now
        self.leaves[key] = token, player
        if len(self.leaves) >= 2 and len(self.leaves) * 2 >= self.burst_size:
            self.broke_up = True
            self.reset_leaves()

    def status(self, message):
        if self.message != message:
            self.ui.set_source(message)
            self.message = message

    def finish_observation(self, reason="interrupted"):
        if self.match_id is not None:
            self.store.end_match(self.match_id, "dispersed" if self.broke_up else reason)
        self.match_id = None

    def clear(self, message, reason="interrupted"):
        self.finish_observation(reason)
        self.members.clear()
        self.reset_leaves()
        self.broke_up = False
        self.lobby_empty = False
        if self.players is not None:
            self.ui.end_roster(remember=self.phase == "game")
        self.phase = self.players = None
        self.status(message)

    def poll(self):
        try:
            reset, events = self.tail.poll()
        except OSError:
            self.clear("Журнал игры недоступен · повторяю")
            return
        if reset:
            self.lobby_presented = False
            self.clear(self.waiting)
        now = time.monotonic()
        saw_game_roster = False
        for token, event in events:
            if event.kind == "closed":
                if event.phase == "lobby":
                    self.lobby_presented = False
                if self.phase == event.phase:
                    self.clear("Лобби опустело до старта" if self.lobby_empty else self.waiting, "closed")
            elif event.kind == "roster":
                self.seen = now
                if self.phase == "game" and event.phase == "lobby":
                    self.clear(self.waiting, "closed")
                if self.phase == "lobby" and event.phase == "game":
                    # Some sessions enter the match before the lobby-close record arrives.
                    self.ui.end_roster(remember=False)
                    self.players = None
                if event.phase == "game":
                    self.game_roster(event.players, now)
                    saw_game_roster = True
                    self.lobby_empty = False
                elif event.players:
                    self.lobby_empty = False
                elif self.phase == "lobby" and self.players:
                    self.lobby_empty = True
                self.phase = event.phase
                if self.phase == "game":
                    self.lobby_presented = False
                if self.players != event.players:
                    self.ui.set_roster(event.players)
                self.players = event.players
                if self.phase == "game":
                    self.status("Похоже, игроки потеряли связь" if self.broke_up else "Матч · подключено")
                else:
                    self.status("Лобби опустело до старта" if self.lobby_empty else "Лобби · подключено")
            elif event.kind == "left":
                self.departed(token, event.players[0], now)
        if saw_game_roster and self.phase == "game":
            self.confirm_leaves(now)
        # Wait for at least one remote player. A heartbeat or a manual dismissal
        # must not pop the same lobby back up during the player's turn.
        if self.phase == "lobby" and self.players and not self.lobby_presented:
            self.lobby_presented = True
            if self.on_lobby_ready is not None:
                self.on_lobby_ready()
        if self.phase and now - self.seen > 50:
            self.clear("Нет сигнала от игры · жду состав")
        elif self.message is None:
            self.status(self.waiting)
