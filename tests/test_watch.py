"""Keep the launcher and the game-in-use protection in sync across Civ V editions."""
from pathlib import Path
import re
import unittest

from app.bootstrap import GAME_IMAGES


class WatcherCompatibility(unittest.TestCase):
    def test_all_supported_game_images_are_observed(self):
        source = Path(__file__).resolve().parents[1] / "packaging" / "CivVLobbyWatcher.cs"
        names = re.findall(r'"(CivilizationV[^"\\/]*\.exe)"', source.read_text(encoding="utf-8"), re.I)
        self.assertEqual({name.casefold() for name in names}, GAME_IMAGES)
