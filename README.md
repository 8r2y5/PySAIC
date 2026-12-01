# Python Stalker Anomaly IRC Client (PySAIC)

**PySAIC** is a standalone, feature-rich in-game IRC chat and multiplayer interaction client for *S.T.A.L.K.E.R.: Anomaly*, built from scratch in Python. While it is a separate project and **not** a fork or continuation of [CRCR / Chernobyl Relay Chat Rebirth](https://github.com/8r2y5/Chernobyl-Relay-Chat-Rebirth), it is protocol-compatible with CRCR so players using either client can see and chat with each other seamlessly.

Beyond basic chat, PySAIC adds deep gameplay integration—including **cross-modpack item trading**, **money transfers**, **synced emissions**, **dynamic radio signal loss**, and **travel/death reports**. Compatible with any *S.T.A.L.K.E.R.: Anomaly* version and modpacks.

![preview](preview1.png)

## Stable
<a href="https://github.com/8r2y5/PySAIC/releases/latest"><img src="https://img.shields.io/badge/Download-something?style=for-the-badge&link=https://github.com/8r2y5/PySAIC/releases/latest" alt="Download Stable"></a>

![Version](https://img.shields.io/github/v/release/8r2y5/PySAIC?style=flat-square) ![License](https://img.shields.io/github/license/8r2y5/PySAIC?style=flat-square) ![Downloads](https://img.shields.io/github/downloads/8r2y5/PySAIC/total?style=flat-square)
## Beta
<a href="https://github.com/8r2y5/PySAIC/releases/0.3.0b17"><img src="https://img.shields.io/badge/Download-Beta?style=for-the-badge&link=https://github.com/8r2y5/PySAIC/releases/0.3.0b17" alt="Download Beta"></a>

![GitHub Downloads (specific asset, specific tag)](https://img.shields.io/github/downloads/8r2y5/PySAIC/0.3.0b17/total?style=flat-square)

# Features
- **Chat in your PDA or in a small chatbox**
  - During installation you choose: full PDA chat (with unread message markers and message times) or only the chatbox, without any changes to your PDA.
- **Works with any version of Stalker Anomaly and modpack that uses it**
- **Patches for:**
  - [Fatal Error](https://www.moddb.com/addons/fatal-error-by-ncenka)
  - [iTheon-PDA-Taskboard](https://github.com/lTheon/iTheon-PDA-Taskboard)
  - [Mod App Creator](https://github.com/Ncenka/Mod-App-Creator)
  - [MAGS Redux](https://github.com/RAX-Anomaly/MagsRedux)
- **Trade with other players**
  - Trade ANY item with ANY other player who uses PySAIC. It does not matter which modpack or mod versions you use: if the game knows the item, you can trade it.
  - Drag-and-drop trade window that looks like your inventory: just drag items from your backpack into your offer.
  - Each offered item changes color: orange while it is being checked with the other player, green when it is ready. A line at the bottom tells you what the trade is waiting for.
  - Search box and sorting to quickly find items in your backpack. The item you clicked is highlighted in gold.
  - Weapons keep their upgrades and attachments. If the other player's game doesn't have an upgrade or attachment you offer (e.g. they use different mods), they get a message and only that item is taken out of the offer.
  - Both players agree on exactly the same offer before items change hands, so nobody can swap something at the last second.
  - The trade is canceled automatically when the other player leaves or stops responding.
  - Trade messages show only in the trade chat, so they don't fill up your main chat.
- **Money Transfer**
  - Send money to other players in-game with `/pay`.
- **Private Messaging**
  - Send private messages to other players in-game. New private messages also show up in your main chat, so you don't miss them.
- **Death reports**
  - When a player dies, chat tells everyone who or what killed them and where, e.g. "in Cordon near Rookie Village".
  - If a mutant or NPC hurt you in the last few seconds before you died (or the last minute if you bled out), they get the blame, not radiation or an anomaly.
  - Maps from map mods are called by their name. Places PySAIC doesn't have a name for can be named by you, see [Naming places yourself](#naming-places-yourself).
- **Travel messages**
  - Chat announces when players move to another map, in many different ways, e.g. "brzys left Rookie Village behind and just showed up in Garbage."
  - You choose how often others hear about your travels in `Options` -> `Gameplay` -> **Announce my map change once in (map changes)** (40 by default, 20 at least, so the chat doesn't get flooded).
- **Never miss a message**
  - Messages sent while you were AFK, loading a save or changing maps pop up in game when you're back, with the time they were sent.
  - Up to 15 of the newest ones pop up; if you missed more, one message tells you how many more are waiting in the chat history.
- **See other players in-game**
  - Online status, avatar and faction (works with [CRCR / Chernobyl Relay Chat Rebirth](https://github.com/8r2y5/Chernobyl-Relay-Chat-Rebirth) players too).
  - For **PySAIC** players also: map, rank, reputation, AFK status and whether they are underground or in an emission.
  - Optional: show where on the map players are, with a short map name in front, e.g. "(Co) Rookie Village" or "(AW) Freedom Base". Turn it on in `Options` -> `Appearance` -> **Show map region instead of map**.
  - Faction colored nicknames in the user list (can be turned off in options).
  - Hover over a player in the app's user list to see their reputation, map and region.
- **Synced Emissions**
  - Optional, turn it on in `Options` -> `Gameplay` -> **Sync Emissions**.
  - When another player gets an emission or psy storm, it can come to your game too. It hits at a slightly random time, and only after the waiting time has passed since the last one (45 minutes by default, you can change it in `Options`), so your game doesn't get spammed with emissions.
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
  - Change your nickname, avatar, color theme, font and much more in the options window, which has four tabs: `Profile`, `Gameplay`, `Notifications` and `Appearance`.
  - Create, pick and delete color themes, including faction colors.
- **Custom Avatars / Profile Picture**
  - Create your own avatar with the avatar creator in `Options` -> `Profile`. Please note only you can see it.
- **Block Users and Words**
  - Block users from sending you messages or interacting with you in-game.
  - Hide messages that contain specific words or phrases.
- **Popup notifications** for new messages.
- **Handy chat**
  - Nickname completion (press it again to cycle through matches), clickable links (single click), and `Ctrl+Backspace` to delete a whole word.
- **Command Support**
  - Supports various commands for managing your chat experience, see [Commands](#commands).
- **Your settings stay saved**
  - Your settings, themes and logs are kept in `%appdata%\PySAIC`, so updating PySAIC doesn't reset them.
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

Out in the Zone, you walk alone—**PySAIC** is not traditional co-op or server multiplayer, so you won't see other players physically walking around your world. Instead, it brings **asynchronous, *Dark Souls*-style multiplayer** to *S.T.A.L.K.E.R.: Anomaly* through your PDA or a minimal HUD chatbox:

* **Shared presence:** Hear about fellow stalkers' travels, firefights, and deaths across the Zone in real time without breaking single-player immersion.
* **Lightweight interaction:** Trade gear across modpacks, send rubles to someone in need, or weather the same emissions rolling through the Zone together.
* **Drop-in & compatible:** Runs over IRC alongside your existing save and modlist with no dedicated servers required—and won't interfere with co-op mods like **xrRazom**.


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
| `/afk`       | Sets you as AFK                                 | `/afk`                           | Shows your AFK status in chat, other players can see it.                                                                         |
| `/mode`      | Sends IRC MODE command                          | `/mode [mode]`                   | [See IRC MODE](https://matrix-org.github.io/matrix-appservice-irc/latest/irc_modes.html)                                         |
| `/who`       | Sends IRC WHO command                           | `/who [nick/channel]`            |                                                                                                                                  |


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
You can connect to any IRC server, not only the one Chernobyl Relay Chat uses.
When PySAIC starts, it creates a `server.yml` file in `%appdata%\PySAIC` (if a `server.yml` is next to `pysaic.exe`, that one is used instead).
You can edit this file to change the server, port and other connection settings. You can also add, remove or change channels.
You can share this file with other players to connect to the same server and channels.

## **Twitch Connection Guide**

⚠️ **Note:** Twitch chat is not fully supported, and some PySAIC features may not work as expected.

This guide will walk you through connecting PySAIC to Twitch chat.

### **Example Configuration**

First, here's a complete example of the `server.yml` file for a Twitch connection. You will change it to your own account details.

```yaml
server: 'irc.chat.twitch.tv'
port: 6667
nick: 'your_twitch_username'
password: 'oauth:your_oauth_token'
channels:
  - description: 'Your Channel'
    name: '#your_twitch_username'
commands:
  - "CAP REQ :twitch.tv/membership twitch.tv/tags twitch.tv/commands"
```

-----

### **Steps to Connect**

1.  **Create a Twitch Account:** If you don't already have one, create a free Twitch account.
2.  **Generate an OAuth Token:** Go to [Twitch Token Generator](https://twitchtokengenerator.com/) to generate a password for your account. This is a special token that Twitch needs for chat connections.
3.  **Configure `server.yml`:** Open the `server.yml` file and update the following settings:
      * `server`: Set to `irc.chat.twitch.tv`
      * `port`: Set to `6667`
      * `nick`: Set to your **Twitch username** (all lowercase)
      * `password`: Set to the **OAuth token** you generated. Be sure to include the `oauth:` prefix.
      * `channels`: Set to the channels you want to join. A channel name must start with a `#`, for example, `#your_twitch_username`.
4.  **Request extra Twitch info:** To see things like user badges, add the following line to the `commands` section in your `server.yml` file.
    ```
    commands:
      - "CAP REQ :twitch.tv/membership twitch.tv/tags twitch.tv/commands"
    ```

      * `twitch.tv/membership`: Lets you see users joining and leaving.
      * `twitch.tv/tags`: Gives you extra info like user badges, color and display name.
      * `twitch.tv/commands`: Lets you see hosts, raids and similar events.
5.  **Restart PySAIC:** Save the `server.yml` file and restart PySAIC. You should now be connected to Twitch chat and ready to chat.

# Custom Avatar / Profile Picture
In `Options` -> `Profile` you can set your own avatar. Uploading or creating a new one requires restarting the game.
Custom avatars are shown only to you, other players will see the default avatar based on your nickname and current faction.

# Custom IRC commands on connect
You can add your own IRC commands that run when PySAIC connects to the server.
This can be useful for requesting extra features from the server or setting user modes.
To add them, edit the `server.yml` file and add your commands under the `commands` section, one command per line.
By default, the following commands are included:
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
