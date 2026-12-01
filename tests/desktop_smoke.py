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
        matches = [row for row in overlay.rows.body.winfo_children() if name in texts(row)]
        assert len(matches) == 1, f"Missing or ambiguous player row: {name!r}"
        assert expected in texts(matches[0]), f"No {expected!r} mark alongside {name!r}"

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
                sid = "76561198000000001"
                first = player(1, sid, "Орион")
                second = player(2, "-", "Марк")
                third = player(3, "-", "Луна")
                emit("roster", "game", first, second, third)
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

                overlay.pending_button.invoke()
                update()
                press(overlay.rows.body, "Разобрать")
                report = overlay.open_report
                assert report is not None and report.winfo_ismapped()
                press(report, "Ливер")
                note = next(child for child in children(report) if isinstance(child, tk.Text))
                note.insert("1.0", "Вышел на третьем ходу")
                press(report, "Сохранить")
                assert not store.pending()
                assert store.lookup("Орион", sid)["note"] == "Вышел на третьем ходу"

                emit("left", "game", second)
                press(overlay.alert, "По договорённости")
                emit("roster", "game", third)
                emit("closed", "game")
                overlay.lobby_button.invoke()
                update()
                press(overlay.rows.body, "Отметить «Остался»")
                assert store.lookup("Луна")["count"] == 1

                # A renamed player with the same SteamID should get the saved badge.
                emit("roster", "lobby", player(4, sid, "Новое имя"), second, third)
                badge("Новое имя", "Ливер")
                badge("Марк", "Ушёл по договорённости")
                badge("Луна", "Остался до конца")
                assert "Последний состав матча" not in texts(overlay.rows.body)
                assert not store.pending()
        finally:
            root.destroy()
            store.close()
        assert not errors, "".join(errors)
    print("Windows desktop smoke passed.")


if __name__ == "__main__":
    run()
