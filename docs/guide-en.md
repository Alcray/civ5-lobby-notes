# Civ V Lobby Notes · Quick guide

Keep the panel open while you play. It remembers the outcomes you record for each player and shows them when you host or join another lobby. The screenshots show version 1.0.0 with example players and simulated game events.

[Download this illustrated guide as a PDF](https://github.com/Alcray/civ5-lobby-notes/releases/download/v1.0.0/Civ-V-Lobby-Notes-Guide.pdf)

## 1. Connect the overlay after your match

Close Civ V and run **CivVLobbyNotes-Setup.exe**. If you also want to update your existing mods, the installer offers to open your copy of **CivVModInstaller.exe**. Open **Civ V Lobby Notes** from the Start menu. [Download the installer](https://github.com/Alcray/civ5-lobby-notes/releases/tag/v1.0.0)

1. Click **Подключение игры** (Game connection) at the bottom right of the panel.
2. Check the two paths in the dialog. The first folder should contain the game's **Assets** directory. The second should contain your **config.ini**. If your Documents folder is in OneDrive, use the profile folder there. **Обзор…** means *Browse*.
3. Click **Подключить / обновить** (Connect / update). Then start Civ V in windowed or borderless mode. Leave **Поверх окон** (Always on top) checked.
4. Host or join a multiplayer lobby. When the bottom line reads **Лобби · подключено** (Lobby connected), the overlay is receiving the roster. Allow about 12 seconds for a refresh.

![Connection dialog with the game and profile folders and the connect button](screenshots/01-connect.png)

## 2. Decide how to record a departure

When a player disconnects during a match, a card appears inside the panel. Leaving the pregame lobby only updates its roster. Keep the overlay running to catch in-game disconnects.

![In-match departure card for Маяк](screenshots/02-departure.png)

| Button | When to use it |
| --- | --- |
| **Ливер** | You judge that the player quit without agreement. One click saves that mark. |
| **По договорённости** | The group agreed to the exit. One click saves an agreed departure. |
| **Подробнее** | Open the detailed form to add a reason, or select **Не учитывать** to ignore a technical disconnect. |
| **Позже** | Decide later. Reopen the event through **Выходы → Разобрать** (Departures → Review). It survives an app restart. |

For example, **Маяк** lost their capital, asked in chat, and got permission to leave. Select **Подробнее → Ушёл по договорённости**, type the reason in **Заметка**, then click **Сохранить**. The quick **По договорённости** button saves the same outcome without a note.

![Detailed agreed departure with a note about the player's capital](screenshots/03-agreed-note.png)

## 3. Mark someone who stayed

When the match closes, **Последний состав матча** shows the last known roster. Beside each player who finished, click **Отметить «Остался»** before opening the next lobby. You can also click a player during the match and choose **Записать результат → Остался до конца → Сохранить**.

![Last roster with the action to mark Луна as having stayed](screenshots/04-finish.png)

## 4. Recognize someone in the next lobby

Beside each player, the panel shows the most recent mark you saved. **Ворон** has the **Ливер** badge and **Ливов 1/2**. You recorded two outcomes for this player, including one unapproved exit. **Маяк** has the agreed-departure badge, and **Луна** has the stayed-to-the-end badge. Their counters both read **0/1**.

![New lobby displaying the saved leaver, agreed departure and stayed badges](screenshots/05-next-lobby.png)

Click a player to see their previous outcomes and notes. Use **История** (History) to find someone later and **Исправить** (Edit) to correct an entry. The panel can recognize a renamed player when the game supplies their SteamID64. Name-only entries match by nickname and can coincide for two different people.

**Ctrl+Shift+F9** hides or restores the panel when the shortcut is available. If it was minimized when someone left, open **Выходы** to review the event. Your journal is stored on your PC.
