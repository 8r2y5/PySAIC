# Colors and themes

Everything here is in the app, in `Options` -> `Appearance`.

## Changing colors
Click **Colors…** to see every color PySAIC uses in one window:

![The Color Options window: chat, faction, player status and window colors, each with its color code and a button that shows the color](color_picker.png)

- Click the button next to a color to pick a new one, or type or paste a color code like `#ff9900` and press Enter.
- The window shows your changes right away, so you can see how a new background looks behind all the texts.
- The rest of the app changes when you click **Save**. **Cancel** leaves your colors as they were.

| Column | What it changes |
|---|---|
| **Chat** | Messages, times, links, private messages, notices, and the marks on words you search for |
| **Factions** | Player names, by faction |
| **Player status** | Online, offline, AFK, in an emission or psy storm, underground |
| **Window** | Backgrounds, the selected item and the scrollbars |

**Own nick** is only used when **Use static nick color** is on. Otherwise your nick has your faction's color.

## Themes
A theme is a full set of colors. Click **Themes…** to pick another one.

**Save** in the color window changes the theme you are using. To keep that theme as it is, make your own first:

1. Click **Themes…**, type a new name (letters, numbers and `_`) and click **Save/Create**. The new theme starts with your current colors.
2. Change its colors with **Colors…** and click **Save**.

Click **Save** in Options too, so PySAIC remembers which theme you picked. You can delete any theme except `pysaic`, the default one.

## Sharing a theme
Each theme is one small file in `%appdata%\PySAIC\themes`, e.g. `my_theme.yml`. Send it to a friend, they put it in the same folder, and it shows up the next time they open **Themes…**.
