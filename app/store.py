"""Local match notes. A disconnect is pending until the user classifies it."""
from __future__ import annotations

from contextlib import closing
import re
import sqlite3
import unicodedata
from pathlib import Path


STATUSES = ("leaver", "agreed", "stayed")
STEAM_BASE = 76561197960265728


def player_id(name, steam_id=None):
    name = unicodedata.normalize("NFC", str(name or "")).strip()
    if not name or len(name) > 160 or any(ord(c) < 32 for c in name):
        raise ValueError("Введите ник от 1 до 160 символов без управляющих знаков.")
    if steam_id not in (None, ""):
        steam_id = str(steam_id).strip()
        if (not re.fullmatch(r"[0-9]{17}", steam_id)
                or not STEAM_BASE < int(steam_id) <= STEAM_BASE + 0xffffffff):
            raise ValueError("Укажите SteamID64 игрока — 17 цифр из ссылки на профиль.")
        return "s:" + steam_id, name, steam_id
    return "n:" + name, name, None


def checked_note(status, note):
    if status not in STATUSES:
        raise ValueError("Выберите отметку.")
    note = str(note or "").strip()
    if len(note) > 2000:
        raise ValueError("Сократите заметку до 2000 символов.")
    return note


class Store:
    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=5)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS entries (
                    id INTEGER PRIMARY KEY,
                    key TEXT NOT NULL,
                    name TEXT NOT NULL,
                    steam_id TEXT,
                    status TEXT NOT NULL CHECK (status IN
                        ('pending','dismissed','leaver','agreed','stayed')),
                    note TEXT NOT NULL DEFAULT '',
                    seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    event_token TEXT UNIQUE
                );
                CREATE INDEX IF NOT EXISTS entries_key ON entries(key, id);
                CREATE INDEX IF NOT EXISTS entries_status ON entries(status);
                CREATE TABLE IF NOT EXISTS player_annotations (
                    key TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    steam_id TEXT,
                    label TEXT NOT NULL,
                    details TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS matches (
                    id INTEGER PRIMARY KEY,
                    started TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    state TEXT NOT NULL DEFAULT 'active'
                );
                CREATE TABLE IF NOT EXISTS match_players (
                    match_id INTEGER NOT NULL REFERENCES matches(id),
                    key TEXT NOT NULL, name TEXT NOT NULL, steam_id TEXT,
                    PRIMARY KEY (match_id, key)
                );
            """)

    def close(self):
        self.db.close()

    def start_match(self):
        with self.db:
            self.db.execute("UPDATE matches SET state='interrupted' WHERE state='active'")
            return self.db.execute("INSERT INTO matches DEFAULT VALUES").lastrowid

    def observe_players(self, match_id, players):
        rows = [(match_id, *player_id(p["name"], p.get("steam_id"))) for p in players]
        with self.db:
            self.db.executemany("""INSERT INTO match_players(match_id,key,name,steam_id) VALUES(?,?,?,?)
                ON CONFLICT(match_id,key) DO UPDATE SET name=excluded.name""", rows)

    def end_match(self, match_id, reason):
        with self.db:
            self.db.execute("UPDATE matches SET state=? WHERE id=? AND state='active'", (reason, match_id))

    def matches(self):
        return self._rows("""SELECT m.id,m.state,count(p.key) AS players,
            strftime('%d.%m.%Y %H:%M', m.started, 'localtime') AS date FROM matches m
            LEFT JOIN match_players p ON p.match_id=m.id GROUP BY m.id ORDER BY m.id DESC""")

    def participants(self, match_id):
        return self._rows("SELECT * FROM match_players WHERE match_id=? ORDER BY name COLLATE NOCASE", (match_id,))

    def set_annotation(self, name, steam_id, label, details=""):
        key, name, steam_id = player_id(name, steam_id)
        label = " ".join(label.split())
        details = details.strip()
        if len(label) > 24 or len(details) > 2000:
            raise ValueError("До 24 символов в пометке и до 2000 в подробностях.")
        if details and not label:
            raise ValueError("Введите короткую пометку для лобби.")
        with self.db:
            if not label:
                self.db.execute("DELETE FROM player_annotations WHERE key=?", (key,))
                return
            self.db.execute("""
                INSERT INTO player_annotations(key,name,steam_id,label,details) VALUES(?,?,?,?,?)
                ON CONFLICT(key) DO UPDATE SET name=excluded.name, label=excluded.label,
                    details=excluded.details""", (key, name, steam_id, label, details))

    def record(self, name, steam_id, status, note=""):
        key, name, steam_id = player_id(name, steam_id)
        note = checked_note(status, note)
        with self.db:
            self.db.execute(
                "INSERT INTO entries(key,name,steam_id,status,note) VALUES(?,?,?,?,?)",
                (key, name, steam_id, status, note))

    def edit(self, entry_id, status, note=""):
        note = checked_note(status, note)
        with self.db:
            self.db.execute("""UPDATE entries SET status=?, note=?
                WHERE id=? AND status IN ('agreed','stayed','leaver')""",
                (status, note, entry_id))

    def unmark(self, entry_id, expected_status):
        """Remove one recorded result. Keep the event token to prevent duplicates."""
        if expected_status not in STATUSES:
            raise ValueError("Выберите сохранённую отметку.")
        with self.db:
            changed = self.db.execute("""UPDATE entries
                SET status=CASE WHEN event_token IS NULL THEN 'dismissed' ELSE 'pending' END
                WHERE id=? AND status=?""", (entry_id, expected_status))
            if changed.rowcount != 1:
                raise ValueError("Эта запись уже изменилась. Откройте карточку заново.")

    def queue(self, name, steam_id, token):
        key, name, steam_id = player_id(name, steam_id)
        with self.db:
            cur = self.db.execute("""INSERT INTO entries(key,name,steam_id,status,event_token)
                VALUES(?,?,?,'pending',?) ON CONFLICT(event_token) DO NOTHING""",
                (key, name, steam_id, token))
            if not cur.rowcount:
                return None
            return dict(self.db.execute("SELECT * FROM entries WHERE id=?",
                                        (cur.lastrowid,)).fetchone())

    def pending(self):
        return self._rows("""SELECT *, strftime('%Y-%m-%d %H:%M',seen_at,'localtime') AS date
            FROM entries WHERE status='pending' ORDER BY id""")

    def resolve(self, pending_id, status, note=""):
        note = checked_note(status, note)
        with self.db:
            self.db.execute("UPDATE entries SET status=?,note=? WHERE id=? AND status='pending'",
                            (status, note, pending_id))

    def dismiss(self, pending_id):
        with self.db:
            self.db.execute("UPDATE entries SET status='dismissed' WHERE id=? AND status='pending'",
                            (pending_id,))

    def _rows(self, sql, args=()):
        with closing(self.db.execute(sql, args)) as cur:
            return [dict(row) for row in cur]

    def history(self, key):
        return self._rows("""SELECT *, strftime('%Y-%m-%d %H:%M',seen_at,'localtime') AS date
            FROM entries WHERE key=? AND status IN ('agreed','stayed','leaver')
            ORDER BY id DESC""", (key,))

    def _profiles(self, key=None):
        # id defines observation order even when older pending events are resolved later.
        condition = "" if key is None else " AND key=?"
        profiles = self._rows("""
            SELECT e.*, stats.count, stats.leaver_count,
                   strftime('%Y-%m-%d %H:%M',e.seen_at,'localtime') AS date
            FROM entries e JOIN (
                SELECT max(id) AS last_id, count(*) AS count,
                       sum(status='leaver') AS leaver_count FROM entries
                WHERE status IN ('agreed','stayed','leaver')""" + condition + """
                GROUP BY key
            ) stats ON e.id=stats.last_id ORDER BY e.id DESC""", () if key is None else (key,))
        by_key = {p["key"]: p for p in profiles}
        for annotation in self._rows("SELECT * FROM player_annotations"
                                     + (" WHERE key=?" if key is not None else "")
                                     + " ORDER BY name", () if key is None else (key,)):
            profile = by_key.get(annotation["key"])
            if profile is None:
                profile = {field: annotation[field] for field in ("key", "name", "steam_id")}
                profile.update(status=None, count=0, leaver_count=0)
                profiles.append(profile)
            profile["annotation"] = annotation["label"]
            profile["annotation_details"] = annotation["details"]
        return profiles

    def lookup(self, name, steam_id=None):
        key, _, _ = player_id(name, steam_id)
        rows = self._profiles(key)
        return rows[0] if rows else None

    def search(self, query=""):
        query = str(query or "").strip().casefold()
        return [p for p in self._profiles() if query in p["name"].casefold()
                or query in (p["steam_id"] or "")]
