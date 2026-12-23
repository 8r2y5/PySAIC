# Chatting in game

Press `Enter` to open the chat. What opens depends on what you picked when you installed PySAIC: the **PDA** chat or the small **chat window**.

| | PDA | Chat window |
|---|---|---|
| Start typing | Click the message line | Right away |
| Send | `Enter` | `Enter`, which also closes the window |
| Stop without sending | `Esc` | `Esc` |
| You need | A PDA in its slot in your inventory | Nothing |

If "[SIGNAL LOST]" shows up instead, you are in an emission, a psy storm or underground: [Emissions and signal loss](EMISSIONS_AND_SIGNAL.md#signal-loss).

## Typing

- Type the first two letters of a nick or more and press `Tab` to complete it. Press it again for the next player.
- In the chat window, `Ctrl+Backspace` deletes a whole word.
- All [commands](../README.md#commands) work in game too.

## Whispering

The start of the message line shows who you are talking to: **[Say]** is the whole channel, **[nick]** is one player. While you whisper, everything you type goes only to that player.

```mermaid
flowchart LR
    S["[Say]<br/>everyone reads it"] -- "/w PlayerB" --> W["[PlayerB]<br/>only PlayerB reads it"]
    W -- "/s" --> S
```

| Type | What it does |
|---|---|
| `/w [nick]` | Switches to whispering that player |
| `/w [nick] [message]` | The same, and sends the message |
| `/r` | Switches to the player you last had a private message with |
| `/s` | Switches back to the channel |
| `/s [message]` | The same, and sends the message |

- It switches when you press `Enter`, or already when you press space after the nick, `/r` or `/s`, so you can keep typing.
- `/msg`, `/m`, `/dm` and `/priv` work the same as `/w`.
- Other commands, like `/trade`, still work while you whisper.
- After you load a save you are back on **[Say]**.

The app's message line works the same way. There, `/w` opens that player's private chat tab and `/s` goes back to the main tab.

## The player list

Right-click a player to **Send direct message**, **Start trade** or **Place bounty**. Trading and bounties have their own guides: [Trading](TRADING.md), [Bounty squads](BOUNTY_SQUADS.md).

How players look and how they are sorted is set in the app, in `Options` -> `Appearance`.

## Older messages

- The game keeps the last 100 messages. Scroll with the mouse wheel or the scroll bar.
- After you restart PySAIC, your last saved messages are there again. Messages from other days show the date too.
- In the PDA, **Sort messages by newest** changes the order: ticked, the newest message is at the bottom, unticked, at the top.
- For anything older, use the app: [Chat history](CHAT_HISTORY.md).

**Messages you missed** while you were AFK, loading a save or changing maps pop up when you are back, with the time they were sent. Up to 15 of the newest ones pop up. If there were more, a message tells you how many, and you can read them in the chat.

## Muting pop-ups

If the chat gets too busy, set a key that turns pop-ups off and on: in the game's menu, open MCM -> **PySAIC** -> **Mute chat pop-ups**. No key is set at first.

| | While muted |
|---|---|
| Channel messages | No pop-up and no sound, but you can still read them in the chat |
| Direct messages, trades, money and PySAIC's own messages | Still pop up |

PySAIC counts the messages you didn't see. If you load a save while muted, it tells you how many are waiting, and opening the chat resets the count. The chat stays muted after a restart, until you press the key again.

## Settings in MCM

These are in the game, in MCM -> **PySAIC**. You need Mod Configuration Menu for them.

| Setting | Default | What it does |
|---|---|---|
| **Mute chat pop-ups** | no key | The key above, on its own or with Shift, Ctrl or Alt. |
| **Keep chat in the PDA message log** | off | Also saves chat pop-ups in the game's own message log. Handy if you only use the chat window. |
| **Chat keyboard layout** | usa | The layout you type with in the PDA chat. Change it if you get the wrong letters. PDA version only. |
| **Chat Cyrillic keyboard layout** | russian | The layout used when **Type in cyrillic** is ticked in the PDA chat. PDA version only. |

## Settings in the app

In `Options` -> `Notifications` -> **In-game news**:

- **Play sound** turns the sound of new messages in game on or off.
- **Display duration (milliseconds)** is how long a pop-up stays on the screen. 1000 is one second.

### Changing the chat key

There is no option for this yet, but you can change it in a file:

1. Close PySAIC and open `%appdata%\PySAIC\config.yml` in Notepad.
2. Change `DIK_RETURN` in the line `chat_key: DIK_RETURN`, for example to `DIK_INSERT`. Letters and numbers are written the same way (`DIK_T`), but don't use them with the PDA chat: there the chat key also sends your message, so you couldn't type that letter.
3. Save the file and start PySAIC.

The key that completes nicks is in the line `nick_auto_complete_key: DIK_TAB`.
