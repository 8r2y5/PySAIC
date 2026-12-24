"""
Bringing the game up to date after it (re)connects: settings, chat history,
messages it missed while it was away, and the user list.
"""

import logging

from pysaic.config import Config
from pysaic.controllers.game import (
    add_faction_colored_nicks,
    add_information_message_to_game,
    add_message_history,
    add_setting_to_game,
    add_signal_state,
    add_users_list_to_game,
    ask_for_actor_status,
    replay_message_as_new,
    set_ingame_display_setting,
    set_ingame_display_setting_order_setting,
)
from pysaic.entities import ChatUser
from pysaic.enums import (
    FactionsEnum,
    HistoryMessageEnum,
    RankEnum,
    ReputationEnum,
)
from pysaic.history.types import HistoryRow, MessageType
from pysaic.settings import MAX_MESSAGE_LOG_LENGTH, MISSED_MESSAGES_POPUP_LIMIT
from pysaic.state import HistoryEntry, State
from pysaic.ui.history.renderer import faction_tag
from pysaic.use_cases.bounty_protocol.target import (
    resend_active_contracts,
    tell_death_news,
)
from pysaic.use_cases.money_transfer import give_pending_money
from pysaic.use_cases.ui.utils import normalize_content

logger = logging.getLogger(__name__)

# only other people's chat is shown again as new; our own messages, info
# lines and money transfers stay in the history (replaying a money line
# would move the money again)
REPLAYABLE_TYPES = (HistoryMessageEnum.channel, HistoryMessageEnum.dm_from)


def load_saved_messages(state: State, config: Config):
    """
    Fills the game's chat log with the last messages from the saved chat
    history, so it isn't empty after the app was restarted. They only go to
    the log, they never pop up as new.
    """
    rows = state.history.recent_for_game(
        config.server.previous_channel, MAX_MESSAGE_LOG_LENGTH
    )
    me = state.player.create_chat_user()
    # conversations are stored under the partner's lowercase nick
    partner_nicks = {
        row.channel: row.nick
        for row in rows
        if row.msg_type == MessageType.pm
        and row.nick
        and row.nick != state.nick
    }
    state.last_messages.extend(
        _saved_row_to_entry(row, me, partner_nicks) for row in rows
    )
    logger.info("Loaded %d saved messages for the game", len(rows))


def _with_saved_standing(user: ChatUser, row: HistoryRow) -> ChatUser:
    """A copy of the user with the rank and reputation they had then."""
    user = user.copy()
    user.rank = RankEnum.unknown
    if row.rank in RankEnum:
        user.rank = RankEnum(row.rank)
    user.reputation = ReputationEnum.unknown
    if row.reputation in ReputationEnum:
        user.reputation = ReputationEnum(row.reputation)
    return user


def _saved_row_to_entry(
    row: HistoryRow, me: ChatUser, partner_nicks: dict[str, str]
) -> HistoryEntry:
    sent_by_us = row.nick == me.name
    faction = FactionsEnum[faction_tag(row.faction)]
    if sent_by_us:
        me = _with_saved_standing(me, row)
    message_type = HistoryMessageEnum.channel
    if row.msg_type == MessageType.pm:
        message_type = (
            HistoryMessageEnum.dm_to
            if sent_by_us
            else HistoryMessageEnum.dm_from
        )

    if message_type == HistoryMessageEnum.dm_to:
        source = ChatUser(
            partner_nicks.get(row.channel, row.channel),
            faction=FactionsEnum[faction_tag(row.target_faction)],
        )
    # a death report is told by a made-up stalker, also when it's about us
    elif sent_by_us and row.msg_type != MessageType.death:
        source = me
    else:
        source = _with_saved_standing(
            ChatUser(row.author or "?", faction=faction), row
        )

    return HistoryEntry(
        row.created_at.strftime("%H:%M"),
        message_type,
        source,
        me,
        normalize_content(row.content),
        row.created_at,
    )


def can_sync_game(state: State) -> bool:
    return (
        state.game_transport is not None
        and state.game_location is not None
        and state.player.afk is False
    )


def sync_game(state: State, config: Config) -> bool:
    """
    Sends everything the game needs after it (re)connected. Returns False
    if the game can't take it now (no connection, AFK, game not found yet);
    the next handshake or coming back from AFK tries again.
    """
    if not can_sync_game(state):
        logger.debug("Not syncing game now")
        return False

    logger.info("Syncing game")
    send_settings_to_game(state, config)
    send_history_to_game(state)
    add_users_list_to_game(state.chat_users.values())
    # rank, reputation, map and bounty info may have changed while the game
    # was away (AFK closes its socket, so their updates were lost)
    ask_for_actor_status()
    resend_active_contracts(state)
    tell_death_news(state)
    give_pending_money(state)
    state.synced_transport = state.game_transport
    return True


def send_settings_to_game(state: State, config: Config):
    add_setting_to_game("NewsDuration", str(config.news_duration))
    add_setting_to_game("ChatKey", config.chat_key.upper())
    add_setting_to_game(
        "NickAutoCompleteKey",
        config.nick_auto_complete_key.upper(),
    )
    add_setting_to_game("NewsSound", str(config.news_sound).title())
    add_setting_to_game("CloseChat", str(config.close_chat).title())
    add_setting_to_game(
        "DisconnectWhenBlowoutOrUnderground",
        str(True).title(),
    )
    add_setting_to_game("CurrentChannel", config.server.previous_channel)
    add_setting_to_game(
        "Channels",
        ",".join(
            f"{channel.name} = {channel.description}"
            for channel in config.server.channels
        ),
    )
    set_ingame_display_setting(config.in_game_users_display.name)
    set_ingame_display_setting_order_setting(
        config.in_game_users_display_order.name
    )
    add_signal_state(str(state.fake_disconnect))
    add_faction_colored_nicks(config.faction_colored_nicks)


def _is_replayable(entry: HistoryEntry, nick: str) -> bool:
    return (
        entry.message_type in REPLAYABLE_TYPES
        and entry.source.name.lstrip("@%+") != nick
    )


def pick_messages_to_replay(state: State) -> tuple[list[HistoryEntry], int]:
    """
    Other people's messages received while the game was away: the newest
    MISSED_MESSAGES_POPUP_LIMIT to show as new, and how many older missed
    ones only go to the history.
    """
    missed = [
        entry
        for entry in state.missed_messages_since_away()
        if _is_replayable(entry, state.nick)
    ]
    shown = missed[-MISSED_MESSAGES_POPUP_LIMIT:]
    return shown, len(missed) - len(shown)


def send_history_to_game(state: State):
    """
    Replaces the game's chat log with the last messages. Messages the game
    missed while it was away are shown as new ones (popup and sound) instead
    of silently landing in the log.
    """
    to_replay, only_in_history = pick_messages_to_replay(state)
    # the game is back: chat lines go through again from here on
    state.game_away_since = None

    replay_ids = {id(entry) for entry in to_replay}
    add_message_history((), clear=True)
    told_about_older = False
    for entry in tuple(state.last_messages):
        if id(entry) not in replay_ids:
            add_message_history((entry,), clear=False)
            continue

        if only_in_history and not told_about_older:
            told_about_older = True
            add_information_message_to_game(
                f"{only_in_history} more "
                f"{'message' if only_in_history == 1 else 'messages'} "
                "arrived while you were away, you can read them in the "
                "PDA chat history."
            )
        replay_message_as_new(entry)

    if to_replay:
        logger.info(
            "Showed %d missed messages as new, %d only in history",
            len(to_replay),
            only_in_history,
        )
