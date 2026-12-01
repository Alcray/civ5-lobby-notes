"""Tray and preview tests without registering native windows or sending input."""
import unittest
from unittest.mock import Mock, patch

from app.flyout import Location
from app.tray import TrayIcon
from app.ui import Overlay


class PlacementTests(unittest.TestCase):
    monitor = (0, 0, 1920, 1080)

    def test_bottom_taskbar_and_roster_growth(self):
        where = Location(self.monitor, (0, 0, 1920, 1040), (1800, 1048, 1824, 1072), 1)
        self.assertEqual(where.position(312, 132), (1600, 900))
        self.assertEqual(where.position(312, 192), (1600, 840))

    def test_open_overflow_keeps_click_position(self):
        where = Location(self.monitor, (0, 0, 1920, 1040), (1510, 888, 1511, 889), 1)
        self.assertEqual(where.position(300, 120), (1360, 760))

    def test_taskbar_on_each_other_edge(self):
        cases = [
            ((0, 50, 1920, 1080), (1400, 10, 1424, 42), (1262, 58)),
            ((60, 0, 1920, 1080), (10, 800, 42, 824), (68, 752)),
            ((0, 0, 1860, 1080), (1880, 800, 1904, 824), (1552, 752)),
        ]
        for work, icon, expected in cases:
            with self.subTest(work=work):
                self.assertEqual(Location(self.monitor, work, icon, 1).position(300, 120), expected)

    def test_scaled_negative_monitor_and_oversized_window(self):
        where = Location((-1920, -1080, 0, 0), (-1920, -1080, 0, -60), (-240, -52, -208, -10), 1.5)
        self.assertEqual(where.position(450, 180), (-462, -252))
        size = where.fit(2200, 1200)
        self.assertEqual(size, (1896, 996))
        self.assertEqual(where.position(*size), (-1908, -1068))

    def test_auto_hide_uses_nearest_monitor_edge(self):
        where = Location(self.monitor, self.monitor, (1820, 1078, 1840, 1080), 1)
        self.assertEqual(where.position(300, 120), (1612, 950))


class TrayActivationTests(unittest.TestCase):
    def test_negative_clicked_screen_coordinate_trumps_closed_overflow(self):
        tray = TrayIcon.__new__(TrayIcon)
        tray.version4 = True
        with patch("app.tray.icon_rect", return_value=(1700, 1040, 1730, 1070)):
            pos = ((-80 & 0xffff) << 16) | (-360 & 0xffff)
            self.assertEqual(tray._remember_anchor(pos), (-360, -80, -359, -79))

    def test_keyboard_without_screen_point_uses_icon(self):
        tray = TrayIcon.__new__(TrayIcon)
        tray.version4 = True
        icon = (-380, 800, -348, 832)
        with patch("app.tray.icon_rect", return_value=icon):
            self.assertEqual(tray._remember_anchor(0, keyboard=True), icon)

    def test_passive_event_does_not_touch_interactive_window(self):
        ui = Overlay.__new__(Overlay)
        ui.root = Mock()
        ui.roster = [{"name": "Player"}]
        ui.root.state.return_value = "normal"
        ui.show_at_tray(passive=True)
        ui.root.geometry.assert_not_called()
        ui.root.deiconify.assert_not_called()
        ui.root.lift.assert_not_called()

    def test_hidden_panel_uses_timed_native_preview(self):
        ui = Overlay.__new__(Overlay)
        ui.root, ui.store = Mock(), Mock()
        ui.root.state.return_value = "withdrawn"
        ui.roster = [{"name": "Player"}]
        ui.preview_timer = ui.preview = None
        ui.store.lookup.return_value = {"status": "leaver"}
        with (patch("app.ui.os.name", "nt"), patch("app.flyout.LobbyPreview") as native,
              patch("app.flyout.location", return_value="tray")):
            ui.show_at_tray(passive=True)
            native.return_value.show.assert_called_once_with("tray", 1, [("Player", "Ливер", "#ffd0c3")])
            ui.root.after.assert_called_once_with(15_000, ui._close_preview)
            ui.root.deiconify.assert_not_called()
            ui.root.lift.assert_not_called()
            ui.roster = []
            ui._update_preview()
            native.return_value.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
