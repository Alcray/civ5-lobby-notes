from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from app.feed import Monitor, Tail, decode_line
from app.setup import read_paths, save_paths
from app.store import Store


ID = "76561198000000111"
OTHER = "76561198000000112"


def line(kind="roster", phase="lobby", name="Маша", sid=ID, slot=1):
    context = "LedgerLobby" if phase == "lobby" else "LedgerGame"
    payload = "" if kind == "closed" else f"{slot},{sid},{name.encode().hex()}"
    return f"[12.345] {context}: CIV5LN1|{kind}|{phase}|{payload}\r\n".encode()


class Panel:
    def __init__(self):
        self.players = []
        self.departures = []
        self.last = []

    def set_roster(self, players):
        self.players = players

    def end_roster(self, remember=True):
        self.last = self.players if remember else []
        self.players = []

    def set_source(self, message):
        self.source = message

    def notify_departure(self, player):
        self.departures.append(player)


class Notes(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.db = Store(self.directory / "notes.sqlite3")
        self.addCleanup(self.db.close)
        self.log = self.directory / "Lua.log"

    def append(self, data):
        with self.log.open("ab") as stream:
            stream.write(data)

    def test_observation_is_not_a_rating_and_resolution_is_idempotent(self):
        first = self.db.queue("Маша", ID, "same")
        self.assertIsNone(self.db.queue("Маша", ID, "same"))
        self.assertEqual(self.db.search(), [])
        self.db.resolve(first["id"], "agreed", "Потеряла столицу")
        self.db.resolve(first["id"], "leaver", "duplicate")
        self.assertEqual(self.db.lookup("New name", ID)["status"], "agreed")
        self.assertEqual(self.db.pending(), [])
        self.db.record("New name", ID, "stayed", "")
        self.db.edit(first["id"], "leaver", "Исправлено")
        p = self.db.lookup("Another name", ID)
        self.assertEqual((p["count"], p["leaver_count"], p["status"]), (2, 1, "stayed"))
        self.assertEqual(self.db.history(p["key"])[-1]["note"], "Исправлено")
        self.assertIsNone(self.db.lookup("New name", OTHER))

    def test_name_only_is_separate_and_notes_survive_restart(self):
        self.db.record("Alex", None, "leaver", "")
        self.db.record("Alex", ID, "agreed", "")
        with self.assertRaises(ValueError):
            self.db.record("Alex", "123", "stayed", "")
        self.assertEqual(self.db.lookup("Alex")["status"], "leaver")
        self.assertEqual(self.db.lookup("Alex", ID)["status"], "agreed")
        pending = self.db.queue("Bob", None, "session/7")
        other = Store(self.directory / "notes.sqlite3")
        try:
            self.assertEqual(len(other.search("alex")), 2)
            self.assertEqual(other.pending()[0]["id"], pending["id"])
            other.dismiss(pending["id"])
        finally:
            other.close()
        self.assertIsNone(self.db.lookup("Bob"))
        self.assertFalse(self.db.pending())

    def test_reverse_context_does_not_forge_game_events(self):
        self.assertIsNone(decode_line(line("left", "lobby")))
        self.assertIsNone(decode_line(line("left", "game").replace(b"LedgerGame", b"LedgerLobby")))
        self.assertIsNone(decode_line(b"Chat: " + line("left", "game")))
        self.assertIsNone(decode_line(line().replace(ID.encode(), b"5000")))
        self.assertIsNone(decode_line(line() + line()))
        self.assertEqual(decode_line(line(name="A\nB")).players[0]["name"], "A B")
        self.assertEqual(decode_line(line(sid="-")).players[0]["steam_id"], None)
        self.assertIsNone(decode_line(line().rstrip() + b";1,-,41"))

    def test_private_annotation_is_visible_without_creating_a_match_result(self):
        self.db.set_annotation("Ada", ID, "Личная пометка", "Комментарий")
        profile, = self.db.search("Ada")
        self.assertEqual((profile["annotation_details"], profile["count"]), ("Комментарий", 0))
        self.assertEqual(self.db.history(profile["key"]), [])
        self.assertIsNone(self.db.lookup("Ada", OTHER))
        self.db.record("Ada", ID, "stayed")
        self.db.set_annotation("Renamed", ID, "Другая пометка")
        profile = self.db.lookup("Alias", ID)
        self.assertEqual((profile["annotation"], profile["status"], profile["count"]),
                         ("Другая пометка", "stayed", 1))
        self.db.set_annotation("Renamed", ID, "")
        self.assertNotIn("annotation", self.db.lookup("Alias", ID))
        self.assertEqual(self.db.lookup("Alias", ID)["leaver_count"], 0)

    def test_tail_attachment_partial_lines_truncation_and_regrowth(self):
        self.log.write_bytes(line("left", "game"))
        reader = Tail(self.log)
        self.assertEqual(reader.poll()[1], [])
        data = line(name="Пётр")
        self.append(data[:-5])
        self.assertEqual(reader.poll()[1], [])
        self.append(data[-5:])
        _, events = reader.poll()
        self.assertEqual(events[0][1].players[0]["name"], "Пётр")
        self.log.write_bytes(line(phase="game", name="B") * 5)
        reset, new = reader.poll()
        self.assertTrue(reset)
        self.assertEqual(len(new), 5)
        self.assertNotEqual(events[0][0], new[0][0])
        self.log.unlink()
        self.assertTrue(reader.poll()[0])
        self.log.write_bytes(line())
        self.assertEqual(len(reader.poll()[1]), 1)

    def test_lobby_to_match_to_next_lobby(self):
        panel = Panel()
        monitor = Monitor(self.log, self.db, panel, "waiting")
        monitor.poll()
        self.append(line() + line("closed", "lobby") + line(phase="game"))
        monitor.poll()
        self.assertEqual(panel.players[0]["steam_id"], ID)
        self.assertFalse(panel.departures)
        self.append(line("left", "game") + line("closed", "game"))
        monitor.poll()
        self.assertFalse(panel.players)
        self.assertTrue(panel.last)
        self.assertEqual(panel.departures, [])
        self.assertEqual(self.db.pending(), [])
        match, = self.db.matches()
        self.assertEqual(self.db.participants(match["id"])[0]["steam_id"], ID)
        self.append(line(name="Новый ник"))
        monitor.poll()
        self.assertIsNone(self.db.lookup(panel.players[0]["name"], panel.players[0]["steam_id"]))
        self.assertEqual(len(panel.departures), 0)

    def test_departure_prompts_on_first_poll_and_unmark_restores_pending(self):
        from unittest.mock import patch
        ui = Panel()
        monitor = Monitor(self.log, self.db, ui, "waiting")
        roster = line(phase="game").rstrip() + b";2,-,42;3,-,43\n"
        remaining = b"LedgerGame: CIV5LN1|roster|game|2,-,42;3,-,43\n"
        with patch("app.feed.time.monotonic",return_value=10):
            monitor.poll()
            self.append(roster + line("left", "game") + remaining)
            monitor.poll()
        self.assertEqual(len(ui.departures), 1)
        with patch("app.feed.time.monotonic",return_value=23):
            self.append(remaining)
            monitor.poll()
        departure, = ui.departures
        self.db.resolve(departure["id"], "leaver", "заметка")
        self.db.unmark(departure["id"], "leaver")
        self.assertFalse(self.db.search())
        self.assertEqual(self.db.pending()[0]["note"], "заметка")
        self.assertEqual(len(self.db.participants(self.db.matches()[0]["id"])), 3)

    def test_two_departures_ten_seconds_apart_while_match_continues(self):
        from unittest.mock import patch
        ui = Panel()
        ui.cancel_departure = self.db.dismiss
        monitor = Monitor(self.log, self.db, ui, "waiting")
        monitor.poll()
        roster = line(phase="game").rstrip() + b";2,-,42;3,-,43;4,-,44\n"
        self.append(roster + line("left", "game"))
        with patch("app.feed.time.monotonic", return_value=100):
            monitor.poll()
            self.assertEqual(len(ui.departures), 1)
        self.append(b"LedgerGame: CIV5LN1|roster|game|2,-,42;3,-,43;4,-,44\n" +
                    line("left", "game", "B", "-", 2) +
                    b"LedgerGame: CIV5LN1|roster|game|3,-,43;4,-,44\n")
        with patch("app.feed.time.monotonic", return_value=110):
            monitor.poll()
            self.assertEqual([p["name"] for p in ui.departures], ["Маша", "B"])
            self.append(line("left", "game", "B", "-", 2))
            monitor.poll()
            self.assertEqual(len(self.db.pending()), 2)
            self.append(b"LedgerGame: CIV5LN1|roster|game|2,-,42;3,-,43;4,-,44\n")
            monitor.poll()
            self.assertEqual([p["name"] for p in self.db.pending()], ["Маша"])
            self.assertFalse(self.db.search())

    def test_mass_disconnect_and_reconnect_do_not_prompt(self):
        from unittest.mock import patch
        ui = Panel()
        monitor = Monitor(self.log, self.db, ui, "waiting")
        roster = line(phase="game").rstrip() + b";2,-,42;3,-,43\n"
        with patch("app.feed.time.monotonic",return_value=10):
            monitor.poll()
            self.append(roster + line("left","game") + roster)
            monitor.poll()
        with patch("app.feed.time.monotonic",return_value=25):
            self.append(roster)
            monitor.poll()
            self.assertFalse(self.db.pending())
            self.append(line("left","game") + line("left","game","B","-",2) + b"LedgerGame: CIV5LN1|roster|game|3,-,43\n" + line("closed","game"))
            monitor.poll()
        self.assertFalse(ui.departures)
        self.assertEqual(self.db.matches()[0]["state"], "dispersed")

    def test_settings_round_trip_uses_chosen_profile(self):
        paths = {"game": str(self.directory / "Civ"), "user": str(self.directory / "Профиль"), "connected": True}
        save_paths(self.directory, paths)
        self.assertEqual(read_paths(self.directory), paths)

    def test_lobby_presentation_waits_for_first_player_and_respects_dismissal(self):
        panel = Panel()
        shown = []
        monitor = Monitor(self.log, self.db, panel, "waiting",
                          lambda: shown.append(panel.players[0]["name"]))
        monitor.poll()
        empty = b"[12.34] LedgerLobby: CIV5LN1|roster|lobby|\r\n"
        self.append(empty)
        monitor.poll()
        self.assertFalse(shown)
        self.append(line(name="Ada"))
        monitor.poll()
        self.assertEqual(shown, ["Ada"])
        self.append(empty + line(name="Ada") + line(name="Renamed"))
        monitor.poll()
        monitor.seen -= 55
        monitor.poll()
        self.append(line(name="Renamed"))
        monitor.poll()
        self.assertEqual(shown, ["Ada"])
        self.append(line("closed", "lobby") + line(name="Lin"))
        monitor.poll()
        self.assertEqual(shown, ["Ada", "Lin"])

    def test_departed_lobby_in_same_poll_is_not_presented(self):
        panel = Panel()
        shown = []
        monitor = Monitor(self.log, self.db, panel, "waiting", lambda: shown.append(True))
        monitor.poll()
        self.append(line() + line("closed", "lobby") + line(phase="game"))
        monitor.poll()
        self.assertFalse(shown)

    def test_direct_match_transition_closes_preview_and_reloads_unchanged_players(self):
        panel = Panel()
        panel.end_roster = Mock(wraps=panel.end_roster)
        monitor = Monitor(self.log, self.db, panel, "waiting")
        monitor.poll()
        self.append(line())
        monitor.poll()
        self.append(line(phase="game"))
        monitor.poll()
        panel.end_roster.assert_called_once_with(remember=False)
        self.assertEqual(panel.players[0]["steam_id"], ID)


if __name__ == "__main__":
    unittest.main()
