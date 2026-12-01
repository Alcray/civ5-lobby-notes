"""Exercise the normal installer on a disposable Windows desktop with one button click."""
import os
from contextlib import contextmanager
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


def tray_window():
    import win32gui
    return win32gui.FindWindow("CivVLobbyNotes.TrayWindow", None)


def close_test_tray():
    import win32con
    import win32gui
    receiver = tray_window()
    if receiver:
        import win32api
        import win32event
        import win32process
        _, pid = win32process.GetWindowThreadProcessId(receiver)
        handle = win32api.OpenProcess(win32con.SYNCHRONIZE, False, pid)
        win32gui.PostMessage(receiver, win32con.WM_COMMAND, 3, 0)
        try:
            assert win32event.WaitForSingleObject(handle, 15000) == win32event.WAIT_OBJECT_0
        finally:
            handle.Close()


def compile_game_fixture(directory):
    """Build a two-line stand-in for the game; only the name and a foreground window matter."""
    import json
    data = Path(os.environ["LOCALAPPDATA"]) / "CivVLobbyNotes"
    paths = json.loads((data / "paths.json").read_text(encoding="utf-8"))
    game = Path(paths["game"])
    assert game.is_relative_to(os.environ["RUNNER_TEMP"])
    executable = game / "CivilizationV_DX11.exe"
    code = directory / "LobbyFixture.cs"
    code.write_text('using System; using System.Windows.Forms; class LobbyFixture {'
                    '[STAThread] static void Main() { Application.Run(new Form {'
                    'Text = "Civ V Lobby Notes CI game fixture", Width = 460, Height = 200}); } }')
    csc = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([str(csc), "/nologo", "/target:winexe", "/r:System.Windows.Forms.dll",
                    "/r:System.Drawing.dll", f"/out:{executable}", str(code)], check=True)
    log = Path(paths["user"]) / "Logs/Lua.log"
    log.parent.mkdir(exist_ok=True)
    log.touch()
    from app.store import Store
    db = Store(data / "notes.sqlite3")
    try:
        db.record("Beacon", "76561198000000003", "leaver")
        db.record("Orion", None, "agreed")
        db.set_annotation("Orion", None, "Личная пометка", "Тест")
        db.record("Luna", None, "stayed")
    finally:
        db.close()
    return executable, log


@contextmanager
def running_game(executable):
    import win32con
    import win32gui
    import win32process
    process = subprocess.Popen([str(executable)])
    hwnd = None
    try:
        hwnd = wait_for(lambda: win32gui.FindWindow(None, "Civ V Lobby Notes CI game fixture"), "test game")
        assert win32process.GetWindowThreadProcessId(hwnd)[1] == process.pid
        yield hwnd
    finally:
        if hwnd and win32gui.IsWindow(hwnd):
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def assert_near(rect, x, y):
    left, top, right, bottom = rect
    assert (max(left-x, x-right, 0) < 70 and max(top-y, y-bottom, 0) < 70), (
        f"Panel {rect} did not open beside tray activation at {(x, y)}")


def preview():
    import win32gui
    handle = win32gui.FindWindow(None, "Civ V Lobby Watch — lobby marks")
    return handle if handle and win32gui.IsWindowVisible(handle) else None


def panel_visible(overlay):
    return overlay.exists(timeout=0) and overlay.is_visible()


def append_log(log, line):
    with log.open("a", encoding="ascii") as stream:
        stream.write(line)


def check_first_lobby(overlay, log, game_hwnd):
    import win32gui
    from pywinauto.controls.hwndwrapper import HwndWrapper
    from app.tray import icon_rect
    wait_for(tray_window, "watcher to start a tray app when the synthetic game opens", timeout=25)
    wait_for(icon_rect, "registered tray icon")
    assert not panel_visible(overlay), "Game launch opened the interactive panel before joining a lobby"
    # Arm the focus check only after launch; ordinary game startup is allowed to activate itself.
    if win32gui.GetForegroundWindow() != game_hwnd:
        win32gui.SetForegroundWindow(game_hwnd)
    wait_for(lambda: win32gui.GetForegroundWindow() == game_hwnd, "fixture game in foreground")
    assert not preview(), "Preview appeared before a lobby roster arrived"
    # The initial log attach starts at EOF. The hidden window answers messages
    # after initial setup and the first log poll have finished.
    win32gui.SendMessageTimeout(tray_window(), 0, 0, 0, 2, 5000)
    mark = ("[123.5] LedgerLobby: CIV5LN1|roster|lobby|"
            "1,76561198000000003,426561636f6e;2,-,4f72696f6e;3,-,4c756e61\n")
    append_log(log, mark)
    window = wait_for(preview, "passive lobby marks for the fresh roster")
    assert win32gui.GetForegroundWindow() == game_hwnd, "The new-lobby preview took focus from the game"
    labels = []
    def read_label(handle, _state):
        labels.append(HwndWrapper(handle).window_text())
        return True
    win32gui.EnumChildWindows(window, read_label, None)
    all_labels = " ".join(labels)
    assert "Beacon" in all_labels and "ливер" in all_labels.casefold(), all_labels
    assert "Orion" in all_labels and "Личная пометка" in all_labels, all_labels
    assert not panel_visible(overlay), "The passive view also activated the full interactive panel"
    left, top, right, bottom = icon_rect()
    assert_near(win32gui.GetWindowRect(window), (left+right)//2, (top+bottom)//2)
    return mark


def select_tray(x, y):
    import win32gui
    import win32con
    point = (x & 0xffff) | ((y & 0xffff) << 16)
    win32gui.PostMessage(tray_window(), win32con.WM_APP + 17, point, (1 << 16) | 0x0400)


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
        wait_for(lambda: positioned(panel, (left+right)//2, (top+bottom)//2), "tray-adjacent panel")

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


def positioned(panel, x, y):
    import win32gui
    try:
        assert_near(win32gui.GetWindowRect(panel), x, y)
        return True
    except AssertionError:
        return False


def capture_tray_panel(panel, rect):
    from PIL import ImageGrab
    import win32api
    import win32gui
    left, top, right, bottom = win32gui.GetWindowRect(panel)
    screen = win32api.GetMonitorInfo(win32api.MonitorFromWindow(panel))["Monitor"]
    # Include the clock and notification area on a bottom/right taskbar, while
    # keeping the test runner's other windows outside the crop.
    box = (max(screen[0], min(left, rect[0]) - 20),
           max(screen[1], min(top, rect[1]) - 16),
           min(screen[2], max(right, rect[2]) + 130),
           min(screen[3], max(bottom, rect[3]) + 45))
    ImageGrab.grab(bbox=box, all_screens=True).save("tray-panel.png")


def check_lobby_sessions(overlay, executable, log):
    from app.tray import icon_rect
    import win32api
    import win32con
    import win32gui
    with running_game(executable) as game:
        marker = check_first_lobby(overlay, log, game)
        rect = icon_rect()
        x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
        select_tray(x, y)
        overlay.wait("visible", timeout=15)
        panel = overlay.wrapper_object().handle
        wait_for(lambda: positioned(panel, x, y) and not preview(), "panel by the registered icon")
        win32gui.RedrawWindow(panel, None, 0, win32con.RDW_UPDATENOW | win32con.RDW_ALLCHILDREN)
        capture_tray_panel(panel, rect)
        win32gui.PostMessage(panel, win32con.WM_CLOSE, 0, 0)
        wait_for(lambda: not win32gui.IsWindowVisible(panel), "manual dismissal")
        append_log(log, marker)
        time.sleep(2)
        assert not preview() and not win32gui.IsWindowVisible(panel), "A lobby heartbeat reopened the panel"
        append_log(log, "[123.6] LedgerLobby: CIV5LN1|closed|lobby|\n" + marker)
        wait_for(preview, "marks on entering the next lobby")

        # Explorer can close the overflow flyout before the callback reaches
        # the app. In that case the callback coordinate differs from icon_rect.
        left, top, right, bottom = win32api.GetMonitorInfo(win32api.MonitorFromWindow(game))["Work"]
        x = left + (right-left)//4
        y = bottom - min(100, (bottom-top)//4)
        select_tray(x, y)
        wait_for(lambda: win32gui.IsWindowVisible(panel) and positioned(panel, x, y),
                 "panel beside the actual overflow click")
        verify_tray(overlay)
        time.sleep(4.5)
        assert not tray_window(), "Watcher immediately reopened a tray app the user quit"
    # Let the game watcher observe the session boundary before starting another.
    time.sleep(3.5)
    with running_game(executable):
        wait_for(tray_window, "automatic tray launch for the next game session", timeout=25)
        wait_for(icon_rect, "the relaunched icon to register")
        assert not panel_visible(overlay) and not preview(), "Relaunch displayed a stale lobby"
        close_test_tray()


def main():
    if (sys.platform != "win32" or os.getenv("CI") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"):
        raise SystemExit("This test requires a GitHub-hosted Windows runner.")
    from pywinauto import Desktop
    from pywinauto.win32defines import BM_CLICK
    from installer_fixture import check_watch_install
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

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
        wait_for(tray_window, "hidden tray app after one-click installation", timeout=30)
        check_watch_install(True)
        assert not panel_visible(overlay), "Interactive installation opened a floating panel"
        close_test_tray()
        executable, game_log = compile_game_fixture(Path(folder))
        check_lobby_sessions(overlay, executable, game_log)
        print("One-click install, game-triggered tray startup, saved lobby marks, focus, "
              "click position, dismiss, quit and relaunch passed.")


if __name__ == "__main__":
    main()
