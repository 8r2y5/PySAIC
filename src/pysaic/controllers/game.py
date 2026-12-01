import logging
from datetime import datetime
from typing import Iterable, Optional

import inject

from pysaic.entities import ChatUser
from pysaic.enums import FactionsEnum, HistoryMessageEnum
from pysaic.state import HistoryEntry, State
from pysaic.use_cases.irc_mode_to_user_type import parsed_mode_to_name

logger = logging.getLogger(__name__)


def time_now():
    return datetime.now().strftime("%H:%M")


def ensure_game_is_running(func):
    @inject.autoparams()
    def wrapper(*args, state: State, **kwargs):
        if state.game_location is None:
            logger.debug('Game is not running, skipping "%s"', func.__name__)
            return False

        return func(*args, **kwargs)

    return wrapper


@ensure_game_is_running
def add_channel_message_to_game(
    faction_actor: str,
    author: str,
    icon_id: str,
    reputation_author: str,
    rank_author: str,
    highlight: str,
    user_type: str,
    content: str,
    message_time: str | None = None,
):
    return add_to_crc_input_file(
        "/".join(
            (
                "Message",
                message_time or time_now(),
                faction_actor,
                author,
                icon_id,
                reputation_author,
                rank_author,
                highlight,
                user_type,
                content,
            )
        )
    )


@ensure_game_is_running
def add_dm_message_to_game(
    author_faction_actor: str,
    user_type: str,
    author: str,
    icon_id: str,
    reputation_author: str,
    rank_author: str,
    receiver: str,
    content: str,
    message_time: str | None = None,
):
    return add_to_crc_input_file(
        "/".join(
            (
                "Query",
                message_time or time_now(),
                author_faction_actor,
                user_type,
                author,
                icon_id,
                reputation_author,
                rank_author,
                receiver,
                content,
            )
        )
    )


def ask_for_actor_status():
    add_setting_to_game("ActorStatus", "Query")


def ask_for_handshake(state_id):
    add_setting_to_game("Handshake", state_id)


def set_ingame_display_setting(value: str):
    add_setting_to_game("UserDisplayStyle", value)


def set_ingame_display_setting_order_setting(value: str):
    add_setting_to_game("InGameUserDisplayOrder", value)


@ensure_game_is_running
def add_information_message_to_game(content: str):
    return add_to_crc_input_file(f"Information/{time_now()}/{content}")


@ensure_game_is_running
def add_error_message_to_game(content: str):
    add_to_crc_input_file(f"Error/{time_now()}/{content}")


@ensure_game_is_running
def add_signal_state(content: str):
    logger.debug("Adding signal state: %s", content)
    add_to_crc_input_file(f"SignalState/{content}")


@ensure_game_is_running
def trigger_hazard_in_game(hazard_type: str):
    logger.debug("Triggering hazard in game: %s", hazard_type)
    add_to_crc_input_file(f"Hazard/{hazard_type}")


@ensure_game_is_running
def ask_about_inventory():
    logger.debug("Asking about inventory")
    add_to_crc_input_file("InventoryList/")


@ensure_game_is_running
def add_item_to_inventory(
    item_id: str,
    amount: str = "1",
    amount_type: str = "single",
    condition: str = "1",
    parts_string: str = "none",
    upgrades_string: str = "none",
    attachments_string: str = "none",
):
    logger.debug(
        "Adding %s, %s, %s, %s, %s, %s, %s",
        item_id,
        amount,
        amount_type,
        condition,
        parts_string,
        upgrades_string,
        attachments_string,
    )
    return add_to_crc_input_file(
        "/".join(
            (
                "Item",
                "add",
                item_id,
                "none",
                amount,
                amount_type,
                condition,
                parts_string,
                upgrades_string,
                attachments_string,
            )
        )
    )


@ensure_game_is_running
def add_faction_colored_nicks(enabled: bool):
    add_setting_to_game("FactionColoredNicks", str(enabled))


def _get_clear_nick(user: ChatUser):
    return user.name.lstrip("@%+")


def _get_message_metadata(
    message_type: HistoryMessageEnum, me: ChatUser, param: str | None = None
):
    match message_type:
        case HistoryMessageEnum.dm_to | HistoryMessageEnum.dm_from:
            return f"{message_type},{_get_clear_nick(me)}"
        case HistoryMessageEnum.money_recv | HistoryMessageEnum.money_sent:
            return f"{message_type},{param}"
        case _:
            return f"{message_type},"


@ensure_game_is_running
def add_message_history(history: Iterable[HistoryEntry], clear: bool = True):
    """
    Silent history lines (PDA / chat box log, no news popup).
    clear=True first empties the game's log.
    """
    if clear:
        add_to_crc_input_file("HistoryClear")
    for entry in history:
        source, me, message_content = entry.source, entry.me, entry.content
        add_to_crc_input_file(
            "/".join(
                (
                    "History",
                    entry.time,
                    str(_get_chat_user_faction(source.faction)),
                    _get_clear_nick(source),
                    str(source.avatar),
                    source.reputation.value.title(),
                    str(source.rank),
                    str(me.name in message_content),
                    parsed_mode_to_name(source.irc_mode),
                    _get_message_metadata(
                        entry.message_type, me, message_content
                    ),
                    message_content,
                )
            )
        )


@ensure_game_is_running
def replay_message_as_new(entry: HistoryEntry) -> bool:
    """
    Shows a message the game missed as a normal new one (news popup and
    sound), with the time it was originally received.
    """
    source = entry.source
    faction = str(_get_chat_user_faction(source.faction))
    nick = _get_clear_nick(source)
    user_type = parsed_mode_to_name(source.irc_mode)
    if entry.message_type == HistoryMessageEnum.dm_from:
        return add_to_crc_input_file(
            "/".join(
                (
                    "Query",
                    entry.time,
                    faction,
                    user_type,
                    nick,
                    str(source.avatar),
                    source.reputation.value.title(),
                    str(source.rank),
                    _get_clear_nick(entry.me),
                    entry.content,
                )
            )
        )
    return add_to_crc_input_file(
        "/".join(
            (
                "Message",
                entry.time,
                faction,
                nick,
                str(source.avatar),
                source.reputation.value.title(),
                str(source.rank),
                str(entry.me.name in entry.content),
                user_type,
                entry.content,
            )
        )
    )


# noinspection PyTypeHints
def _get_chat_user_faction(faction: Optional[FactionsEnum]):
    return faction or FactionsEnum.Anonymous


def _get_chat_user_data(chat_user: ChatUser):
    return ",".join(
        (
            _get_clear_nick(chat_user),
            str(_get_chat_user_faction(chat_user.faction)),
            str(chat_user.rank),
            chat_user.reputation.value.title(),
            str(int(chat_user.afk)),
            str(chat_user.avatar),
            parsed_mode_to_name(chat_user.irc_mode),
        )
    )


def _show_region_in_game() -> bool:
    try:
        return inject.instance(State).config.in_game_show_region is True
    except Exception:
        return False


# Short map names that the first-letters rule would get wrong or make clash
SHORT_MAP_NAMES = {
    "l04u_labx18": "X18",
    "l08u_brainlab": "X16",
    "labx8": "X8",
    "promzona": "PZ",
    "l12u_sarcofag": "CN",
}
SHORT_MAP_MAX_CHARS = 3


def short_map_name(location) -> str:
    """
    Short English map name shown before the region in the game's user list:
    first letters of the capitalised words ("Army Warehouses" -> "AW",
    "South of the CNPP" -> "SC"), or the first two letters of a one-word name
    ("Cordon" -> "Co").
    """
    if location.name in SHORT_MAP_NAMES:
        return SHORT_MAP_NAMES[location.name]
    words = [
        word for word in str(location.value).split() if word[:1].isalnum()
    ]
    if not words:
        return ""
    if len(words) == 1:
        return words[0][:2]
    initials = "".join(
        word[0] for word in words if word[0].isupper() or word[0].isdigit()
    )
    return (initials or words[0][:2])[:SHORT_MAP_MAX_CHARS]


def _get_chat_user_location(chat_user: ChatUser) -> str:
    if not chat_user.in_game:
        return str(chat_user.in_game)
    # "<map>:<region>:<short map name>" only when the player wants regions in
    # the game list. The short name has no ":" (map names come from locations.yml)
    if chat_user.region and _show_region_in_game():
        short_name = (
            short_map_name(chat_user.location)
            .replace(":", "")
            .replace("/", "")
        )
        return f"{chat_user.location.name}:{chat_user.region}:{short_name}"
    return chat_user.location.name


def serialize_chat_user(chat_user: ChatUser):
    return f"{_get_chat_user_data(chat_user)} = {_get_chat_user_location(chat_user)}"


@ensure_game_is_running
def add_users_list_to_game(users: Iterable[ChatUser]):
    if not users:
        logger.warning("No users to update")
        return

    add_to_crc_input_file(
        f"Users/{'/'.join(serialize_chat_user(user) for user in users)}"
    )


@ensure_game_is_running
def add_user_update_to_game(user: ChatUser):
    add_to_crc_input_file(f"UserUpdate/{serialize_chat_user(user)}")


@ensure_game_is_running
def remove_user_from_game(nick: str):
    add_to_crc_input_file(f"UserRemove/{nick}")


@ensure_game_is_running
def add_money_to_user(author: str, reputation: str, rank: str, amount: str):
    add_to_crc_input_file(
        f"MoneyRecv/{time_now()}/{author}/{reputation}/{rank}/{amount}"
    )


@ensure_game_is_running
def remove_money_from_player(player: ChatUser, receiver: str, amount: str):
    add_to_crc_input_file(
        f"Money/{time_now()}/{player.name}/{player.reputation}/{player.rank}/{receiver}/{amount}"
    )


@ensure_game_is_running
def add_setting_to_game(setting: str, value: str):
    add_to_crc_input_file(f"Setting/{setting}/{value}")


@ensure_game_is_running
def send_trade_open_to_game(session_id: str, partner_nick: str):
    logger.debug("Opening in-game trade window with %s", partner_nick)
    add_to_crc_input_file(f"Trade/Open/{session_id}/{partner_nick}")


@ensure_game_is_running
def send_trade_check_to_game(
    session_id: str, ref_id: str, item_id: str, extra_sections: str = "none"
):
    """extra_sections: comma-separated attachment sections, or "none"."""
    logger.debug(
        "Asking game to check item %s (extra: %s)", item_id, extra_sections
    )
    add_to_crc_input_file(
        f"Trade/Check/{session_id}/{ref_id}/{item_id}/{extra_sections}"
    )


@ensure_game_is_running
def send_trade_check_failed_to_game(
    session_id: str, ref_id: str, item_id: str
):
    logger.debug("Sending trade check failed for item %s", item_id)
    add_to_crc_input_file(f"Trade/CheckFailed/{session_id}/{ref_id}/{item_id}")


@ensure_game_is_running
def send_trade_partner_add_to_game(
    session_id: str,
    ref_id: str,
    item_id: str,
    amount: str = "1",
    condition: str = "1",
    parts_string: str = "none",
    upgrades_string: str = "none",
    attachments_string: str = "none",
):
    logger.debug(
        "Sending partner item add to game: %s (ref %s)", item_id, ref_id
    )
    add_to_crc_input_file(
        "/".join(
            (
                "Trade",
                "PartnerAdd",
                session_id,
                ref_id,
                item_id,
                amount,
                condition,
                parts_string,
                upgrades_string,
                attachments_string,
            )
        )
    )


@ensure_game_is_running
def send_trade_partner_del_to_game(session_id: str, ref_id: str):
    logger.debug("Sending partner item del to game: ref %s", ref_id)
    add_to_crc_input_file(f"Trade/PartnerDel/{session_id}/{ref_id}")


@ensure_game_is_running
def send_trade_partner_accept_to_game(session_id: str):
    logger.debug("Sending partner accept to game")
    add_to_crc_input_file(f"Trade/PartnerAccept/{session_id}")


@ensure_game_is_running
def send_trade_partner_finalize_to_game(session_id: str):
    logger.debug("Sending partner finalize to game")
    add_to_crc_input_file(f"Trade/PartnerFinalize/{session_id}")


@ensure_game_is_running
def send_trade_reset_accept_to_game(session_id: str):
    logger.debug("Sending reset accept to game")
    add_to_crc_input_file(f"Trade/ResetAccept/{session_id}")


@ensure_game_is_running
def send_trade_verify_request_to_game(session_id: str):
    logger.debug("Sending verify request to game")
    add_to_crc_input_file(f"Trade/VerifyRequest/{session_id}")


@ensure_game_is_running
def send_trade_success_to_game(session_id: str):
    logger.debug("Sending trade success to game")
    add_to_crc_input_file(f"Trade/Success/{session_id}")


@ensure_game_is_running
def send_trade_notice_to_game(text: str):
    """Trade notice for the trade window's chat (news popup if it's closed)."""
    add_to_crc_input_file(f"Trade/Notice/{time_now()}/{text}")


@ensure_game_is_running
def send_trade_item_state_to_game(
    session_id: str, ref_id: str, item_state: str, progress: str = ""
):
    """
    Handshake state of one of our offered items:
    sending (partner's game knows the section, details are being streamed;
    progress "<sent>/<total>") or done (everything left the send queue).
    """
    suffix = f"/{progress}" if progress else ""
    add_to_crc_input_file(
        f"Trade/ItemState/{session_id}/{ref_id}/{item_state}{suffix}"
    )


@ensure_game_is_running
def send_trade_partner_pending_to_game(
    session_id: str, ref_id: str, item_id: str, amount: str, condition: str
):
    """Partner started streaming a complex item (ADDCOMPLEX)."""
    add_to_crc_input_file(
        f"Trade/PartnerPending/{session_id}/{ref_id}/{item_id}/{amount}/{condition}"
    )


@ensure_game_is_running
def send_trade_abort_to_game(session_id: str, reason: str = "cancelled"):
    logger.debug("Sending trade abort to game: %s", reason)
    add_to_crc_input_file(f"Trade/Abort/{session_id}/{reason}")


# chat lines the game can't show while it's away (loading a save or changing
# map); they are replayed from State.last_messages on the next sync instead.
# Money, items, trade and settings still go through.
CHAT_LINE_TYPES = frozenset(
    ("Message", "Query", "Information", "Error", "History", "HistoryClear")
)


def _is_chat_line(content: str) -> bool:
    return content.split("/", 1)[0] in CHAT_LINE_TYPES


@inject.autoparams("state")
def add_to_crc_input_file(content: str, state: State) -> bool:
    """Sends one line to the game. Returns True if it was written."""
    if state.game_away_since is not None and _is_chat_line(content):
        logger.debug("Game is away, keeping chat line for later: %r", content)
        return False

    content = (
        content.encode("utf-8", errors="replace")
        .decode("utf-8")
        .replace("\n", "")
        .replace("\r", "")
    )

    if state.game_transport:
        if state.player.afk:
            logger.debug("Player is afk, not sending message to game")
            return False
        if state.game_transport.is_closing() is True:
            logger.warning("Game connection is closing, message not sent")
            return False

        logger.debug("Sending to game via socket: %r", content)
        try:
            state.game_transport.write((f"{content}\n").encode())
        except Exception as e:
            logger.exception("Failed to write to socket: %s", e)
            state.game_transport = None
            return False
        return True

    logger.warning("There is no connection with game yet!")
    return False
