# Changelog

## `1.0.0`
### What's new:
 - **Chat history:**
   - PySAIC now remembers your chat. When you start the app, the last messages from your channel are already there, and opening a private chat shows your earlier conversation with that player.
   - A date line shows where a new day starts in the chat.
   - Scroll to the top of the chat to keep reading older messages, as far back as your history goes.
   - When you switch to another channel, the chat now shows that channel's earlier messages instead of the old channel's.
   - While you read older messages the chat stays where you are. A **Jump to Present** button in the corner takes you back to the newest messages and shows how many new ones came in meanwhile.
   - Press `Ctrl+F` to find words in the chat: all matches are marked, `Enter` goes to the previous match, `Shift+Enter` to the next, `Esc` closes the search.
   - Press `Ctrl+Shift+F` to search your whole chat history. The search takes the place of the player list: look for words, a player (names are suggested as you type), a faction or dates, and choose whether to include other channels, deaths, travels and notices, and messages from blocked players or words. Click a result to see it in the chat with the messages around it; **Jump to Present** takes you back. `Esc` or the close button brings the player list back.
   - Right-click a message to copy it with its date and time, copy the player's IRC address, or search everything that player wrote.
   - Hover over a player's name to see their IRC address and how often PySAIC has seen it. If the message came from an address that player hardly ever uses, the tooltip warns you, since it may be someone else using their name.
   - New options in `Options` -> `Chat history`: how long to keep messages (forever by default, or 30, 90 or 180 days), how many messages to show when the app starts (100 by default), and a **Clear History** button that deletes everything saved.
   - The **Keep chat history** option shows how much space your saved chat takes on disk.
   - Save your chat as a text or Markdown file: right-click the chat and pick **Export chat…**, use the **Export…** button in the history search, or type `/export`. You can save the chat you have open, all results of your history search, or messages picked by date, player and faction, optionally with each player's IRC address for reports.
   - The new colors (find matches and the picked search result) are part of your theme, so you can change them like any other color.
   - Messages are saved only on your own computer.
 - **Trading:**
   - When another player sends you a trade request, you now get a message saying who it is and how to accept: type `/trade <their nick>` within 30 seconds. It shows once per request, so nobody can flood you with them.
   - Offering stacks is much faster. Identical items (ammo of one type, bandages, unopened multi-use items like cigarettes) now go into your offer as one item with the total count, like "x105" for seven boxes of 15 rounds, instead of one cell each, and the other player sees the same count. Hold `Ctrl` while you double-click or drag to move a whole stack at once, the same as in your inventory. Without `Ctrl`, each click adds one more. Taking items out works the same way.
   - Once an item has been checked with the other player, more of the same item is added right away without checking it again.
   - New **Block trades** option in `Options` -> `Players`, next to **Block money transfers**. Like money transfers, trades are blocked until you untick it: while it's on, trade requests from other players are ignored and you can't start a trade yourself.
   - Trading only works between players on this version. If the other player still uses a beta version, the trade won't start and you get a message telling you why. They need to update first.
 - **Bounty squads:** pay rubles to send a hostile squad after another player.
   - Type `/bounty <nick>`, or right-click a player in the in-game chat window and pick **Place bounty**. A window opens in game where you choose where the squad waits (the map the player is on when the squad comes, the next map they go to, or a map you pick), whether it follows them to other maps until it is wiped out, the faction, how good the squad is and how many men (1 to 20).
   - The price always comes from the other player's game: it depends on their rank and reputation, the faction you hire and how it feels about them, the squad, the map and the size. A squad far tougher than the player's rank costs extra (up to double for Alpha on a Novice). The base price is 30,000 RU, but each player can set their own in their bounty rules. The window shows how the price was worked out and your balance, and asks again for a new price every time you change something. Prices are good for one minute.
   - You only pay when the other player's game accepts the contract. If the squad can't come (the player went somewhere squads can't reach, or it never found them in time), you get your money back.
   - The hunted player who wipes out the whole squad gets the bounty you paid.
   - Each faction gets a short line about the contract, for you when it's accepted and for the hunted player when the squad arrives.
   - Bounties on you are **off** until you tick **Let other players send bounty squads after me** in `Options` -> `Players` -> **Bounty squads**. Squads never come during an emission or psy storm.
   - **Bounty rules:** the **Bounty rules** button in the same place opens a window with your bounty profiles. The built-in **Default** profile can't be changed: no squads in Rostok, and every other squad accepted with 3 squads at once, all at once, a 60 minute pause after a squad is gone and a refund after 60 minutes. Press **New** to make your own copy, then rename it, change it or delete it whenever you like, and switch profiles at any time. A profile is a list of rules, each one **Refuse when** or **Accept when** followed by lines you pick from drop-downs, for example "Map is Jupiter, Pripyat" and "Squad is not Alpha", joined by **and** or **or** ("and" is read first). Rules are read from the top and the first one that is true decides. If none is, the last box, **Everything else**, decides. Every **Accept** comes with its own settings: how many squads may hunt you at once, whether they come all at once or one after another (with a pause in seconds before the next one, 0 for none), the pause after a squad is gone, the refund time, how many members come in each wave (3 to 20) and the base price (30,000 RU unless you change it). So you can, say, let Alpha squads come only one at a time while the rest come together. Remove the Rostok rule in your own profile if you want fights in the Bar too. **Everything else** also holds your **Blocked players**: their squads are always refused. Pick them from your chat history as you type, and their nick, user and IP are all blocked, so a new nick doesn't help. A pattern like Wolf* works too. Next to it, **Who can attack** lets you name the only players who may send squads after you (empty means anyone); a nick there is tied to the user and IP your chat history knows for it, so nobody else can borrow it. Both lists only affect bounties, not chat. The player who asked only hears that nobody took the contract, with no hint about your rules. Squads already on their way are never changed by your rules or by switching profiles.
 - **In-game player list:** right-click a player in the in-game chat window or in the PDA chat tab to send them a direct message, start a trade or place a bounty. From the PDA, trading and placing a bounty put the PDA away first, so their window opens on the screen.
 - **Whisper mode in game:** the chat line in the PDA and in the chat window now shows who you are talking to. It starts with **[Say]** for the channel. Type `/w <nick>` and press Enter to switch to whispering that player: the line shows **[nick]** in purple and everything you type goes to them as a direct message, until you type `/s` to go back to **[Say]**. `/msg`, `/m`, `/dm`, `/priv` and `/whisper` work the same as `/w`, and `/r` (or `/reply`) switches to the player you last had a private message with. It switches as soon as you press space after the nick (or after `/s`), so you can keep typing. You can also send a message along, like `/w Bob hi` or `/s hello all`. Other commands like `/trade` still work while whispering. Picking **Send direct message** in the player list right-click menu switches to whisper mode for that player too.
 - **Whisper mode in the app:** the app's message line works the same way. It starts with **[Say]** on the main tab and **[nick]** in your theme's direct message color on a private chat tab. `/w <nick>` and space opens (or goes to) the private chat with that player, `/s` and space goes back to the main tab, `/r` and space goes to the player you last had a private message with, and all of them can carry a message, like `/w Bob hi`.
 - **Mute chat pop-ups in game:** set a key in the mod's settings (MCM, under **PySAIC**, **Mute chat pop-ups**, optionally with Shift, Ctrl or Alt) to turn chat pop-ups off and on, with a short message each time. While they are off, channel messages still go to the chat in the PDA and the chat window, they just don't pop up or play a sound. Direct messages, trades and other notices still pop up. PySAIC counts the messages you didn't see, and each time you load a save it tells you how many are waiting. Opening the chat resets the count. The setting is remembered when you restart the game.
 - **Block list:** type `/block` or `/blockword` on its own, or click **Block list** in `Options` -> `Players` -> **Blocking**, to open a window that lists the players and words you blocked. Both can now be simple patterns: `*` for any text, `?` for any one character, `[abc]` for one of these characters and `[!abc]` for any other character. `/block add Wolf*` blocks Wolf, Wolf_ and Wolf2 but not BigWolf, and `/blockword add free*money` blocks "free easy money". Add a pattern with the **Block** button next to its box, or remove the selected one with **Remove**. Before you add one you can try it out: for players, names from your chat history are suggested as you type, and it lists everyone from your history the pattern would block, with their IRC address (leave it empty to see who is blocked now, including players blocked because they use a blocked player's address); for words, the parts of a sample message it catches are marked (leave it empty to test the message against all your blocked words). Player and word blocks now ignore upper and lower case, you can't add a player pattern that would block yourself, and blocks never stop what you write yourself in game.
 - **Encrypted connections:** PySAIC can now connect to IRC servers over SSL/TLS. Set `ssl: true` in `server.yml` and use the server's SSL port (usually `6697`). New installs connect encrypted by default (port `6697`). Your existing `server.yml` keeps working as before: it gets `ssl: false` added, so set it to `true` and the port to `6697` if you want encryption.
### What changed:
 - **Warnings:** messages about things that aren't really errors now show as warnings, with their own icon and an amber color in game and a **Warning** color in the app (part of your theme, so you can change it). This covers emission and psy storm notices, losing the connection during an emission, the app retrying the server, the "[SIGNAL LOST]" pop-up, the mod order warning and typos in commands like `/pay`, `/r` or `/w`. Info and error messages in game have new icons too.
 - **Custom avatar:** avatars made in the Avatar Creator now look exactly like PySAIC's own hand-made avatars (same frame, effects and colors), and are a bit sharper in game.
 - **Trading:** the old list-style trade window is gone. Trades always open in the drag-and-drop window.
 - **In-game user list:** with the **PySAIC card** style, each player now shows their nick, the full map name and, on a third line, where on the map they are (e.g. "Rookie Village"). The compact style shows the nick and the map. The short map names like "(AW)" and the **Show map region instead of map** option are gone.
 - **PDA message log:** PySAIC's chat messages still pop up on screen, but they no longer fill up the game's own message log in the PDA. You can still read them in the PySAIC chat.
 - **PDA mods:** PySAIC works with the new Fatal Error version. With Fatal Error or Mod App Creator, it no longer matters whether PySAIC sits above or below them in your mod list, and the installer no longer asks you to move it. Only Taskboard still needs PySAIC below it.
 - **User list:** when grouping by faction, players without a faction are always listed last, in the app and in game.
 - **User list sort order:** one **Sort order** option (`Options` -> `Appearance` -> **User list**) now sorts both the app's player list and the in-game one. The app's separate **Display mode** option is gone. Each order now does what its name says:
   - **Nick:** everyone by name, no faction groups.
   - **Faction:** grouped by faction, biggest faction on top, whether its players are in game or not.
   - **Faction Counter:** grouped by faction with the number of players, the faction with the most players in game on top. If two have the same number in game, the bigger one goes first.
   - **Online Status:** players in game first, then everyone else, each by name, no faction groups.
 - **Updates:** death and travel messages, place names and other built-in texts now get the new version's fixes when you update. Texts you changed yourself are kept, and so are your own place names. The first time you start this version, built-in texts you edited before are replaced once.
### What fixed:
 - **Money transfers:** money sent or received in the in-game chat now shows its time.
 - **Keyboard layout for the in-game chat:** the options to pick your keyboard layout (and Cyrillic layout) for typing in the PDA chat never showed up in the mod's settings. If you installed the PDA version, they are now in MCM under **PySAIC**, as **Chat keyboard layout** and **Chat Cyrillic keyboard layout**. Picking **turkish_q**, **turkmen** or **vietnamese** now gives you that layout instead of a different one.
 - **Fatal Error patch:** player roles in the chat (Operator, Half OP, Voiced) showed as raw text instead of their names.
 - **User list:** the player tooltip now shows only when you hover over a player, not over the empty space below the list.
 - **Chat history in game:** a damaged chat history line from the app no longer causes a script error in game; it is skipped with a notice instead.
 - **User list:** players caught in a psy storm now show the same lightning icon as players caught in an emission, and the icons use the **Emission / Psy storm** and **Underground** colors from your theme.
 - **Commands:** `/blockword del <word>` removes the word again (before, nothing happened), and `/help blockword` and `/help whowas` show the right description.
 - **Private chats:** in your earlier private messages, the player you wrote to now shows with their real spelling (not all lowercase) and their faction color, and your own nick is colored when you are the one receiving the message.
 - **Private chats:** earlier private messages now color both players by the faction they had back then, not the faction they have now.
 - **Death reports:** a player's nick at the start of a death report keeps its exact spelling ("brzys died..." no longer becomes "Brzys died...").
 - **Death reports:** place names keep their capital letters, like "Camp near Destroyed House" instead of "Camp near destroyed house".
 - **Nick changes:** when a player changes their nick, the old nick no longer sometimes stays in the player list next to the new one, the player keeps their away status and IRC role (Operator, Voiced), and `/r` replies to their new nick. When you change your own nick in `Options`, you are no longer briefly listed twice. After a reconnect PySAIC could come back under your old nick while other players' apps and games still got your new one, so they saw a different nick than the one in the chat. It now reconnects with your current nick and asks the server for it back if needed.
 - **Nick completion:** pressing the completion key on a nick with characters like `-` or `[ ]` in it (e.g. "AnatoliY-[DEADCITYSNIPERFORCE]") no longer gets stuck on that nick: it moves on to the next player again, in the app and in game. In the PDA, completion now also works without `@` and goes through the players one by one like in the chat window.
 - **Connecting:** new installs no longer get a "No such nick/channel" error right after connecting. Your existing `server.yml` keeps the old line: change `MODE +x {nick}` to `MODE {nick} +x` under `commands` (or remove it) to get rid of the error.

## `0.3.0b17` - 2026-12-01
### What's new:
 - **Drag-and-drop trade window:**
   - New trade window that looks like your inventory: just drag items from your backpack into your offer.
   - Each item you offer changes color: orange while it is being checked with the other player, green when it is ready to trade.
   - A line at the bottom tells you what the trade is waiting for.
 - **Trade window:**
   - Search box to quickly find items in your backpack.
   - You can now sort your items.
   - The item you clicked is now highlighted in gold, so you always know what you selected.
 - **Death reports:**
   - Death reports now say where on the map you died, e.g. "in Cordon near Rookie Village", not just the map.
   - Maps from map mods are now called by their name instead of "somewhere in the Zone".
   - Places PySAIC doesn't know a name for (e.g. from map mods) can be named by you, and your names are kept when you update PySAIC.
 - **Travel messages:**
   - Messages about players moving to another map now come in many more varieties, e.g. "brzys left Rookie Village behind and just showed up in Garbage."
   - They can now say where the player arrived on the new map and where they left from on the old one.
   - New option `Options` -> `Gameplay` -> **Announce my map change once in (map changes)**: how often other players hear about your travels. It can't be set lower than 20 so the chat doesn't get flooded when many players are online. 40 by default.
 - **Missed messages:**
   - Messages sent while you were AFK, loading a save or changing maps now pop up in game like normal new messages when you're back, with the time they were sent. Before, you could only find them in the chat history.
   - Up to 15 of the newest ones pop up; if you missed more, one message tells you how many more are waiting in the chat history.
 - **User list:**
   - New option `Options` -> `Appearance` -> **Show map region instead of map**: the in-game user list shows where on the map other players are with a short map name in front, e.g. "(Co) Rookie Village" or "(AW) Freedom Base", instead of just the map. Off by default.
   - Hovering over a player in the app's user list shows their map and region.
### What changed:
 - **Options window:**
   - Settings are now split into six easier to find pages, listed on the left: `Profile`, `Gameplay`, `Players`, `Chat history`, `Notifications` and `Appearance`. Long pages scroll, so the window fits on smaller screens.
     - New **Search** box at the top (`Ctrl+F`): type a word or two and only the matching settings stay, from all pages, ready to change.
     - Emission, Underground and **Sync Emissions** settings, which used to be in `Client`, are now in `Gameplay`.
     - `Avatar Creator` is now on the `Profile` page.
     - All your settings stay as they were, you don't need to set anything again.
   - The **Sync Emissions** waiting time can't be changed while **Sync Emissions** is turned off, so it's clear it has no effect.
 - **Chat:**
   - Much less stutter when you come back from AFK, load a save or change maps while chat is busy.
 - **Trade:**
   - Trade messages now show only in the trade chat, so they no longer fill up your main chat.
   - Safer trading with weapon upgrades and attachments.
     - If the other player's game doesn't have an upgrade or attachment you offer (e.g. they use different mods), they get a message and that item is taken out of the offer, the rest of the trade still works.
   - Both players now agree on exactly the same offer before items change hands, so nobody can swap something at the last second.
   - The trade is canceled automatically when the other player leaves or stops responding.
### What fixed:
 - Fix death reports blaming radiation or an anomaly when a mutant or NPC killed you.
   - If a mutant or NPC hurt you in the last few seconds before you died (or the last minute if you bled out), they get the blame.
 - Fix deaths from some modded mutants not being reported at all.
 - Fix travel messages with broken wording, like "just rolled into in Cordon".
 - Fix incorrect icon avatar in some cases.
 - Fix order of your items in backpack during trade.
   - Now it is alphabetical.
 - Fix trade window jumping back to the top all the time, it now stays where you scrolled.
 - Fix missing message during Psy Storm when losing connection.
 - Fix bug that prevented **Sync Emissions** from happening
   - It now also works when another player loses connection because of an emission or psy storm.
 - Fix spelling mistakes in the Options window.
---

## `0.3.0b16` - 2026-11-27
### What's new:
 -
### What changed:
- **Synced Emissions:**
  - Reduced default time from $60$ to $45$ minutes.
    - This affects only new installation and won't change existing configuration.
      - If you already used `0.3.0b15` then you would need to change in manually in `PySAIC` -> `Options` -> `Client`.
  - Added randomness to time when it actually hits between $6$ - $14$.
- **Renamed setting for Weighted disconnects:**
  - Previously name was `Realistic`, now it called `Weights` which represents how it works.
- **Links:**
  - Changed from double mouse click to single click.
### What fixed:
- **Synced Emissions:**
  - Improved logic to reduce false signals about emissions from other players and making it more smooth experience.
- **Trade:**
  - Ammo trade works now correctly.
    - Previously it was counting stacks of ammo boxes, trading $10$ x 5.45x39 previously created $300$ ammo, now it will trade exactly that number.
  - Multiple use items trade e.g. cigarettes also will be exchanged correctly.
  - Removed double text layer over your items in backpack.

---

## `0.3.0b15` - 2026-11-11
### What's New:
- **User tooltips**:
  - You will be able to hover over user and see information, their reputation and in-game location name.
- **Adjusted UI in PySAIC**:
  - Now padding will be the same for the elements, making UI look more consistent.
- **New option *default* for Emission and Underground disconnection**:
  - Each time you go under emission or underground PySAIC will choose what do, but more often PySAIC will disconnect or malform messages
    - $10$ out of $15$ times PySAIC will disconnect (Common - 71.40%)
    - $4$ out of $15$ times PySAIC will malform text (Uncommon - 21.40%)
    - $1$ out of $15$ times PySAIC will stay connected (Rare - 7.10%)
- **Improved AFK logic**:
  - Previously when you went AFK and came back after e.g. 15 minutes, PySAIC would send all messages after that time at once, causing a flood of messages. Now it won't happen anymore, you will see only recent ones.
  - Improves logic to player won't be mared as AFK during game loading.
- **Reduced CPU usage when calculating Avatars**:
  - Previously, calculating avatars would consume a significant amount of CPU resources. This has been optimized to reduce the load.
- **Trading System**:
  - Added new trading system that allows players to trade items with each other in-game. You can now trade ANY item with ANY other player in-game, it does not matter what modpack you are using or version of mods. If the game knows about an item, it is possible to trade it.
- **Synced Emissions**:
  - Optional feature you need to turn on in `Options` -> `Client`.
    - In short, it allows you to sync emission events with other players in the game but it also has cooldown (default $60$ minutes and it is configurable in `Options`), so it only will be triggered after cooldown time passes to avoid spaming events in your game.

### Bug fixes:
- **_Fixed issue with chat messages not displaying correctly_** in certain scenarios.
- **_Resolved problem with UI elements not aligning properly_** in the settings panel.
- **_Resolved problem with selected custom avatar_** which prevented game from showing custom avatars at all.

### Do I need to do anything?
- Please reinstall PySAIC using Mod Organizer 2 (MO2) to ensure all updates are applied correctly.

---

## `0.3.0b14` - 2026-06-01
### What's New:
- **New Integration patch for PDA**
  - [Mod App Creator](https://github.com/Ncenka/Mod-App-Creator)

### Do I need to do anything?
- Please reinstall PySAIC using Mod Organizer 2 (MO2) to ensure all updates are applied correctly.

---

## `0.3.0b13` - 2026-05-31
### What's New and Improved:
- **Your Settings Stay Saved**:
  - Your personal settings, themes, and activity logs will now automatically save and stay put in a special folder (`%appdata%/PySAIC`). You won't lose them when updating the app anymore!
- **Smoother Performance**:
  - App run more efficiently and use less of your computer's processing power by reducing unnecessary communication between PySAIC and the game.
- **Chatbox-Only Option**:
  - You can now install PySAIC to only show the chatbox, without making any changes to your PDA's UI.
    - There is also included the [Mags Redux Patch](https://www.moddb.com/mods/stalker-anomaly/addons/152-banjajis-patch-chernobyl-relay-chat-rebirth-and-mags-redux) as an easy installation option for your convenience.
- **Easier Private Messages**:
  - When you receive a new private message, it will also appear in your main chat window.
    - Previously, it would open in a new tab, which sometimes caused users to miss these messages.
- **Cleaner Map Changes**:
  - Fixed bug that caused a long list of login/logout messages to appear every time you switched maps.
    - Now, you'll only see new messages without that wall of text.

### Do I need to do anything?
- Please reinstall PySAIC using Mod Organizer 2 (MO2) to ensure all updates are applied correctly.

---

## `0.3.0b12` - 2026-05-17
### Short summary
- **Improved Chat Reliability**: Messages should now be handled more smoothly, especially if your connection isn't perfect.
- **Internal Improvements**: Some under-the-hood changes to how the app finds its files, leading to better stability.

### Do I need to do anything?
- Reinstall PySAIC via MO2

---

## `0.3.0b11` - 2026-05-15
### Short summary
- **PDA Chat**: You can now chat directly from your PDA, with features like unread message indicators, message timestamps, and dynamic message display templates.
  - **Compatibility**: Enhanced integration with mods like [Fatal Error](https://www.moddb.com/addons/fatal-error-by-ncenka) and [iTheon-PDA-Taskboard](https://github.com/lTheon/iTheon-PDA-Taskboard).
- **Themes**: More ways to customize your app's look! Theme management is improved with icon support, and it's easier to create, select, and delete themes.
- **New Features**:
  - Support for password-protected IRC channels.
  - Integrated tutorial into the FOMOD installer.
- **Payment Shortcuts**: The `/pay` command now understands human-readable amounts (e.g., `/pay user 1.5k` for 1500).
- **New Maps**: Added support for Grimwood, Promzone, and Town Yuzhniy.
- **User Experience**:
  - Improved nickname auto-completion with cycling through matches.
  - Better user list sorting and status indicators.
  - Clearer messages for unsupported versions and connection events.
  - Word deletion in chat with `Ctrl+Backspace`.
- **Mod Organizer 2**: Fully supported. You don't need to install manually into the game folder anymore.
- **Performance**: Faster and smoother synchronization between chat and game.

### Fixes:
- Fixed display issues with messages on screen and avatar handling.
- Resolved issues with user state display when offline and nickname auto-completion in-game.
- Fixed scrolling down issues and incorrect faction tags in death messages.
- Improved handling of IRC connection waiting times.

### Do I need to do anything?
- You need to copy all the files and restart your game.

---

## `0.3.0b10` — 2026-05-11
## Short summary
- Fix issue that prevented avatar picker from rendering
- Fix issue related to in-game icon display

### Do I need to do anything?
- if you are updating from 0.3.0b8
  - you only need to turn off client and update PySAIC, no game restart is required
- if you are updating from anything else
  - You need to copy all the files and restart your game.

---

## `0.3.0b9` — 2026-01-15
### Short summary
- Fix error that might occur when applying colors in preview mode
- Fix typos

### Do I need to do anything?
- if you are updating from 0.3.0b8
  - you only need to turn off client and update PySAIC, no game restart is required
- if you are updating from anything else
  - You need to copy all the files and restart your game.

## `0.3.0b8` — 2026-01-15
### Short summary
- Add faction colored nicks in-game user list
  - you can toggle this option in settings. It is enabled by default
- Improved emission and underground detection
- Improved faction and avatar syncing in-game
- New option for the disconnect: Random
  - Depending on the setting, it will each time choose if you client will stay in/disconnect/malform text during emission or going underground
- Made Clear Sky more distinguishable from Mercenary in user list
  - their colors were too similar, Clear Sky is now a lighter shade of blue
- Colors:
  - changed default theme from gray to more dark ones
  - now you can configure everything you want, from faction colors to the button color
  - in-game faction colors are hardcoded, they are not synchronized, yet.
- Font:
  - all settings are configurable in the options
  - changed default font from `Microsoft Sarif Sans` to `JetBrains Mono`
  - default font size is `10`
- Messages will stay on after loading the map
  - previously after loading into new map chat history in game was missing

### Do I need to do anything?
You need to copy all the files and restart your game.

## `0.3.0b7` — 2025-11-14
### Short summary
- Add `/reply` command to quickly reply to the last private message received or sent.
  - there is also alias `/r` for convenience.
- Add option to configure in-game user list display.
- Improved user list sorting.
- Fix issue with text malform, making some messages not being properly formatted in `0.3.0b6`.

### Do I need to do anything?
You need to copy all the files and restart the game.

---

## `0.3.0b6` — 2025-11-11
### Short summary
- Fix config issue that was causing some settings to not be saved properly in `0.3.0b5`

### Do I need to do anything?
Just update chat app, game files did were not changed so no game restart is required.

---

## `0.3.0b5` — 2025-11-11

### Short summary
A small update focused on making the chat experience smoother and less distracting. We improved syncing, reduced noisy messages, and made disconnects and window behavior more predictable.

### What you'll notice
- Fewer sync interruptions: the app keeps chat and player info up-to-date more smoothly.
- Quieter app: less technical noise and fewer background messages.
- More control over disconnects: you can choose when the app disconnects, with separate settings for emission and underground connections so each behaves the way you prefer.
- Better window focus: the right chat window comes forward when needed.

### Fixes and improvements
- Improved handling of occasional sync errors so you see fewer interruptions.
- Lowered background logging noise for a cleaner experience.
- Tidied up window and disconnect behavior to avoid surprises when switching or closing the app.

### Do I need to do anything?
No. Update to `0.3.0b5` and continue using the app as usual. If you see repeated sync failures or missing visuals, please take a screenshot and report it.

### Need help?
Open an issue or contact support with a short description and steps to reproduce the problem; screenshots help a lot.

---

## Release notes (since `0.3.0b4`)

### Short summary
This update makes the chat app more stable and easier to use. We focused on fixing annoying sync problems, reducing noisy messages, and making window and disconnect behavior more predictable. Most changes are behind the scenes, but you should feel the app is smoother and less distracting.

### What you'll notice (high level)
- Fewer sync interruptions: data syncing is more reliable, so messages and player info update more smoothly.
- Less noise: unnecessary technical messages and logs are reduced — the app feels quieter.
- Clearer behavior when disconnecting or switching: closing or reconnecting should work more predictably.
- Better window focus: the app manages windows and focus more helpfully when you switch instances.
- Small UI and icon fixes: some icons and small visuals were tidied up.

### New or improved features (user-facing)
- More reliable player status and chat synchronization.
- An IRC window for raw IRC messages (helpful if you want to see the activity coming from IRC servers).
- Improvements to window focus so the correct chat window is brought forward when needed.

### Fixes you might notice
- Less chance of duplicate nicknames causing confusion.
- Small text fixes in messages and dialogs.
- Improved handling when the app shuts down so the local server closes properly.

### Under the hood (short)
We updated several libraries and refactored internal code to improve stability and performance. If you're not a developer, you don't need to worry about these details — this work is to make the app more stable for everyone.

### Do I need to do anything?
No. Just update to the latest version and continue using the app as before. If you run into problems (sync failing repeatedly, odd errors, or missing icons), please tell us the steps to reproduce the issue and include a screenshot if possible.

### Need help or want to report a bug?
Open an issue or contact support with a short description of what happened and what you were doing. Screenshots and the exact steps to reproduce the problem help us fix things faster.

---

## Changes since `0.2.0` (brief user summary)
- Added avatar editor and more avatar options.
- Better chat synchronization and new IRC commands support.
- Popup notifications for messages.
- Blocking options for users and words in chat.
- Improved login, reconnection, and message display behaviors.
- Various bug fixes and small UI improvements.

If you'd like the changelog to be even shorter (one-liner per release) or translated into another language, tell me which format you prefer.
