# Chat history

PySAIC saves your chat on your own computer and nowhere else. When you start the app, your channel's last messages are already there, and opening a private chat shows your earlier conversation with that player.

## Reading older messages

- Scroll to the top of the chat to load older messages. A date line shows where a new day starts.
- While you read, the chat stays where you are. **Jump to Present** takes you back to the newest messages and shows how many new ones came in.
- Switching channels shows that channel's earlier messages.

## Searching

| Press | What it does |
|---|---|
| `Ctrl+F` | Finds words in the open chat. `Enter` goes to the previous match, `Shift+Enter` to the next, `Esc` closes. |
| `Ctrl+Shift+F` | Searches your whole history, in place of the player list. `Esc` brings the list back. |

The whole history search looks for words, a player (names are suggested as you type), a faction or dates. It can also include other channels, deaths, travels, notices, and messages from blocked players or words. Click a result to see it in the chat with the messages around it.

## Right-click and hover

- **Right-click a message** to copy it with its date and time, copy the player's IRC address, or search everything that player wrote.
- **Hover over a player's name** to see their IRC address and how often PySAIC has seen it. If they hardly ever use that address, the tooltip warns you, since it may be someone else using their name.

## Saving your chat to a file

Right-click the chat and pick **Export chat…**, press **Export…** in the history search, or type `/export`. You get a text or Markdown file with:

- the chat you have open,
- all results of your search, or
- messages picked by date, player and faction.

You can add each player's IRC address, which helps when you report someone.

## Options

In `Options` -> `Chat history`:

| Option | Default | What it does |
|---|---|---|
| **Keep chat history** | Forever | Or 30, 90 or 180 days. Also shows how much disk space your history takes. |
| **Messages shown at start** | 100 | How many show when the app starts or a private chat opens. |
| **Clear History** | | Deletes all saved messages. This can't be undone. |

Each IRC server has its own history.
