"""Exercise the normal installer on a disposable Windows desktop with one button click."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    if (sys.platform != "win32" or os.getenv("CI") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"):
        raise SystemExit("This test requires a GitHub-hosted Windows runner.")
    from pywinauto import Desktop
    from pywinauto.win32defines import BM_CLICK, WM_CLOSE

    installer = Path(sys.argv[1]).resolve(strict=True)
    desktop = Desktop(backend="win32")
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "setup.log"
        with open(os.devnull, "wb") as quiet:
            setup = subprocess.Popen([str(installer), "/NORESTART", f"/LOG={log}"],
                                     stdout=quiet, stderr=quiet)
            wizard = desktop.window(class_name="TWizardForm", title_re=".*Civ V Lobby Notes.*")
            wizard.wait("visible", timeout=45)
            install = wizard.child_window(class_name="TNewButton", title_re="^&?Установить$")
            install.wait("enabled visible", timeout=15)
            # Send the button command only to this wizard. No global keyboard or mouse input.
            install.wrapper_object().post_message(BM_CLICK)
            if setup.wait(timeout=90) != 0:
                raise AssertionError("Default install failed")
        log_bytes = log.read_bytes()
        marker = "Automatic game connection exited with code"
        assert any(marker.encode(enc) in log_bytes for enc in ("utf-8", "utf-16-le")), "Missing auto-connection"
        shortcut = (Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
                    / "Civ V Lobby Notes/Civ V Lobby Notes.lnk")
        assert shortcut.is_file(), "Missing Start menu shortcut"
        overlay = desktop.window(class_name="TkTopLevel", title_re="^Civilization V · Журнал лобби.*")
        overlay.wait("visible", timeout=30)
        rect = overlay.rectangle()
        assert 220 <= rect.width() <= 440 and 35 <= rect.height() <= 210, f"Unexpected compact panel: {rect}"
        overlay.wrapper_object().post_message(WM_CLOSE)
        overlay.wait_not("exists", timeout=15)
        print("One Install click installed the app, ran automatic setup, and opened the compact panel.")


if __name__ == "__main__":
    main()
