# Python Stalker Anomaly IRC Client (PySAIC)

**PySAIC** is a standalone, feature-rich in-game IRC chat and multiplayer interaction client for *S.T.A.L.K.E.R.: Anomaly*, built from scratch in Python. While it is a separate project and **not** a fork or continuation of [CRCR / Chernobyl Relay Chat Rebirth](https://github.com/8r2y5/Chernobyl-Relay-Chat-Rebirth), it is protocol-compatible with CRCR so players using either client can see and chat with each other seamlessly.

Beyond basic chat, PySAIC adds deep gameplay integration—including **cross-modpack item trading**, **money transfers**, **synced emissions**, **dynamic radio signal loss**, and **travel/death reports**. Compatible with any *S.T.A.L.K.E.R.: Anomaly* version and modpacks.

![preview](preview1.png)

## Stable
<a href="https://github.com/8r2y5/PySAIC/releases/latest"><img src="https://img.shields.io/badge/Download-something?style=for-the-badge&link=https://github.com/8r2y5/PySAIC/releases/latest" alt="Download Stable"></a>

![Version](https://img.shields.io/github/v/release/8r2y5/PySAIC?style=flat-square) ![License](https://img.shields.io/github/license/8r2y5/PySAIC?style=flat-square) ![Downloads](https://img.shields.io/github/downloads/8r2y5/PySAIC/total?style=flat-square)

# Features
- **Chat in your PDA or in a small chatbox**
  - During installation, you can choose: full PDA chat (with unread message markers and message times) or only the chatbox, without any changes to your PDA.
- **Works with any version of Stalker Anomaly and modpack that uses it**
- **Patches for:**
  - [Fatal Error](https://github.com/Ncenka/Fatal-Error)
  - [iTheon-PDA-Taskboard](https://github.com/lTheon/iTheon-PDA-Taskboard)
  - [Mod App Creator](https://github.com/Ncenka/Mod-App-Creator)
  - [MAGS Redux](https://github.com/RAX-Anomaly/MagsRedux)
- **Trade with other players**
  - Trade ANY item with ANY other player who uses PySAIC. It does not matter which modpack or mod versions you use: if the game knows the item, you can trade it.
  - Start a trade with `/trade [nick]`, or right-click a player in the in-game chat window. When someone sends you a trade request, you get a message saying who it is: type `/trade [their nick]` within 30 seconds to accept. It shows only once per request, so nobody can flood you with them.
  - Drag-and-drop trade window that looks like your inventory: just drag items from your backpack into your offer.
  - Each offered item changes color: orange while it is being checked with the other player, green when it is ready. A line at the bottom tells you what the trade is waiting for.
  - Search box and sorting to quickly find items in your backpack. The item you clicked is highlighted in gold.
  - Weapons keep their upgrades and attachments. If the other player's game doesn't have an upgrade or attachment you offer (e.g. they use different mods), they get a message and only that item is taken out of the offer.
  - Both players agree on exactly the same offer before items change hands, so nobody can swap something at the last second.
  - The trade is canceled automatically when the other player leaves or stops responding.
  - Trade messages show only in the trade chat, so they don't fill up your main chat.
  - Trading is blocked until you untick **Block trades** in `Options` -> `Players`. While it's blocked, trade requests from other players are ignored.
- **Bounty squads**
  - Pay rubles to send a hostile squad after another player: `/bounty [nick]`, or right-click a player in the in-game chat window and pick **Place bounty**. In the window that opens, choose where the squad waits (current map, next map or a map you pick), whether it follows the player across maps, the faction, the squad and its size (1 to 20).
  - The price comes from the hunted player's game and shows how it was worked out. You pay only when their game accepts, and get your money back if the squad can't come. If they wipe out the whole squad, they get the bounty.
  - Bounties on you are off until you tick **Let other players send bounty squads after me** in `Options` -> `Players` -> **Bounty squads**, Then press **Bounty rules**: the Default profile keeps squads out of Rostok and can't be changed, so make your own copy and add Refuse or Accept rules for maps, squads, factions, squad size and more. Each Accept rule sets how many squads may hunt you at once, whether they come one after another, the pauses and the base price. You can also block players from sending you squads, or name the only players who may.
- **Money Transfer**
  - Send money to other players in-game with `/pay`.
- **Private Messaging**
  - Send private messages to other players in-game with `/msg`, or right-click a player in the in-game chat window. New private messages also show up in your main chat, so you don't miss them.
- **Death reports**
  - When a player dies, chat tells everyone who or what killed them and where, e.g. "in Cordon near Rookie Village".
  - If a mutant or NPC hurt you in the last few seconds before you died (or the last minute if you bled out), they get the blame, not radiation or an anomaly.
  - Maps from map mods are called by their name. Places PySAIC doesn't have a name for can be named by you, see [Naming places yourself](#naming-places-yourself).
- **Travel messages**
  - Chat announces when players move to another map, in many different ways, e.g. "brzys left Rookie Village behind and just showed up in Garbage."
  - They can say where the player arrived on the new map and where they left from on the old one.
  - You choose how often others hear about your travels in `Options` -> `Gameplay` -> **Announce my map change once in (map changes)** (40 by default, 20 at least, so the chat doesn't get flooded).
- **Never miss a message**
  - Messages sent while you were AFK, loading a save or changing maps pop up in game when you're back, with the time they were sent.
  - Up to 15 of the newest ones pop up; if you missed more, one message tells you how many more are waiting in the chat history.
- **Chat history**
  - PySAIC remembers your chat. When you start the app, your channel's last messages are already there, and opening a private chat shows your earlier conversation with that player.
  - A date line shows where a new day starts, and switching channels shows that channel's earlier messages.
  - Scroll to the top of the chat to keep reading older messages. While you read, the chat stays where you are; a **Jump to Present** button takes you back to the newest ones and shows how many new ones came in.
  - Press `Ctrl+F` to find words in the open chat (`Enter` previous match, `Shift+Enter` next, `Esc` closes).
  - Press `Ctrl+Shift+F` to search your whole history by words, player (names are suggested as you type), faction or dates, optionally including other channels, deaths, travels, notices and blocked players or words. Click a result to see it in the chat with the messages around it.
  - Right-click a message to copy it with its date and time, copy the player's IRC address, or search everything that player wrote.
  - Hover over a player's name to see their IRC address and how often PySAIC has seen it. If they hardly ever use that address, the tooltip warns you, since it may be someone else using their name.
  - Save your chat as a text or Markdown file: right-click the chat and pick **Export chat…**, use the **Export…** button in the history search, or type `/export`. Save the chat you have open, your search results, or messages picked by date, player and faction, optionally with each player's IRC address for reports.
  - In `Options` -> `Chat history` choose how long messages are kept (forever by default, or 30, 90 or 180 days), how many show when the app starts (100 by default), see how much disk space they take, or clear everything. Messages are saved only on your own computer.
- **See other players in-game**
  - Online status, avatar and faction (works with [CRCR / Chernobyl Relay Chat Rebirth](https://github.com/8r2y5/Chernobyl-Relay-Chat-Rebirth) players too).
  - For **PySAIC** players also: map, rank, reputation, AFK status and whether they are underground or in an emission.
  - Pick how players look in the in-game list in `Options` -> `Appearance` -> **Display type**, and how players are sorted, in the app and in game, in **Sort order**. With the **PySAIC Card** style, each player shows their nick, the map and, on a third line, where on the map they are, e.g. "Rookie Village".
  - Right-click a player in the in-game chat window to send them a private message or start a trade.
  - Faction colored nicknames in the user list (can be turned off in `Options` -> `Appearance` -> **Faction colored nicks**).
  - Hover over a player in the app's user list to see their reputation, map and region.
- **Synced Emissions**
  - Optional, turn it on in `Options` -> `Gameplay` -> **Sync emissions and psy-storms from other players**.
  - When another player gets an emission or psy storm, it can come to your game too. It hits at a slightly random time, and only after the waiting time has passed since the last one (45 minutes by default, change it in **Cooldown between synced hazards (minutes)**), so your game doesn't get spammed with emissions. It also works when the other player loses connection because of the emission or psy storm.
- **Signal loss during emissions and underground**
  - Like a real radio, your chat can lose signal when you are in an emission or underground. You can set this separately for emissions and for underground in `Options` -> `Gameplay`:
    - **Random**
      - each time PySAIC picks what happens: disconnect, garbled messages or nothing.
    - **Weights** (***default***)
      - like Random, but disconnecting or garbling is much more likely:
        - $10$ out of $15$ times PySAIC will disconnect (Common - 71.40%)
        - $4$ out of $15$ times PySAIC will garble text (Uncommon - 21.40%)
        - $1$ out of $15$ times PySAIC will stay connected (Rare - 7.10%)
    - **Never**
      - PySAIC always stays connected, no matter what.
    - **Malform Signal Only**
      - PySAIC garbles messages coming in and out, example:
        - `forgot i haven't done scorcher in this run and got a guide to jupiter lmao`
        - `fORgOt i haven't done scIrche' in.th*s rhn]4nD g8t - gqid/ to juPite! lmAo`
    - **Always**
      - PySAIC garbles messages coming in and out for 10 seconds, then disconnects, and connects again when the signal is back.
- **Customizable**
  - Change your nickname, avatar, color theme, font and much more in the options window, which has six pages: `Profile`, `Gameplay`, `Players`, `Chat history`, `Notifications` and `Appearance`. Use the **Search** box at the top to find a setting on any page.
  - Create, pick and delete color themes, including faction colors and the chat history search colors.
- **Custom Avatars / Profile Picture**
  - Create your own avatar with the avatar creator in `Options` -> `Profile`. Please note only you can see it.
- **Block Users and Words**
  - Block users from sending you messages or interacting with you in-game.
  - Hide messages that contain specific words or phrases.
- **Popup notifications** for new messages.
- **Handy chat**
  - Nickname completion (press it again to cycle through matches), clickable links (single click), `Ctrl+Backspace` to delete a whole word, and `Ctrl+F` to find words in the chat.
- **Command Support**
  - Supports various commands for managing your chat experience, see [Commands](#commands).
- **Your settings stay saved**
  - Your settings, themes, chat history and logs are kept in `%appdata%\PySAIC`, so updating PySAIC doesn't reset them.
- **Ability to connect to different IRC servers**
  - Want to use your own server, channel or a different network for your community? Just edit the `server.yml` file, see [Connecting to different IRC servers](#connecting-to-different-irc-servers).
  - Password-protected channels are supported.
  - Twitch chat is supported too, so you can chat with your viewers while streaming Stalker Anomaly. Check the [Twitch Connection Guide](#twitch-connection-guide).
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
| `/block`     | Blocks interactions/messages with provided user | See `/block` command section     |                                                                                                                                  |
| `/blockword` | Blocks messages that contain specified word     | See `/blockword` command section |                                                                                                                                  |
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
| `/bounty`    | Sends a bounty squad after a user               | `/bounty [nick]`                 | Both need to be in-game. Opens the Place Bounty window in game. The other player must allow bounties in `Options`.               |


# /block command usage
Your blocked users are saved in your settings, so they stay blocked after a restart.

| Command       | Description         | Usage                |
|---------------|---------------------|----------------------|
| `/block list` | Lists blocked users | `/block list`        |
| `/block add`  | Blocks user         | `/block add [nick]`  |
| `/block del`  | Removes user        | `/block del [nick]`  |

# /blockword command usage
Your blocked words are saved in your settings, so they stay blocked after a restart.

| Command           | Description                   | Usage                   |
|-------------------|-------------------------------|-------------------------|
| `/blockword list` | Lists blocked words           | `/blockword list`       |
| `/blockword add`  | Blocks messages with word     | `/blockword add [word]` |
| `/blockword del`  | Removes word from block list  | `/blockword del [word]` |

# Discord Server
<div>
    <p>
        <a href="https://discord.gg/9ef8NKjEjg">
            <img src="https://img.shields.io/discord/1254093654172110898?color=5865F2&label=Discord%20Server&logo=discord&logoColor=5865F2&style=for-the-badge" alt="Discord Server">
        </a>
    </p>
</div>

# Installation
## Mod Organizer 2 (recommended)
Install the downloaded zip like any other mod in Mod Organizer 2. The installer walks you through the options, e.g. full PDA chat or chatbox only, and patches for other mods.

## By hand
If you don't use a mod manager, here is how to install it directly into Anomaly:
1. Extract the contents of the zip wherever you like, preferably inside Anomaly's game directory.
2. Copy the folders inside `00_Core` (`bin`, `gamedata`, `res`, `pysaic`) to your Anomaly directory.
    - `bin` -> `Anomaly\bin`
    - `gamedata` -> `Anomaly\gamedata`
    - `res` -> `Anomaly\res`
    - `pysaic` -> `Anomaly\pysaic`

# Usage
Run `pysaic.exe`; the application must be running for in-game chat to work. You can start it before or after Anomaly.
After connecting, click the Options button to change your name and other settings.
Once playing, press Enter (by default) to bring up the chat, Enter again to send your message, or Escape to close without sending.
You can use text commands in the game or in the app by starting with a `/`. Use `/commands` to see all available commands.

# Naming places yourself
Some places, mostly from map mods, have no name in PySAIC, so death reports can only say which map you died on.
You can give them names yourself in `%appdata%\PySAIC\res\death_regions_custom.xml`. The file explains how inside, and updating PySAIC never overwrites it.
If you name places, please share them on our Discord so everyone can have them.

# Connecting to different IRC servers
You can connect to any IRC server, not only the one Chernobyl Relay Chat uses. The server, port and channels are set in a file called `server.yml`.

**Where the file is:** PySAIC creates `server.yml` in `%appdata%\PySAIC` the first time it starts. If you put a `server.yml` next to `pysaic.exe`, PySAIC uses that one instead, which is handy when you want to hand a ready file to your friends.

**Before you edit it:**
- Close PySAIC first. PySAIC saves this file again when you switch channels or save the Options, so changes made while it is running get lost, and so do any comments (lines starting with `#`).
- Keep a copy of your edited file. If PySAIC can't read it (for example a missing space or quote breaks the layout), it replaces it with the default one.

This is what the file looks like. The text after `#` explains each line and is not needed in your file:
```yaml
host: irc.slashnet.org            # server address
port: 6697                        # server port
ssl: true                         # encrypted (SSL/TLS) connection, false for a plain port, usually 6667
password: ''                      # server password, leave empty unless the server needs one
channels:                         # channels you can pick from in the app
- name: '#crcr_english'           # channel name, must start with #
  description: English Moderated  # how the channel is shown in the app, each one must be different
- name: '#my_community'
  description: My Community
  password: 'secret'              # only for channels that need a password
previous_channel: '#crcr_english' # channel joined on start, must be one of the names above
commands:                         # see "Custom IRC commands on connect" below
- MODE {nick} +x
```

Good to know:
- `host`, `port`, `channels` and `previous_channel` must all be there, otherwise PySAIC won't start.
- To use an encrypted (SSL/TLS) connection, set `ssl: true` and the server's SSL port, usually `6697`. The normal port, usually `6667`, needs `ssl: false`. The two must match: plain on an SSL port (or SSL on a plain port) gets you disconnected right after connecting. New installs use the encrypted port `6697` with `ssl: true`. A file from an older PySAIC keeps its plain connection: PySAIC adds `ssl: false` to it, so switch it to `true` (and the port to `6697`) yourself if you want encryption.
- With SSL on, PySAIC checks the server's certificate, so `host` must be the server's real name (for example `irc.slashnet.org`, not an IP address).
- The `password` here is the server's password. Your own nick and its password are not in this file: set them in `Options` -> `Profile` (see [Ability to identify with IRC server](#ability-to-identify-with-irc-server)).
- Your chat history is kept separately for each server.
- You can share this file with other players so they connect to the same server and channels.

## **Twitch Connection Guide**

⚠️ **Note:** Twitch chat is not fully supported, and some PySAIC features may not work as expected.

This guide will walk you through connecting PySAIC to Twitch chat.

### **Example Configuration**

First, here's a complete example of the `server.yml` file for a Twitch connection. Change `your_twitch_username` and the token to your own.

```yaml
host: 'irc.chat.twitch.tv'
port: 6667
password: 'oauth:your_oauth_token'
channels:
  - description: 'Your Channel'
    name: '#your_twitch_username'
previous_channel: '#your_twitch_username'
commands:
  - "CAP REQ :twitch.tv/membership twitch.tv/tags twitch.tv/commands"
```

-----

### **Steps to Connect**

1.  **Create a Twitch Account:** If you don't already have one, create a free Twitch account.
2.  **Generate an OAuth Token:** Go to [Twitch Token Generator](https://twitchtokengenerator.com/) to generate a password for your account. This is a special token that Twitch needs for chat connections.
3.  **Set your name:** Start PySAIC, open `Options` -> `Profile` and set your name to your **Twitch username** (all lowercase). Then close PySAIC.
4.  **Configure `server.yml`:** Open the `server.yml` file and update the following settings:
      * `host`: Set to `irc.chat.twitch.tv`
      * `port`: Set to `6667`
      * `password`: Set to the **OAuth token** you generated. Be sure to include the `oauth:` prefix.
      * `channels`: Set to the channels you want to join. A channel name must start with a `#`, for example, `#your_twitch_username`. Each channel also needs a `description`, which is how it is shown in the app.
      * `previous_channel`: Set to the channel you want to join when PySAIC starts. It must be one of your `channels`.
5.  **Request extra Twitch info:** To see things like user badges, add the following line to the `commands` section in your `server.yml` file.
    ```
    commands:
      - "CAP REQ :twitch.tv/membership twitch.tv/tags twitch.tv/commands"
    ```

      * `twitch.tv/membership`: Lets you see users joining and leaving.
      * `twitch.tv/tags`: Gives you extra info like user badges, color and display name.
      * `twitch.tv/commands`: Lets you see hosts, raids and similar events.
6.  **Start PySAIC:** Save the `server.yml` file and start PySAIC. You should now be connected to Twitch chat and ready to chat.

# Custom Avatar / Profile Picture
In `Options` -> `Profile` you can set your own avatar. Uploading or creating a new one requires restarting the game.
Custom avatars are shown only to you, other players will see the default avatar based on your nickname and current faction.

# Custom IRC commands on connect
You can add your own IRC commands that run when PySAIC connects to the server.
This can be useful for requesting extra features from the server or setting user modes.
To add them, close PySAIC, edit the `server.yml` file and add your commands under the `commands` section, one command per line, each starting with `- `.
`{nick}` is replaced with your current nick. Put a command in quotes if it contains a `:` or `#`.
By default, the following command is included (it hides your IP address on servers that support it):
```yaml
commands:
  - MODE {nick} +x
```

Example:
```yaml
commands:
  - "CAP REQ :twitch.tv/membership twitch.tv/tags twitch.tv/commands"
  - "MODE {nick} +B"
```

# Font
Thanks to [JetBrains](https://www.jetbrains.com/lp/mono) for the great font!

# What changed?
See [CHANGELOG.md](CHANGELOG.md) for details.

---

# For developers: building a release
*This part is only for people who build PySAIC from source. Players can skip it.*

`build.py` in the repo root builds a release of the mod: the `pysaic.exe` app, the game scripts and a FOMOD installer layout, packed into one `.7z` archive.

## Requirements
* Windows, Python 3.14+ and the project's virtual environment with the dev dependencies (`poetry install`). PyInstaller must also be installed in it.
* `upx` in the repo root (used by PyInstaller to compress the exe).
* `lupa` (a dev dependency) for the Lua syntax check. Without it the check is skipped with a warning.
* `signtool.exe` from the Windows SDK, only if you sign the exe (see below).
* run `pre-commit install --hook-type pre-commit --hook-type pre-push` once if you are interested in contributing, this way we will have the same standard for the files

## Running it
Run it from the repo root with the virtual environment active and `src` on the Python path:
```powershell
$env:PYTHONPATH = "src"
python build.py              # full build, signed, packed into a .7z
python build.py --no-sign    # full build without code signing
```

## What it does
1. Wipes `dist/` and checks that the app and the game script both use port 8008.
2. Checks the signing certificate (before the slow part, so a bad certificate fails early).
3. Builds `dist/pysaic/pysaic.exe` with PyInstaller, then signs it.
4. Copies `bin`, `gamedata`, `res`, `LICENSE`, `README.md` and `preview1.png` into `dist/` and generates the player avatar texture.
5. Removes `printf` debug lines from the copied `.script` files and checks that each cleaned script still compiles.
6. Lays out the FOMOD installer (everything goes into `00_Core`, the version is written into `fomod/info.xml`).
7. Packs `dist/` into `dist/pysaic-<version> <date time>.7z`.

## Arguments
| Argument | What it does |
|---|---|
| `--skip-build` | Reuses the `pysaic.exe` already in `dist/` instead of running PyInstaller. Handy when you only changed scripts or assets. Also skips signing. |
| `--no-sign` | Doesn't code sign `pysaic.exe`. |
| `--no-script-cleaning` | Leaves `printf` lines in the release scripts. |
| `--no-script-validation` | Skips the Lua syntax check of the cleaned scripts. |
| `--no-archive` | Stops before packing, leaving the result unpacked in `dist/`. |
| `--compression-level 0-9` | 7-Zip compression level, default 9 (highest). |

## Code signing (optional)
By default the exe is signed with a `.pfx` certificate file and a DigiCert timestamp. If you don't have a certificate, build with `--no-sign`. These environment variables are all optional:

| Variable | Meaning |
|---|---|
| `PYSAIC_PFX` | Path to the `.pfx` file. Default: `pysaic.pfx` in the repo root (it's in `.gitignore`, never commit it). |
| `PYSAIC_PFX_PASS` | The `.pfx` password. If it's not set, the build asks for it. |
| `PYSAIC_SIGNTOOL` | Full path to `signtool.exe`. Default: found on `PATH`, else the newest Windows 10 SDK. |

The build warns when the certificate has less than 60 days left and stops if it has expired. In both cases it prints the PowerShell commands to make a new self-signed certificate.

## Debug printf in Lua scripts
The release build removes every line that **starts** with `printf` (after indentation) from the scripts in `dist/`, so debug `printf` calls can stay in the source. Keep each `printf` as its own statement on its own line. A `printf` after other code on the same line (for example `if x then printf(...) end`) is not removed. A `printf` call that continues over several lines is removed whole, and the syntax check fails the build if cleaning ever breaks a script.
