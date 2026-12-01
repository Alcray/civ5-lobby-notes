"""Exercise the normal installer on a disposable Windows desktop with one button click."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def wait_for(check, description, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.15)
    raise AssertionError(f"Timed out waiting for {description}")


def ensure_explorer():
    import win32gui

    def shell():
        return win32gui.FindWindow("Shell_TrayWnd", None)

    if not shell():
        # Some disposable runners do not start the shell until it is requested.
        subprocess.Popen([str(Path(os.environ["WINDIR"]) / "explorer.exe")])
        wait_for(shell, "the disposable runner's Explorer taskbar", timeout=45)


def verify_tray(overlay):
    import win32api
    import win32con
    import win32event
    import win32gui
    import win32process

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.tray import icon_rect

    panel = overlay.wrapper_object().handle
    _, pid = win32process.GetWindowThreadProcessId(panel)
    handle = win32api.OpenProcess(win32con.SYNCHRONIZE, False, pid)
    try:
        receiver = wait_for(lambda: win32gui.FindWindow("CivVLobbyNotes.TrayWindow", None),
                            "the application's tray receiver")
        assert win32process.GetWindowThreadProcessId(receiver)[1] == pid
        rect = wait_for(icon_rect, "Explorer to report the installed icon by its GUID")
        left, top, right, bottom = rect
        assert right > left and bottom > top, f"Unexpected registered tray rectangle: {rect}"
        win32gui.PostMessage(panel, win32con.WM_CLOSE, 0, 0)
        wait_for(lambda: not win32gui.IsWindowVisible(panel), "the panel to hide to the tray")
        assert win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_TIMEOUT
        assert icon_rect() is not None, "The tray icon vanished when the panel was hidden"

        # Reproduce the shell's version-4 icon selection message at the app's own
        # hidden window. No test moves the system mouse or types on the desktop.
        xy = (((left + right) // 2) & 0xFFFF) | ((((top + bottom) // 2) & 0xFFFF) << 16)
        icon_id = 1
        select = (icon_id << 16) | 0x0400  # NIN_SELECT
        win32gui.PostMessage(receiver, win32con.WM_APP + 17, xy, select)
        wait_for(lambda: win32gui.IsWindowVisible(panel), "tray selection to restore the panel")

        # Open the actual tray menu and inspect its accessible controls. The
        # existing GUI test already uses pywinauto on this disposable runner.
        from pywinauto import Desktop
        context_menu = (icon_id << 16) | win32con.WM_CONTEXTMENU
        win32gui.PostMessage(receiver, win32con.WM_APP + 17, xy, context_menu)
        menu = Desktop(backend="uia").window(process=pid, class_name="#32768")
        menu.wait("visible", timeout=10)
        for label in ("Показать панель", "Скрыть панель", "Выйти"):
            menu.child_window(title=label, control_type="MenuItem").wait("visible", timeout=5)
        win32gui.PostMessage(receiver, win32con.WM_CANCELMODE, 0, 0)
        menu.wait_not("visible", timeout=5)

        # Windows delivers tray menu selections to this same owner as WM_COMMAND.
        win32gui.PostMessage(receiver, win32con.WM_COMMAND, 2, 0)  # Hide
        wait_for(lambda: not win32gui.IsWindowVisible(panel), "the Hide menu command")
        win32gui.PostMessage(receiver, win32con.WM_COMMAND, 1, 0)  # Show
        wait_for(lambda: win32gui.IsWindowVisible(panel), "the Show menu command")
        win32gui.PostMessage(receiver, win32con.WM_COMMAND, 3, 0)  # Quit
        assert win32event.WaitForSingleObject(handle, 15000) == win32event.WAIT_OBJECT_0
        wait_for(lambda: icon_rect() is None, "Explorer to remove the icon on Quit")
    finally:
        handle.Close()


def main():
    if (sys.platform != "win32" or os.getenv("CI") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"):
        raise SystemExit("This test requires a GitHub-hosted Windows runner.")
    from pywinauto import Desktop
    from pywinauto.win32defines import BM_CLICK

    installer = Path(sys.argv[1]).resolve(strict=True)
    desktop = Desktop(backend="win32")
    ensure_explorer()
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
        verify_tray(overlay)
        print("One-click install, Explorer icon registration, hide, restore and tray quit passed.")


if __name__ == "__main__":
    main()
