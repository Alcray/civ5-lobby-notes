"""Exercise the shipped installer's automatic discovery on a disposable Windows runner."""
import json
import os
from pathlib import Path
import sys
import subprocess


def check_watch_install(installed):
    """Only used on the disposable installer runner."""
    import winreg

    binary = Path(os.environ["LOCALAPPDATA"]) / "Programs/CivVLobbyNotes/CivVLobbyWatcher.exe"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            startup = winreg.QueryValueEx(key, "Civ V Lobby Notes")[0]
    except FileNotFoundError:
        startup = None
    if installed:
        assert startup and startup.startswith('"') and startup.endswith('"') and Path(startup[1:-1]) == binary, startup
    else:
        assert startup is None, "Uninstall kept the launch-on-login entry"
    assert binary.is_file() == installed
    listing = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq CivVLobbyWatcher.exe", "/FO", "CSV", "/NH"])
    assert (b'"civvlobbywatcher.exe"' in listing.lower()) == installed, listing


def main(action):
    if (sys.platform != "win32" or os.getenv("CI") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"):
        raise SystemExit("Use a GitHub-hosted Windows runner")
    import winreg
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.setup import default_paths

    steam = Path(os.environ["RUNNER_TEMP"]) / "Fixture Steam"
    game = steam / "steamapps/common/Sid Meier's Civilization V"
    user = Path(default_paths()["user"])
    data = Path(os.environ["LOCALAPPDATA"]) / "CivVLobbyNotes"
    config = user / "config.ini"
    layouts = [game / "Assets/UI" / rel for rel in ("FrontEnd/Multiplayer/StagingRoom.xml", "InGame/InGame.xml")]
    original = b"<?xml version='1.0'?><Context><!-- separate UI mod --></Context>\r\n"
    if action == "create":
        if game.exists() or config.exists() or (data / "paths.json").exists():
            raise RuntimeError("Expected an empty runner game profile")
        for layout in layouts:
            layout.parent.mkdir(parents=True)
            layout.write_bytes(original)
        (game / "CivilizationV.exe").touch()
        (steam / "steamapps/appmanifest_8930.acf").write_text(
            '''"AppState" { "appid" "8930" "installdir" "Sid Meier's Civilization V" }''')
        user.mkdir(parents=True, exist_ok=True)
        config.write_bytes(b"LoggingEnabled = 0\r\n")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            winreg.SetValueEx(key, "SteamPath", 0, winreg.REG_SZ, str(steam))
    elif action == "connected":
        check_watch_install(True)
        paths = json.loads((data / "paths.json").read_text(encoding="utf-8"))
        assert paths["connected"] is True and Path(paths["game"]) == game and Path(paths["user"]) == user
        assert config.read_bytes() == b"LoggingEnabled = 1\r\n"
        assert all(b"Civ5LedgerBridge" in layout.read_bytes() for layout in layouts)
        assert (game / "Assets/UI/Civ5LedgerBridge.lua").is_file()
    elif action == "removed":
        check_watch_install(False)
        assert config.read_bytes() == b"LoggingEnabled = 0\r\n"
        assert all(layout.read_bytes() == original for layout in layouts)
        assert not list((game / "Assets/UI").glob("Civ5LedgerBridge.*"))
    else:
        raise ValueError(action)


if __name__ == "__main__":
    main(sys.argv[1])
