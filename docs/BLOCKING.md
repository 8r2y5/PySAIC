# Blocking players and words

Blocked messages don't show up in the app or in game. Your blocks are saved, so they stay after a restart, and nobody is told that you blocked them.

## The block list window

Type `/block` or `/blockword` on its own, or press **Block list** in `Options` -> `Players` -> **Blocking**. Players are on the left, words on the right.

| Do this | What happens |
|---|---|
| Type in a **Test a ... pattern** box | Shows what it would block, before you block it. |
| Press **Block** next to the box (or `Ctrl+Enter`) | Blocks it. |
| Pick a line in the list and press **Remove** | Unblocks it. |

**Testing a player:** nicks from your chat history are suggested as you type, and you see everyone from your history the pattern would block. Leave the box empty to see who is blocked now.

**Testing a word:** type a sample message, and the parts the pattern catches are marked. Leave the pattern box empty to test the message against all your blocked words.

## Patterns

You can block a plain nick or word, or a pattern:

| Write | It means | Example |
|---|---|---|
| `*` | any text, or nothing | `Wolf*` |
| `?` | any one character | `Wolf?` |
| `[abc]` | one of these characters | `Wolf[123]` |
| `[!abc]` | any character except these | `Wolf[!123]` |

Upper and lower case don't matter. Players and words are matched differently:

| | Has to match | Example | Blocks | Doesn't block |
|---|---|---|---|---|
| **Player** | the whole nick | `Wolf*` | Wolf, wolf_, Wolf2 | BigWolf |
| **Word** | any part of the message | `free*money` | "get free easy money now" | "free stuff" |

Because a word is found anywhere, blocking `ass` also blocks "pass". Test it first.

## What happens to a message

```mermaid
flowchart TD
    A[PlayerA sends a message] --> B{Nick on your<br/>block list?}
    B -- yes --> R[PySAIC remembers<br/>PlayerA's address] --> X[Hidden]
    B -- no --> C{Contains a<br/>blocked word?}
    C -- yes --> X
    C -- no --> D{Address remembered from<br/>a blocked player?}
    D -- yes --> X
    D -- no --> S[You see it]
```

- Changing nick doesn't help a blocked player: once PySAIC has seen their address, it blocks that address under any nick.
- Unblocking a player also forgets the addresses remembered for them.
- Your own messages from the game are never blocked, and you can't add a player pattern that would block yourself.
- Blocked messages are still kept in your chat history. The [history search](CHAT_HISTORY.md#searching) can include them.

## Commands

| Command | What it does |
|---|---|
| `/block` or `/blockword` | Opens the block list window |
| `/block add [nick]` | Blocks a player or a nick pattern |
| `/block del [nick]` | Unblocks them (write it the same way as when you added it) |
| `/block list` | Lists blocked players in the chat |
| `/blockword add [word]` | Blocks a word or a word pattern |
| `/blockword del [word]` | Unblocks it |
| `/blockword list` | Lists blocked words in the chat |
