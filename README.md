# Python Stalker Anomaly IRC Client (PySAIC)

**PySAIC** is a standalone, feature-rich in-game IRC chat and multiplayer interaction client for *S.T.A.L.K.E.R.: Anomaly*, built from scratch in Python. While it is a separate project and **not** a fork or continuation of [CRCR / Chernobyl Relay Chat Rebirth](https://github.com/8r2y5/Chernobyl-Relay-Chat-Rebirth), it is protocol-compatible with CRCR so players using either client can see and chat with each other seamlessly.

Beyond basic chat, PySAIC adds deep gameplay integration—including **cross-modpack item trading**, **money transfers**, **synced emissions**, **dynamic radio signal loss**, **bounty squads**, and **travel/death reports**. Made for *S.T.A.L.K.E.R.: Anomaly* 1.5.3 and modpacks based on it.

![preview](preview3.png)
![preview](preview1.png)
![preview](preview2.png)

## Stable
<a href="https://github.com/8r2y5/PySAIC/releases/latest"><img src="https://img.shields.io/badge/Download-something?style=for-the-badge&link=https://github.com/8r2y5/PySAIC/releases/latest" alt="Download Stable"></a>

![Version](https://img.shields.io/github/v/release/8r2y5/PySAIC?style=flat-square) ![License](https://img.shields.io/github/license/8r2y5/PySAIC?style=flat-square) ![Downloads](https://img.shields.io/github/downloads/8r2y5/PySAIC/total?style=flat-square)

# Guides
| Guide | What's inside |
|---|---|
| [Installation and troubleshooting](docs/INSTALLATION.md) | What to pick in the installer, mod order, updating, and what to do when something doesn't work |
| [Chatting in game](docs/CHATTING_IN_GAME.md) | Whispering, muting pop-ups, older messages, keyboard layouts |
| [Trading](docs/TRADING.md) | Swapping items with other players, step by step |
| [Bounty squads](docs/BOUNTY_SQUADS.md) | Sending hostile squads, prices, and rules for squads sent after you |
| [Emissions and signal loss](docs/EMISSIONS_AND_SIGNAL.md) | Emissions shared between players, and what they do to your chat |
| [Blocking](docs/BLOCKING.md) | Blocking players and words, and trying a block out first |
| [Chat history](docs/CHAT_HISTORY.md) | Reading, searching and saving your old messages |
| [Colors and themes](docs/COLORS.md) | Changing the app's colors, making and sharing themes |
| [Writing your own messages](docs/CUSTOM_MESSAGES.md) | Your own death, travel and bounty texts, and names for places and maps |
| [Servers and Twitch](docs/SERVERS.md) | Using your own server or channel, or your Twitch chat |

# Features
- **Chat in your PDA or in a small chatbox**
  - During installation, you can choose: full PDA chat (with unread message markers and message times) or only the chatbox, without any changes to your PDA.
- **Works with Stalker Anomaly 1.5.3 and any modpack based on it**
- **Patches for:**
  - [Fatal Error](https://github.com/Ncenka/Fatal-Error)
  - [iTheon-PDA-Taskboard](https://github.com/lTheon/iTheon-PDA-Taskboard)
  - [Mod App Creator](https://github.com/Ncenka/Mod-App-Creator)
  - [MAGS Redux](https://github.com/RAX-Anomaly/MagsRedux)
- **Trade with other players**
  - Trade ANY item with ANY other player who uses PySAIC, whichever modpack or mod versions you both use: if the other player's game knows the item, you can trade it. Weapons keep their upgrades and attachments.
  - Start with `/trade [nick]` or right-click a player in the in-game chat window, then drag and drop items into your offer. Both players agree on exactly the same offer before items change hands.
  - Off until you untick **Block trades** in `Options` -> `Players`.
  - How it all works, with pictures: [Trading guide](docs/TRADING.md).
- **Bounty squads**
  - Pay rubles to send a hostile squad after another player with `/bounty [nick]` or **Place bounty** in the in-game player list, or set your own rules for who may send squads after you. Wipe out a squad sent after you and you keep the bounty. Off until you turn it on in `Options` -> `Players` -> **Bounty squads**.
  - How it all works, with pictures: [Bounty squads guide](docs/BOUNTY_SQUADS.md).
- **Money Transfer**
  - Send money to other players in-game with `/pay`.
- **Private Messaging**
  - Send private messages to other players in-game with `/msg`, or right-click a player in the in-game chat window. New private messages also show up in your main chat, so you don't miss them.
  - `/w [nick]` keeps you whispering to that player until you type `/s`: [Chatting in game](docs/CHATTING_IN_GAME.md#whispering).
- **Death reports**
  - When a player dies, chat tells everyone who or what killed them and where, e.g. "in Cordon near Rookie Village".
  - If a mutant or NPC hurt you in the last few seconds before you died (or the last minute if you bled out), they get the blame, not radiation or an anomaly.
  - Maps from map mods are called by their name. Places PySAIC doesn't have a name for can be named by you, and you can write your own death and travel messages: [Writing your own messages](docs/CUSTOM_MESSAGES.md).
- **Travel messages**
  - Chat announces when players move to another map, in many different ways, e.g. "brzys left Rookie Village behind and just showed up in Garbage."
  - They can say where the player arrived on the new map and where they left from on the old one.
  - You choose how often others hear about your travels in `Options` -> `Gameplay` -> **Announce my map change once in (map changes)** (40 by default, 20 at least, so the chat doesn't get flooded).
- **Never miss a message**
  - Messages sent while you were AFK, loading a save or changing maps pop up in game when you're back, with the time they were sent.
  - Up to 15 of the newest ones pop up; if you missed more, one message tells you how many more are waiting in the chat history.
- **Chat history**
  - PySAIC remembers your chat, on your own computer only. Scroll up to read older messages, press `Ctrl+Shift+F` to search everything, or save it to a file with `/export`.
  - More: [Chat history guide](docs/CHAT_HISTORY.md).
- **See other players in-game**
  - Online status, avatar and faction (works with [CRCR / Chernobyl Relay Chat Rebirth](https://github.com/8r2y5/Chernobyl-Relay-Chat-Rebirth) players too).
  - For **PySAIC** players also: map, rank, reputation, AFK status and whether they are underground or in an emission.
  - Pick how players look in the in-game list in `Options` -> `Appearance` -> **Display type**, and how players are sorted, in the app and in game, in **Sort order**. With the **PySAIC Card** style, each player shows their nick, the map and, on a third line, where on the map they are, e.g. "Rookie Village".
  - Right-click a player in the in-game chat window to send them a private message or start a trade.
  - Faction colored nicknames in the user list (can be turned off in `Options` -> `Appearance` -> **Faction colored nicks**).
  - Hover over a player in the app's user list to see their reputation, map and region.
- **Synced emissions**
  - When another player gets an emission or psy storm, it can come to your game too. Off until you turn it on in `Options` -> `Gameplay`.
- **Signal loss during emissions and underground**
  - Like a real radio, your chat can get garbled or drop out while you are in an emission or underground. You choose what happens, or turn it off, in `Options` -> `Gameplay`.
  - How both work, with pictures: [Emissions and signal loss](docs/EMISSIONS_AND_SIGNAL.md).
- **Customizable**
  - Change your nickname, avatar, color theme, font and much more in the options window, which has six pages: `Profile`, `Gameplay`, `Players`, `Chat history`, `Notifications` and `Appearance`. Use the **Search** box at the top to find a setting on any page.
  - Create, pick and delete color themes, including faction colors and the chat history search colors: [Colors and themes](docs/COLORS.md).
- **Custom Avatars / Profile Picture**
  - Create your own avatar with the avatar creator in `Options` -> `Profile`. Please note only you can see it.
- **Block players and words**
  - Hide messages from players you don't want to hear from, or messages with words you don't want to see. Type `/block` to open the block list, where you can try a block out before adding it.
  - More: [Blocking guide](docs/BLOCKING.md).
- **Popup notifications** for new messages. In game you can set a key that mutes them: [Chatting in game](docs/CHATTING_IN_GAME.md#muting-pop-ups).
- **Handy chat**
  - Nickname completion (press it again to cycle through matches), clickable links (single click), `Ctrl+Backspace` to delete a whole word, and `Ctrl+F` to find words in the chat.
- **Command Support**
  - Supports various commands for managing your chat experience, see [Commands](#commands).
- **Your settings stay saved**
  - Your settings, themes, chat history and logs are kept in `%appdata%\PySAIC`, so updating PySAIC doesn't reset them.
- **Connect to other IRC servers and Twitch**
  - Use your own server or channel for your community, or chat with your Twitch viewers while you play: [Servers and Twitch guide](docs/SERVERS.md).
- **Easy Installation**
  - Fully supports Mod Organizer 2, with a step by step installer. You can also install it by hand.
- **Cross-Platform**
  - Works on Windows or Linux.
- **Supports [New Levels](https://www.moddb.com/mods/stalker-anomaly/addons/promzone-level)**
  - Compatible with Grimwood, Promzone, and Town Yuzhniy.


## Vision & Philosophy

Out in the Zone, you walk alone, **PySAIC** is not traditional co-op or server multiplayer, so you won't see other players physically walking around your world. Instead, it brings **asynchronous, *Dark Souls*-style multiplayer** to *S.T.A.L.K.E.R.: Anomaly* through your PDA or a minimal HUD chatbox:

* **Shared presence:** Hear about fellow stalkers' travels, firefights, and deaths across the Zone in real time without breaking single-player immersion.
* **Lightweight interaction:** Trade gear across modpacks, send rubles to someone in need, or weather the same emissions rolling through the Zone together.
* **Drop-in & compatible:** Runs over IRC alongside your existing save and modlist with no dedicated servers required and won't interfere with co-op mods like **xrRazom**.


## Ability to identify with IRC server
You can provide your password in `Options`.
To register your nick, type `/msg NickServ REGISTER [password] [email]` and follow the instructions.

## Commands
You can find all available commands in-game by typing `/commands` or `/help`.
All commands that need a nick can use `@` for nick completion.

| Command      | Description                                     | Usage                            | Note                                                                                                                             |
|--------------|-------------------------------------------------|----------------------------------|----------------------------------------------------------------------------------------------------------------------------------|
| `/block`     | Blocks interactions/messages with provided user | `/block add [nick]`              | On its own, opens the [block list](docs/BLOCKING.md).                                                                            |
| `/blockword` | Blocks messages that contain specified word     | `/blockword add [word]`          | On its own, opens the [block list](docs/BLOCKING.md).                                                                            |
| `/help`      | Shows help message for command                  | `/help block`                    |                                                                                                                                  |
| `/commands`  | Shows available commands                        | `/commands`                      |                                                                                                                                  |
| `/msg`       | Sends private message to user                   | `/msg [nick] [message]`          |                                                                                                                                  |
| `/m`         | Alias for `/msg`                                | `/m [nick] [message]`            |                                                                                                                                  |
| `/w`         | Alias for `/msg`                                | `/w [nick] [message]`            |                                                                                                                                  |
| `/priv`      | Alias for `/msg`                                | `/priv [nick] [message]`         |                                                                                                                                  |
| `/dm`        | Alias for `/msg`                                | `/dm [nick] [message]`           |                                                                                                                                  |
| `/nick`      | Changes your nickname in chat                   | `/nick [new nick]`               | Nick cannot contain spaces, it's an IRC limitation                                                                               |
| `/reply`     | Replies to the last private message/dm          | `/reply [message]`               |                                                                                                                                  |
| `/r`         | Alias for `/reply`                              | `/r [message]`                   |                                                                                                                                  |
| `/pay`       | Transfers money to another user                 | `/pay [nick] [amount]`           | Both need to be in-game. You can block money transfers in `Options`. Accepts short amounts, e.g. `/pay user 1.5k`.               |
| `/exit`      | Closes the client                               | `/exit`                          |                                                                                                                                  |
| `/quit`      | Alias for `/exit`                               | `/quit`                          |                                                                                                                                  |
| `/afk`       | Sets you as AFK                                 | `/afk`                           | Shows your AFK status in chat, other players can see it.                                                                         |
| `/mode`      | Sends IRC MODE command                          | `/mode [mode]`                   | [See IRC MODE](https://matrix-org.github.io/matrix-appservice-irc/latest/irc_modes.html)                                         |
| `/who`       | Sends IRC WHO command                           | `/who [nick/channel]`            |                                                                                                                                  |
| `/whois`     | Shows info about a user                         | `/whois [nick]`                  |                                                                                                                                  |
| `/whowas`    | Shows info about a user who already left        | `/whowas [nick]`                 |                                                                                                                                  |
| `/kick`      | Kicks a user from the channel                   | `/kick [nick] [reason]`          | Only works if you are a channel operator.                                                                                        |
| `/smite`     | Alias for `/kick`                               | `/smite [nick] [reason]`         |                                                                                                                                  |
| `/trade`     | Starts or accepts a trade with a user           | `/trade [nick]`                  | Both need to be in-game. `/trade cancel` cancels your trade. Unblock trades in `Options` first.                                |
| `/export`    | Saves the chat as a text or Markdown file       | `/export [txt/md]`               | Opens a window where you pick what to save.                                                                                      |
| `/bounty`    | Sends a bounty squad after a user               | `/bounty [nick]`                 | Both need to be in-game. Opens the Place Bounty window in game. The other player must allow bounties in `Options`. `/bounty ready` ends the pause after a squad that came for you.               |


# Blocking players and words
Type `/block` or `/blockword` on its own to open the block list window. To block without it, type `/block add [nick]` or `/blockword add [word]`. Both take simple patterns, e.g. `/block add Wolf*` blocks every nick that starts with "Wolf".

Patterns, testing and all the commands: [Blocking guide](docs/BLOCKING.md).

# Discord Server
<div>
    <p>
        <a href="https://discord.gg/9ef8NKjEjg">
            <img src="https://img.shields.io/discord/1254093654172110898?color=5865F2&label=Discord%20Server&logo=discord&logoColor=5865F2&style=for-the-badge" alt="Discord Server">
        </a>
    </p>
</div>

# Installation
You need the [modded exes](https://github.com/themrdemonized/xray-monolith) for Anomaly. Many modpacks, like GAMMA, already come with them.

**Mod Organizer 2 (recommended):** install the downloaded archive like any other mod. The installer walks you through the options, e.g. full PDA chat or chatbox only, and patches for other mods.

What to pick, installing by hand, updating, and what to do when something doesn't work: [Installation and troubleshooting](docs/INSTALLATION.md).

# Usage
Run `pysaic.exe` and keep it running while you play. The game can't reach the chat on its own, the app connects the two. You can start it before or after Anomaly.

```mermaid
flowchart LR
    G[Anomaly<br/>PDA or chatbox] <--> A[pysaic.exe<br/>on your computer]
    A <--> S[Chat server]
    S <--> O[Other players]
```

After connecting, click the Options button to change your name and other settings.
Once playing, press Enter (by default) to bring up the chat, Enter again to send your message, or Escape to close without sending.
You can use text commands in the game or in the app by starting with a `/`. Use `/commands` to see all available commands.

Whispering, muting pop-ups, keyboard layouts and more: [Chatting in game](docs/CHATTING_IN_GAME.md).

# Writing your own messages
You can add your own lines to death reports, travel messages and bounty texts, and name places PySAIC doesn't know. The files are in `%appdata%\PySAIC\res`, and updating PySAIC keeps the ones you changed.

How to edit them: [Writing your own messages](docs/CUSTOM_MESSAGES.md).

# Connecting to different IRC servers
The server and its channels are set in `server.yml`, in `%appdata%\PySAIC`. Close PySAIC before you edit it.

What to write in it, a ready example for Twitch, and commands to run on connect: [Servers and Twitch guide](docs/SERVERS.md).

# Custom Avatar / Profile Picture
In `Options` -> `Profile` you can set your own avatar. Uploading or creating a new one requires restarting the game.
Custom avatars are shown only to you, other players will see the default avatar based on your nickname and current faction.

# Font
Thanks to [JetBrains](https://www.jetbrains.com/lp/mono) for the great font!

# What changed?
See [CHANGELOG.md](CHANGELOG.md) for details.

# For developers
Building PySAIC from source: [Building a release](docs/BUILDING.md).
