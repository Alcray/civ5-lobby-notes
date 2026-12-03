"""Real-window smoke test for an isolated, GitHub-hosted Windows runner."""
import os
from pathlib import Path
import sys
import tempfile
import traceback


def run():
    if (sys.platform != "win32" or os.getenv("CI") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"):
        raise SystemExit("The desktop smoke test requires a GitHub-hosted Windows CI runner.")

    import tkinter as tk
    from unittest.mock import patch

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.feed import Monitor
    from app import flyout
    from app.store import Store
    from app.ui import Overlay

    def children(parent):
        for child in parent.winfo_children():
            yield child
            yield from children(child)

    def texts(parent):
        return {child.cget("text") for child in children(parent) if isinstance(child, tk.Label)}

    def press(parent, label):
        buttons = [child for child in children(parent) if isinstance(child, tk.Button)
                   and child.winfo_ismapped() and child.cget("text").removeprefix("○   ") == label]
        assert len(buttons) == 1, f"Expected one visible button {label!r}, found {len(buttons)}"
        buttons[0].invoke()
        update()

    def player(slot, steam_id, name):
        return f"{slot},{steam_id},{name.encode('utf-8').hex().upper()}"

    def emit(kind, phase, *players):
        context = "LedgerGame" if phase == "game" else "LedgerLobby"
        message = f"[12345.001] {context}: CIV5LN1|{kind}|{phase}|{';'.join(players)}\n"
        with log.open("ab") as stream:
            stream.write(message.encode("ascii"))
        monitor.poll()
        update()

    def update():
        root.update()
        assert not errors, "".join(errors)

    def badge(name, expected):
        rows = overlay.corner_rows if overlay.compact else overlay.rows.body
        matches = [row for row in rows.winfo_children() if name in texts(row)]
        assert len(matches) == 1, f"Missing or ambiguous player row: {name!r}"
        assert expected in texts(matches[0]), f"No {expected!r} mark alongside {name!r}"

    def save_preview():
        destination = os.getenv("CIV5_NOTES_PREVIEW")
        if not destination:
            return
        from PIL import ImageGrab
        width, height = root.winfo_width(), root.winfo_height()
        left, top = root.winfo_rootx(), root.winfo_rooty()
        bounds = (left, top, left + width, top + height)
        images = (lambda: ImageGrab.grab(bbox=bounds, all_screens=True),
                  lambda: ImageGrab.grab(window=root.winfo_id()))
        for capture in images:
            image = capture().convert("RGB")
            colors = {color: count for count, color in image.getcolors(image.width * image.height)}
            if image.size == (width, height) and colors.get((25, 32, 30), 0) > 100:
                path = Path(destination)
                path.parent.mkdir(parents=True, exist_ok=True)
                image.save(path)
                return
        raise AssertionError("Missing compact panel in the preview capture")

    errors = []
    # The desktop runner never connects to the game, Steam or a user's database.
    with tempfile.TemporaryDirectory() as directory:
        database = Path(directory) / "smoke.sqlite3"
        log = Path(directory) / "Lua.log"
        log.touch()
        root = tk.Tk()
        root.report_callback_exception = lambda *exc: errors.extend(traceback.format_exception(*exc))
        store = Store(database)
        try:
            # Treat any error dialog as a failed callback instead of blocking CI.
            with patch("tkinter.messagebox.showerror", side_effect=AssertionError("Unexpected error dialog")):
                overlay = Overlay(root, store)
                monitor = Monitor(log, store, overlay, "Ожидание тестового лобби")
                monitor.poll()
                update()
                assert overlay.compact and overlay.corner.winfo_ismapped()
                idle_height = root.winfo_height()
                scale = root.winfo_fpixels("1i") / 96
                assert root.winfo_width() <= round(325 * scale)
                assert idle_height <= round(95 * scale)
                sid = "76561198000000001"
                first = player(1, sid, "Орион")
                second = player(2, "-", "Марк")
                third = player(3, "-", "Луна")
                emit("roster", "game", first, second, third)
                assert root.winfo_height() > idle_height
                badge("Орион", "Без отметки")

                emit("left", "game", first)
                emit("roster", "game", second, third)
                assert overlay.alert.winfo_ismapped()
                assert "Орион" in texts(overlay.alert)
                assert not any(isinstance(child, tk.Toplevel) for child in children(root))
                press(overlay.alert, "Позже")
                assert not overlay.alert.winfo_ismapped()
                probe = Store(database)
                try:
                    assert [row["name"] for row in probe.pending()] == ["Орион"]
                    assert probe.lookup("Орион", sid) is None
                finally:
                    probe.close()

                press(overlay.corner_rows, "Без оценки · 1")
                assert not overlay.compact and overlay.pending_button.winfo_ismapped()
                press(overlay.rows.body, "Выбрать отметку…")
                report = overlay.open_report
                assert report is not None and report.winfo_ismapped()
                press(report, "Ливер")
                assert store.lookup("Орион", sid) is None
                note = next(child for child in children(report) if isinstance(child, tk.Text))
                note.insert("1.0", "Вышел на третьем ходу")
                press(report, "Сохранить отметку")
                assert not store.pending()
                assert store.lookup("Орион", sid)["note"] == "Вышел на третьем ходу"

                emit("left", "game", second)
                emit("roster", "game", third)
                press(overlay.alert, "Да, ливер")
                press(overlay.open_report, "Ушёл по договорённости")
                press(overlay.open_report, "Сохранить отметку")
                emit("closed", "game")
                overlay.lobby_button.invoke()
                update()
                assert store.lookup("Луна") is None
                overlay.matches_button.invoke()
                update()
                assert store.matches()[0]["players"] == 3

                # A renamed player with the same SteamID should get the saved badge.
                emit("roster", "lobby", player(4, sid, "Новое имя"), second, third)
                overlay.lobby_button.invoke()
                update()
                badge("Новое имя", "Ливер")
                badge("Марк", "Ушёл по договорённости")
                badge("Луна", "Без отметки")
                assert "Последний состав матча" not in texts(overlay.rows.body)
                assert not store.pending()
                press(overlay.full, "Компактный вид")
                assert overlay.compact
                badge("Новое имя", "Ливер  1/1")
                badge("Марк", "По договорённости  0/1")
                badge("Луна", "Без отметки")
                save_preview()

                # More than four players: the returning leaver remains in view.
                crowded = [player(i + 6, "-", f"Гость {i}") for i in range(5)]
                emit("roster", "lobby", *crowded, player(4, sid, "Новое имя"))
                badge("Новое имя", "Ливер  1/1")
                press(overlay.corner_rows, "Все игроки · 6")
                assert not overlay.compact
                badge("Гость 4", "Без отметки")
                press(overlay.full, "Компактный вид")
                press(overlay.corner, "Открыть журнал")
                assert not overlay.compact and overlay.full.winfo_ismapped()
                overlay._detail({"name": "Гость 4", "steam_id": None})
                update()
                detail, = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_ismapped()]
                press(detail, "Пометка")
                editor, = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)
                           and w.title() == "Личная пометка"]
                next(w for w in children(editor) if isinstance(w, tk.Entry)).insert(0, "Моя пометка")
                press(editor, "Сохранить")
                assert "Моя пометка" in texts(detail)
                detail.destroy()
                press(overlay.full, "Компактный вид")
                badge("Гость 4", "Моя пометка")
                overlay._detail({"name": "Новое имя", "steam_id": sid})
                update()
                detail, = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_ismapped()]
                press(detail, "Изменить…")
                editor, = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)
                           and w.title() == "Изменить отметку"]
                press(editor, "Снять отметку")
                assert store.lookup("Новое имя", sid) is None
                assert store.pending()[0]["steam_id"] == sid
                detail.destroy()
                overlay.hide()
                update()

                # Use real Win32 buttons while the journal is hidden in the tray.
                def popup_button(caption):
                    hwnd = overlay.departure_prompt.hwnd
                    child = flyout.user.FindWindowExW(hwnd, None, "BUTTON", caption)
                    assert child and flyout.user.IsWindowVisible(hwnd)
                    flyout.user.SendMessageW(child, 0x00F5, 0, 0)  # BM_CLICK
                    update()

                fourth = player(4, "-", "Aster")
                emit("roster", "game", first, second, third, fourth)
                foreground = flyout.user.GetForegroundWindow()
                emit("left", "game", second)
                assert overlay.departure_prompt.hwnd and root.state() == "withdrawn"
                assert flyout.user.GetForegroundWindow() == foreground
                emit("left", "game", third)
                assert overlay.alert_player["name"] == "Марк"
                popup_button("Нет")
                assert overlay.alert_player["name"] == "Луна"
                popup_button("Да, ливер")
                assert not store.lookup("Луна") and overlay.open_report.winfo_ismapped()
                press(overlay.open_report, "Сохранить отметку")
                assert store.lookup("Луна")["status"] == "leaver"
                overlay.hide()
                overlay.DEPARTURE_TIMEOUT_MS = 10
                emit("left", "game", fourth)
                root.after(80, root.quit)
                root.mainloop()
                assert overlay.alert_player is None and overlay.departure_prompt is None
                assert any(p["name"] == "Aster" for p in store.pending())
        finally:
            root.destroy()
            store.close()
        assert not errors, "".join(errors)
    print("Windows desktop smoke passed.")


if __name__ == "__main__":
    run()
