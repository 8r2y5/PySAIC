# Installation and troubleshooting

PySAIC has two parts: the **mod**, which goes into the game, and the **app** (`pysaic.exe`), which connects the game to the chat. The app has to be running while you play.

## What you need

- *S.T.A.L.K.E.R.: Anomaly* 1.5.3, on its own or in a modpack.
- The [modded exes](https://github.com/themrdemonized/xray-monolith). Many modpacks, like GAMMA, already come with them.
- Optional: Mod Configuration Menu (MCM), if you want a [key that mutes chat pop-ups](CHATTING_IN_GAME.md#muting-pop-ups) or have to pick your keyboard layout.

## Mod Organizer 2 (recommended)

1. Install the downloaded archive like any other mod. The installer asks a few questions, see below.
2. Turn the mod on in the list on the left.
3. Right-click it, pick **Open in Explorer**, open the `pysaic` folder and run `pysaic.exe`. Make a shortcut to it on your desktop, so you don't have to look for it next time.
4. Start the game from Mod Organizer 2 and load a save. It doesn't matter if you start the app or the game first.

It works when the app says "Got response from game. Chat is now synced with game."

### What to pick in the installer

```mermaid
flowchart TD
    A{Chat in your PDA?} -- "no, just a chat window" --> B[Just Chatbox]
    A -- yes --> C[PDA Version]
    C --> D{Which PDA mod<br/>do you have?}
    D -- none --> E[No Taskboard]
    D -- "Fatal Error" --> F["Fatal Error<br/>(with or without Taskboard)"]
    D -- "Mod App Creator" --> G["Mod App Creator<br/>(with or without Taskboard)"]
    D -- "only Taskboard" --> H[Taskboard]
    D -- "I play a modpack<br/>or I don't know" --> I["I use a modpack (GAMMA, ZONA)<br/>or I'm not sure"]
    B --> J{Do you have<br/>Mags Redux?}
    J -- yes --> K[Mags Redux Patch]
    J -- no --> L[No Mags Redux Patch]
```

- **Just Chatbox** changes nothing in your PDA.
- **Fatal Error** has to be version 1796 or newer.
- Picked the wrong one? Install PySAIC again and pick another. Your settings stay.

### Where to put PySAIC in the mod list

| You picked | Where PySAIC goes |
|---|---|
| **Taskboard**, or **I use a modpack** | **Below** Taskboard. In Mod Organizer 2 the lower mod wins. In a modpack, the bottom of the list is the easiest place. |
| **Fatal Error** or **Mod App Creator** | Above or below them, both work. |
| **No Taskboard** or **Just Chatbox** | Anywhere. |

## By hand

If you don't use a mod manager, extract the archive anywhere and copy these into your Anomaly folder. Say yes when Windows asks to merge folders or replace files.

1. Everything inside `00_Core` (`bin`, `gamedata`, `res` and `pysaic`). This alone gives you the small chat window.
2. For chat in your PDA, also the `gamedata` folder from `01a_PDA`, and then **one** of these:

| Your PDA mod | What to copy |
|---|---|
| None | `gamedata` from `02a_Just_PySAIC` |
| Fatal Error | `gamedata` from `02a_Fatal_Error_App` |
| Mod App Creator | `gamedata` from `02a_Mod_App_Creator` |
| Only Taskboard | `pda_16.xml` from `02a_Taskboard`, into `gamedata\configs\ui` |

If you use the chat window with Mags Redux, copy `gamedata` from `02b_Mags_Redux_Patch` instead of step 2.

Then run `pysaic.exe` from the `pysaic` folder in your Anomaly folder.

## Updating

Close the game and PySAIC first.

- **Mod Organizer 2:** install the new archive under the same name and pick **Replace**, not **Merge**. Merging leaves old files behind, and they get in the way of the new ones.
- **By hand:** in `gamedata\scripts`, delete the old PySAIC files, which start with `pysaic`, `z_pysaic` or `crc_`. Then copy the new version in as above.

Your settings, themes, chat history and [your own texts](CUSTOM_MESSAGES.md) are in `%appdata%\PySAIC`, so updating doesn't touch them. If you put files like `server.yml` next to `pysaic.exe`, save a copy first: **Replace** deletes them.

## Troubleshooting

### The app and the game don't connect

| What you see in the app | What to do |
|---|---|
| Nothing about the game, even though it's running | The app looks for the game every few seconds. If it never finds it, check that the game's exe still has its original name, starting with `AnomalyDX`. |
| "Found game process ... Waiting for game to respond..." and nothing more | Load a save, the game doesn't answer from the main menu. If that doesn't help, check that PySAIC is turned on in your mod list and that you started the game from Mod Organizer 2. |
| "Could not find game location" | Keep `pysaic.exe` in its `pysaic` folder and use a shortcut instead of moving it. If your modded exes are installed as a mod, move them into `Anomaly\bin`. |
| "Please update your game script" | The app and the mod are from different versions. Update as described above, start the app from the new version's folder and restart the game. |
| "Unknown location: ..." | You are on a map PySAIC doesn't know. See [Naming maps](CUSTOM_MESSAGES.md#naming-maps). |

### Something is wrong in the game

| Problem | What to do |
|---|---|
| "The chat tab is missing from your PDA..." | Another PDA mod, like Taskboard, loads after PySAIC. Drag PySAIC below it in your mod list and restart the game. |
| Other tabs are missing from the PDA | You probably picked the wrong PDA mod in the installer. Install PySAIC again and pick the one you have. |
| `Enter` doesn't open the chat in the PDA | You need a PDA in its slot in your inventory. |
| "[SIGNAL LOST]" when you open the chat | You are in an emission, a psy storm or underground. See [Emissions and signal loss](EMISSIONS_AND_SIGNAL.md#signal-loss), you can turn it off. |
| Wrong letters when you type in the PDA | Pick your [keyboard layout](CHATTING_IN_GAME.md#settings-in-mcm). |
| Messages don't pop up | Pop-ups may be [muted](CHATTING_IN_GAME.md#muting-pop-ups). |
| Trading or bounties don't work | Both are off until you turn them on. See [Trading](TRADING.md#if-something-doesnt-work) and [Bounty squads](BOUNTY_SQUADS.md). |

### Still stuck?

Ask on our [Discord](https://discord.gg/9ef8NKjEjg). Say which modpack or PDA mods you use and what you picked in the installer. These files help us find the problem:

- `pysaic.log` and `pysaic_error.log` from `%appdata%\PySAIC\logs`
- if the game crashed, the newest log from `appdata\logs` in your Anomaly folder

The PySAIC logs can contain your chat messages, so look through them before you share them in public.
