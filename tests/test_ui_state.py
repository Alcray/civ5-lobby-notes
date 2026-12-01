"""Pure overlay state tests. No Tk interpreter, Windows hotkeys or desktop access."""
import unittest
from collections import deque
from unittest.mock import Mock

from app.store import Store
from app.ui import Overlay, _display_name


class OverlayStateTests(unittest.TestCase):
    def setUp(self):
        self.ui = Overlay.__new__(Overlay)
        self.ui.store = Store(":memory:")
        self.addCleanup(self.ui.store.close)
        self.ui._render = Mock()
        self.ui.roster = []
        self.ui.manual = []
        self.ui.previous_roster = []
        self.ui.finished = set()
        self.ui.alert_player = None
        self.ui.open_report = None
        self.ui.open_report_id = None
        self.ui.departures = deque()
        self.player = {"name": "Rhea", "steam_id": "76561198000000001"}

    def test_stayed_can_be_marked_once_after_closing_match(self):
        self.ui.set_roster([self.player])
        self.ui.end_roster(remember=True)
        self.assertEqual(self.ui._players(), [])
        self.assertEqual(self.ui.previous_roster, [self.player])
        for _ in range(2):
            self.ui._mark_stayed(self.player)
        profile = self.ui.store.lookup(**self.player)
        self.assertEqual((profile["status"], profile["count"]), ("stayed", 1))
        self.ui.set_roster([])
        self.assertEqual(self.ui.previous_roster, [])
        self.ui._mark_stayed(self.player)
        self.assertEqual(self.ui.store.lookup(**self.player)["count"], 1)

    def test_lobby_closure_and_departed_players_do_not_become_finishers(self):
        self.ui.set_roster([self.player])
        self.ui.end_roster(remember=False)
        self.assertEqual(self.ui.previous_roster, [])
        other = {"name": "Other", "steam_id": None}
        self.ui.set_roster([self.player, other])
        self.ui.set_roster([other])
        self.ui.end_roster(remember=True)
        self.assertEqual(self.ui.previous_roster, [other])
        self.assertEqual(self.ui.store.search(), [])

    def test_new_events_show_one_passive_card_at_a_time(self):
        def passive_card(player):
            self.ui.alert_player = player
        self.ui._show_alert = Mock(side_effect=passive_card)
        first = self.ui.store.queue("One", None, "1")
        second = self.ui.store.queue("Two", None, "2")
        self.ui.notify_departure(first)
        self.ui.notify_departure(first)
        self.ui.notify_departure(second)
        self.ui._show_alert.assert_called_once_with(first)
        self.ui.alert_player = None
        self.ui._next_report()
        self.assertEqual(self.ui.alert_player, second)
        self.assertEqual(len(self.ui.store.pending()), 2)

    def test_player_layout_is_single_line(self):
        self.assertEqual(_display_name("A\r\nB\u202eC"), "A B C")
        self.assertEqual(_display_name("\u200d\u200b"), "Игрок без видимого ника")
        self.assertEqual(_display_name("👨\u200d💻"), "👨\u200d💻")


if __name__ == "__main__":
    unittest.main()
