# Connecting to other servers and Twitch

You can connect to any IRC server, not only the one Chernobyl Relay Chat uses. The server, port and channels are set in a file called `server.yml`.

## Where the file is

PySAIC creates `server.yml` in `%appdata%\PySAIC` the first time it starts. If you put a `server.yml` next to `pysaic.exe`, PySAIC uses that one instead, which is handy when you want to hand a ready file to your friends.

For Twitch chat, go to [Twitch](#twitch).

## Before you edit it

- Close PySAIC first. PySAIC saves this file again when you switch channels or save the Options, so changes made while it is running get lost, and so do any comments (lines starting with `#`).
- Keep a copy of your edited file. If PySAIC can't read it (for example a missing space or quote breaks the layout), it replaces it with the default one.

## What it looks like

The text after `#` explains each line and is not needed in your file:
```yaml
version: 2                        # keep this line, without it PySAIC turns ssl off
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
commands:                         # see "Commands on connect" below
- MODE {nick} +x
```

## Good to know

- `host`, `port`, `channels` and `previous_channel` must all be there, otherwise PySAIC won't start.
- To use an encrypted (SSL/TLS) connection, set `ssl: true` and the server's SSL port, usually `6697`. The normal port, usually `6667`, needs `ssl: false`. The two must match: plain on an SSL port (or SSL on a plain port) gets you disconnected right after connecting. New installs use the encrypted port `6697` with `ssl: true`. A file from an older PySAIC keeps its plain connection: PySAIC adds `ssl: false` to it, so switch it to `true` (and the port to `6697`) yourself if you want encryption.
- With SSL on, PySAIC checks the server's certificate, so `host` must be the server's real name (for example `irc.slashnet.org`, not an IP address).
- The `password` here is the server's password. Your own nick and its password are not in this file: set them in `Options` -> `Profile` (see [Registering your nick](../README.md#ability-to-identify-with-irc-server)).
- Your chat history is kept separately for each server.
- You can share this file with other players so they connect to the same server and channels.

## Commands on connect

You can add your own IRC commands that run when PySAIC connects to the server.
This can be useful for requesting extra features from the server or setting user modes.
To add them, close PySAIC, edit the `server.yml` file and add your commands under the `commands` section, one command per line, each starting with `- `.
`{nick}` is replaced with your current nick. Put a command in quotes if it contains a `:` or `#`.
By default, the following command is included (it hides your IP address on servers that support it):
```yaml
commands:
  - MODE {nick} +x
```

Example with more commands:
```yaml
commands:
  - "CAP REQ :twitch.tv/membership twitch.tv/tags twitch.tv/commands"
  - "MODE {nick} +B"
```

## Twitch

⚠️ **Note:** Twitch chat is not fully supported, and some PySAIC features may not work as expected.

### Example file

This is a complete `server.yml` for a Twitch connection. Change `your_twitch_username` and the token to your own.

```yaml
version: 2
host: 'irc.chat.twitch.tv'
port: 6667
ssl: false
password: 'oauth:your_oauth_token'
channels:
  - description: 'Your Channel'
    name: '#your_twitch_username'
previous_channel: '#your_twitch_username'
commands:
  - "CAP REQ :twitch.tv/membership twitch.tv/tags twitch.tv/commands"
```

### Steps

1.  **Create a Twitch Account:** If you don't already have one, create a free Twitch account.
2.  **Generate an OAuth Token:** Go to [Twitch Token Generator](https://twitchtokengenerator.com/) to generate a password for your account. This is a special token that Twitch needs for chat connections.
3.  **Set your name:** Start PySAIC, open `Options` -> `Profile` and set your name to your **Twitch username** (all lowercase). Then close PySAIC.
4.  **Configure `server.yml`:** Open the `server.yml` file and update the following settings:
      * `host`: Set to `irc.chat.twitch.tv`
      * `port`: Set to `6667`
      * `ssl`: Set to `false`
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
