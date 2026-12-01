# Civ V Lobby Notes · Quick guide

Keep the panel open while you play. It remembers the outcomes you record for each player and shows them when you host or join another lobby. Version 1.1 opens a compact panel in the upper-right corner. The full-journal examples below show sample players and simulated game events.

![Version 1.1 compact panel with three example players and their personal marks](screenshots/compact-panel.png)

Version 1.1.1 adds a **Civ V Lobby Notes** icon in the Windows notification area. Click **×** to hide the panel and keep tracking. Click the icon to reopen it or right-click → **Выйти** to quit. If the icon appears under **^**, drag it beside the clock to keep it visible.

[Download the illustrated guide to the v1.0 full journal (PDF)](https://github.com/Alcray/civ5-lobby-notes/releases/download/v1.0.0/Civ-V-Lobby-Notes-Guide.pdf)

## 1. Install and open the corner panel

Run **CivVLobbyNotes-Setup.exe** and click **Установить** (Install). Setup finds the Steam and profile folders, connects the game, and opens the corner panel. If Civ V is running, setup waits for the game to exit before connecting. In that case, open **Civ V Lobby Notes** from Start before the next match. [Download the installer](https://github.com/Alcray/civ5-lobby-notes/releases/latest)

1. Keep the panel open and start Civ V in windowed or borderless mode. Host or join a multiplayer lobby. **Лобби · подключено** (Lobby connected) means the roster is arriving. Allow about 12 seconds for a refresh.
2. Click **Журнал** to expand the panel or **В угол** to return it to the corner. The corner shows up to four players and puts players whose latest mark is **Ливер** first. **Все игроки** opens the whole roster.
3. If setup couldn't locate your installation, open **Журнал → Подключение игры**. Choose the game folder containing **Assets** and the profile folder containing **config.ini**. Close Civ V, then click **Подключить / обновить** (Connect / update).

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
