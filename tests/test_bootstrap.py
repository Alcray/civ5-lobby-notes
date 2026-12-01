"""Exercise installer connection and cancellation in isolated temporary folders."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import bootstrap
from app.setup import save_paths


class AutomaticConnection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.directory = self.root / "appdata"
        self.game = self.root / "game"
        self.profile = self.root / "profile"
        self.game.mkdir()
        self.profile.mkdir()
        (self.game / "CivilizationV.exe").touch()
        (self.profile / "config.ini").touch()
        self.initial = {"game": str(self.game), "user": str(self.profile), "connected": False}
        save_paths(self.directory, self.initial)
        def read_saved(directory):
            return json.loads((directory / "paths.json").read_text(encoding="utf-8"))
        self.read_saved = read_saved
        self.enterContext(patch.object(bootstrap, "read_paths", side_effect=read_saved))
        self.game_running = self.enterContext(patch.object(bootstrap, "game_running", return_value=False))
        self.bridge = self.enterContext(patch.object(bootstrap, "run_bridge"))
        self.launch = self.enterContext(patch.object(bootstrap, "_launch_worker"))

    def settings(self):
        return self.read_saved(self.directory)

    def test_idle_game_is_connected_immediately(self):
        self.assertEqual(bootstrap.auto_connect(self.directory), 0)
        self.assertTrue(self.settings()["connected"])
        self.bridge.assert_called_once()
        self.launch.assert_not_called()

    def test_running_game_connects_after_exit_once(self):
        self.game_running.return_value = True
        self.assertEqual(bootstrap.auto_connect(self.directory), 0)
        self.assertTrue(self.settings()["pending_connect"])
        self.bridge.assert_not_called()
        self.launch.assert_called_once()
        self.game_running.side_effect = [True, False]
        with patch.object(bootstrap, "POLL_SECONDS", 0):
            self.assertEqual(bootstrap.finish_pending(self.directory), 0)
            self.assertEqual(bootstrap.finish_pending(self.directory), 0)
        self.assertTrue(self.settings()["connected"])
        self.assertNotIn("pending_connect", self.settings())
        self.bridge.assert_called_once()

    def test_restart_between_checks_is_deferred(self):
        self.bridge.side_effect = OSError(bootstrap.GAME_STARTED)
        self.assertEqual(bootstrap.auto_connect(self.directory), 0)
        self.assertTrue(self.settings()["pending_connect"])
        self.launch.assert_called_once()

    def test_uninstall_cancels_connection(self):
        self.game_running.return_value = True
        self.assertEqual(bootstrap.auto_connect(self.directory), 0)
        bootstrap.cancel_pending(self.directory)
        self.assertNotIn("pending_connect", self.settings())
        self.game_running.return_value = False
        self.assertEqual(bootstrap.finish_pending(self.directory), 0)
        self.bridge.assert_not_called()

    def test_missing_roots_have_actionable_error(self):
        (self.profile / "config.ini").unlink()
        self.assertEqual(bootstrap.auto_connect(self.directory), 1)
        self.assertIn("config.ini", self.settings()["connection_error"])
        self.assertFalse(self.settings()["connected"])
        self.bridge.assert_not_called()

    def test_failed_repair_preserves_connected_state(self):
        save_paths(self.directory, dict(self.initial, connected=True))
        self.bridge.side_effect = OSError("Конфликт файла интерфейса")
        self.assertEqual(bootstrap.auto_connect(self.directory), 1)
        settings = self.settings()
        self.assertTrue(settings["connected"])
        self.assertEqual(settings["connection_error"], "Конфликт файла интерфейса")
        self.assertNotIn("pending_connect", settings)

    def test_active_worker_avoids_spawning_another(self):
        self.game_running.return_value = True
        with bootstrap._lock(self.directory, "worker.lock", 0) as first_worker:
            self.assertTrue(first_worker)
            self.assertEqual(bootstrap.auto_connect(self.directory), 0)
        self.launch.assert_not_called()
        self.assertTrue(self.settings()["pending_connect"])

    def test_unreadable_process_list_stops_before_bridge(self):
        self.game_running.side_effect = OSError("Process list unavailable")
        self.assertEqual(bootstrap.auto_connect(self.directory), 1)
        self.assertIn("Process list", self.settings()["connection_error"])
        self.bridge.assert_not_called()

    def test_cancellation_while_waiting(self):
        self.game_running.return_value = True
        self.assertEqual(bootstrap.auto_connect(self.directory), 0)
        def cancel(_interval):
            current = self.settings()
            current.pop("pending_connect")
            save_paths(self.directory, current)
        with patch.object(bootstrap.time, "sleep", side_effect=cancel):
            self.assertEqual(bootstrap.finish_pending(self.directory), 0)
        self.bridge.assert_not_called()


if __name__ == "__main__":
    unittest.main()
