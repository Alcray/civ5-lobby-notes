# Civ V Lobby Notes · Quick guide

Start Civ V as usual. Lobby Notes starts in the Windows tray and shows the marks you saved when you host or join a multiplayer lobby. The screenshots below use sample players and simulated game events.

![The panel opened beside the Windows notification area, with leaver, agreed exit and stayed marks for three sample players](screenshots/tray-panel.png)

Click the **Civ V Lobby Notes** icon beside the clock to open the panel beside that icon. If Windows puts it under **^**, click it there or drag it beside the clock. Click **×** to hide the panel and keep tracking. Right-click the icon and choose **Выйти** to quit tracking until the next time you launch the game.

[Download the illustrated guide to the v1.0 full journal (PDF)](https://github.com/Alcray/civ5-lobby-notes/releases/download/v1.0.0/Civ-V-Lobby-Notes-Guide.pdf)

## 1. Install and see marks in a lobby

Run **CivVLobbyNotes-Setup.exe** and click **Установить** (Install). Setup finds the Steam and profile folders and connects the game. If Civ V is running, it finishes connecting after you exit. A small helper starts at Windows sign-in and watches for Civ V, whether you launch it from Steam or a shortcut. [Download the installer](https://github.com/Alcray/civ5-lobby-notes/releases/latest)

1. Use windowed or borderless mode and host or join a multiplayer lobby. As soon as Civ V reports another player, a 15-second preview beside the tray shows your saved marks and keeps keyboard focus in the game. The preview appears once per lobby. If the overlay starts after you join, the game's next roster update normally arrives within 12 seconds.
2. Click the tray icon whenever you want to interact with the list. The compact panel shows up to four players and puts players whose latest mark is **Ливер** first. **Все игроки** opens the whole roster. Click **Открыть журнал** for the full journal or **Компактный вид** to return to the small panel.
3. If setup couldn't locate your installation, open **Журнал → Подключение игры**. Choose the game folder containing **Assets** and the profile folder containing **config.ini**. Close Civ V, then click **Подключить / обновить** (Connect / update).

![Connection dialog with the game and profile folders and the connect button](screenshots/01-connect.png)

## 2. Decide how to record a departure

When Civ V reports that someone has disconnected and other players are still connected, a small question appears beside the Windows clock or in the open journal. It names the player and keeps keyboard focus in the game. If two players leave in succession, each gets a separate question. Lobby exits and a host change alone stay silent.

| Button | Action |
| --- | --- |
| **Да, ливер** | Review the player’s name and press **Сохранить отметку** to confirm. You can also choose **Ушёл по договорённости** here. |
| **Нет** | Dismiss this departure without giving the player a mark. |
| **Позже** or no answer for 20 seconds | Keep the departure under **Без оценки** and show the next question, if any. |

A quick reconnect withdraws an unanswered question. When all other players disappear together, the journal treats it as a lost connection.

## 3. Review the match roster

Open **Матчи → Состав матча** to see the players observed in a multiplayer session. The roster is saved automatically. A neutral appearance never adds a leaver or stayed result.

## 4. Recognize someone in the next lobby

Beside each player, the panel shows the most recent mark you saved. **Ворон** has the **Ливер** badge and **Ливов 1/2**. You recorded two outcomes for this player, including one unapproved exit. **Маяк** has the agreed-departure badge, and **Луна** has the stayed-to-the-end badge. Their counters both read **0/1**.

![New lobby displaying the saved leaver, agreed departure and stayed badges](screenshots/05-next-lobby.png)

Click a player to see their previous outcomes and notes. Use **Мои отметки** (My marks) to find someone later and **Изменить…** (Edit) to correct an entry or **Снять отметку** to withdraw it. The panel can recognize a renamed player when the game supplies their SteamID64. Name-only entries match by nickname and can coincide for two different people.

**Ctrl+Shift+F9** hides or restores the panel when the shortcut is available. If it was minimized when someone left, open **Без оценки** to review the event. Your journal is stored on your PC.
