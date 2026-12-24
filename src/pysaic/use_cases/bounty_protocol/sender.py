"""The sender's side: /bounty, QUOTE/CONFIRM out, OFFER/NO/ACCEPTED/
STATUS/REFUND in."""

import random
import time
import uuid
from typing import Optional

import inject

from pysaic.config import Config
from pysaic.controllers import game as game_controller
from pysaic.crc_strings.use_case import random_name_based_on_faction
from pysaic.entities import IrcUser
from pysaic.enums import LocationEnum
from pysaic.state import State
from pysaic.use_cases.bounty import FACTION_ALIASES, TIERS
from pysaic.use_cases.bounty_penalty import (
    settings_fingerprint,
    watch_my_settings,
)
from pysaic.use_cases.bounty_pricing import MAX_SIZE, PRICE_CAP, LocationMode
from pysaic.use_cases.bounty_protocol.common import (
    BREAKDOWN_PATTERN,
    NICK_PATTERN,
    NO_ANSWER_SECONDS,
    NO_MAP,
    QUOTE_SECONDS,
    REFUSALS,
    USAGE,
    Action,
    PaidContract,
    SentRequest,
    _faction_name,
    _info,
    _mode_text,
    _send,
    _stalker_news,
    _to_dialog,
    book,
    flavour_line,
    known_map_id,
    my_rules_take,
    resolve_map,
    same_player,
    self_test_allowed,
    sender_id,
)
from pysaic.use_cases.bounty_state import CONTRACT_ID_PATTERN


@inject.autoparams()
def handle_bounty_command(
    params: Optional[str], state: State, config: Config
) -> None:
    words = (params or "").split()
    if not words:
        _info(USAGE)
        return
    match words[0].lower():
        case "confirm" if len(words) == 1:
            _confirm(state)
        case "cancel" if len(words) == 1:
            _drop_request(state)
        case "ready" if len(words) == 1:
            _end_pause(state, config)
        case _ if len(words) == 1:
            _open_dialog(words[0], state, config)
        case _:
            _request_quote(words, state, config)


def _end_pause(state: State, config: Config):
    """I want new squads right away. The answer never depends on the squads
    after me, or it would tell me whether there are any."""
    if not config.bounty_enabled:
        _info(
            "Bounty squads are off: tick Let other players send bounty "
            "squads after me in Options, Players."
        )
        return
    book(state).store.end_pause()
    _info("Your pause is over, you're open for new contracts.")


def give_up_unanswered(state: State):
    """My request got no OFFER or NO in time: the target is off, offline,
    blocked me or was flooded. The dialog says so itself. The same after I
    confirmed: a target that stays silent must not lock me out."""
    bounty_book = book(state)
    request = bounty_book.sent
    if (
        request is None
        or (request.contract_id is not None and not request.confirmed)
        or time.time() - request.sent_at <= NO_ANSWER_SECONDS
    ):
        return
    bounty_book.sent = None
    if request.confirmed:
        _to_dialog(request, "Refused", request.dialog_ask)
        _info(f"No answer from {request.target}, nothing was paid.")
    elif request.dialog_ask is None:
        _info(random.choice(REFUSALS))


def _drop_request(state: State) -> bool:
    """Forget my request, unless it was paid for and waits for ACCEPTED."""
    bounty_book = book(state)
    if bounty_book.sent is not None and bounty_book.sent.confirmed:
        _info("Already confirmed, waiting for the answer.")
        return False
    bounty_book.sent = None
    _info("Bounty dropped.")
    return True


def _resolve_target(target: str, state: State, config: Config):
    """The nick to send a bounty to, or None (and why, in the chat)."""
    target = target.lstrip("@")
    if not state.is_game_running:
        _info("You need to be in game to place a bounty.")
        return None
    if target.lower() == state.nick.lower():
        if self_test_allowed(config):
            return state.nick
        _info("You can't place a bounty on yourself.")
        return None
    if not config.bounty_enabled:
        _info(
            "Only players who can be hunted can send squads: tick Let other "
            "players send bounty squads after me in Options, Players."
        )
        return None
    user = state.chat_users.get(target)
    if user is None or not user.in_game or not NICK_PATTERN.match(user.name):
        _info(f"{target} is not in game.")
        return None
    return user.name


def dialog_maps() -> str:
    """Maps the dialog offers for Specific map: every known map (the
    target's rules decide, Rostok included)."""
    return ",".join(
        location.name
        for location in LocationEnum
        if known_map_id(location.name)
    )


def _open_dialog(target: str, state: State, config: Config):
    target = _resolve_target(target, state, config)
    if target is None:
        return
    line = f"Bounty/Dialog/{target}/{dialog_maps()}"
    if game_controller.send_bounty_line_to_game(line) is False:
        _info("You need to be in game to place a bounty.")


def _parse_mode(word: str):
    """current|next|area:<name> (or map:<name>) -> (mode, map id) or None."""
    lowered = word.lower()
    if lowered.startswith(("area:", "map:")):
        map_id = resolve_map(word.partition(":")[2])
        return (LocationMode.specific_map, map_id) if map_id else None
    try:
        mode = LocationMode(lowered)
    except ValueError:
        return None
    if mode == LocationMode.specific_map:
        return None
    return mode, NO_MAP


def _request_quote(
    words: list[str],
    state: State,
    config: Config,
    dialog_ask: Optional[str] = None,
):
    if not 3 <= len(words) <= 6:
        _info(USAGE)
        return
    target, faction_word, tier = words[0], words[1], words[2]
    faction = FACTION_ALIASES.get(faction_word.lower())
    if faction is None:
        _info(f"Unknown faction: {faction_word}")
        return
    if tier.lower() not in TIERS:
        _info(f"Unknown squad tier: {tier}")
        return
    size = 4
    mode, map_id = LocationMode.current_map, NO_MAP
    follow = False
    for word in words[3:]:
        if word.lower() == "follow":
            follow = True
            continue
        if word.isdigit():
            if not 1 <= int(word) <= MAX_SIZE:
                _info(f"Squad size must be 1-{MAX_SIZE}")
                return
            size = int(word)
            continue
        parsed = _parse_mode(word)
        if parsed is None:
            _info(
                f"Unknown where: {word}. Use current, next or area:<name>, "
                "and follow if they should chase across the Zone."
            )
            return
        mode, map_id = parsed
    target = _resolve_target(target, state, config)
    if target is None:
        return
    bounty_book = book(state)
    if bounty_book.sent is not None and bounty_book.sent.confirmed:
        _info("Already confirmed, waiting for the answer.")
        return
    squad = (faction, tier.lower(), size, follow)
    if target != state.nick and not my_rules_take(squad, state, config):
        _info(
            "You can only send a squad that your own bounty rules would let "
            "come after you, here and now. Try fewer or weaker men, or "
            "ask from another area."
        )
        return
    request = SentRequest(
        request_id=uuid.uuid4().hex[:12],
        target=target,
        faction=faction,
        tier=tier.lower(),
        size=size,
        sent_at=time.time(),
        mode=mode,
        map_id=map_id,
        follow=follow,
        dialog_ask=dialog_ask,
        settings_when_asked=settings_fingerprint(config),
    )
    bounty_book.sent = request
    if dialog_ask is None:
        _info(f"Asking {target} for a price...")
    _send(
        state,
        target,
        Action.quote,
        request.request_id,
        faction,
        request.tier,
        size,
        mode,
        map_id,
        int(follow),
    )


def _confirm(state: State):
    request = book(state).sent
    now = time.time()
    if request is None or request.contract_id is None:
        _info("No bounty price to confirm. Use /bounty <nick> ... first.")
        return
    if request.confirmed:
        _info("Already confirmed, waiting for the answer.")
        return
    if now - (request.offered_at or 0) > QUOTE_SECONDS:
        book(state).sent = None
        _info("That price expired. Ask again with /bounty.")
        return
    if not state.is_game_running:
        _info("You need to be in game to pay a bounty.")
        return
    if not state.money_enough(request.price):
        _info(f"You don't have {request.price:,} RU.")
        return
    request.confirmed = True
    request.sent_at = now
    _send(
        state,
        request.target,
        Action.confirm,
        request.contract_id,
        request.price,
    )


def _from_target(author: IrcUser, request: Optional[SentRequest]) -> bool:
    return (
        request is not None and author.nick.lower() == request.target.lower()
    )


def _sender_offer(author: IrcUser, fields_: list[str], state: State):
    request = book(state).sent
    if len(fields_) != 5 or not _from_target(author, request):
        return
    request_id, contract_id, price_text, breakdown, base_text = fields_
    if (
        request_id != request.request_id
        or request.contract_id is not None
        or not CONTRACT_ID_PATTERN.match(contract_id)
        or not price_text.isdigit()
        or not 0 < int(price_text) <= PRICE_CAP
        or not BREAKDOWN_PATTERN.match(breakdown)
        or not base_text.isdigit()
        or not 0 < int(base_text) <= PRICE_CAP
        or time.time() - request.sent_at > QUOTE_SECONDS
    ):
        return
    request.contract_id = contract_id
    request.price = int(price_text)
    request.breakdown = breakdown
    request.offered_at = time.time()
    if _to_dialog(
        request,
        "Offer",
        request.dialog_ask,
        request.price,
        breakdown,
        int(base_text),
    ):
        return
    _info(
        f"Bounty on {request.target}: {request.size} "
        f"{_faction_name(request.faction)} ({request.tier}), "
        f"{_mode_text(request.mode, request.map_id, request.follow)}, for "
        f"{request.price:,} RU. Type /bounty confirm within "
        f"{QUOTE_SECONDS} s, or /bounty cancel."
    )


def _sender_refused(author: IrcUser, fields_: list[str], state: State):
    bounty_book = book(state)
    request = bounty_book.sent
    if len(fields_) != 1 or not _from_target(author, request):
        return
    if fields_[0] not in (request.request_id, request.contract_id):
        return
    bounty_book.sent = None
    if not _to_dialog(request, "Refused", request.dialog_ask):
        _info(random.choice(REFUSALS))


def _sender_accepted(
    author: IrcUser, fields_: list[str], state: State, config: Config
):
    bounty_book = book(state)
    request = bounty_book.sent
    if len(fields_) != 2 or not _from_target(author, request):
        return
    contract_id, price_text = fields_
    if (
        not request.confirmed
        or contract_id != request.contract_id
        or price_text != str(request.price)
        or contract_id in bounty_book.paid
    ):
        return
    bounty_book.sent = None
    if not state.money_enough(request.price):
        _send(state, request.target, Action.cancel, contract_id)
        _info(f"Bounty cancelled: you don't have {request.price:,} RU.")
        return
    paid = game_controller.remove_money_from_player(
        state.player, request.target, str(request.price)
    )
    if paid is False:
        _send(state, request.target, Action.cancel, contract_id)
        _info("Bounty cancelled: your game can't pay now (AFK or loading).")
        return
    bounty_book.paid[contract_id] = PaidContract(
        target=request.target,
        price=request.price,
        target_user=sender_id(author),
    )
    bounty_book.save_paid()
    # the target sends the squad only once my app says it paid
    _send(state, request.target, Action.paid, contract_id)
    if request.target.lower() != state.nick.lower():
        watch_my_settings(config, request.settings_when_asked)
    _to_dialog(request, "Accepted", request.dialog_ask, request.price)
    _info(f"Contract on {request.target} accepted, {request.price:,} RU paid.")
    if request.target.lower() == state.nick.lower():
        return  # testing on myself: it reads like the target's warning
    if line := flavour_line(request.faction, request.target, request.map_id):
        # story, not a report: one of the hired faction tells it
        actor = f"actor_{request.faction}"
        _stalker_news(actor, random_name_based_on_faction(actor), line)


STATUS_TEXT = {
    "spawned": "the squad is out hunting them",
    "killed": "the squad got them",
    "killed_by_other": "somebody else got them first",
    "wiped": "the squad was wiped out",
    "died_on_the_way": "the squad died on the way",
    "despawned": "the squad gave up",
}


def _sender_status(author: IrcUser, fields_: list[str], state: State):
    paid = book(state).paid.get(fields_[0]) if len(fields_) == 2 else None
    text = STATUS_TEXT.get(fields_[-1])
    if (
        paid is None
        or text is None
        or paid.finished
        or not same_player(author, paid.target, paid.target_user)
    ):
        return
    if fields_[1] == "spawned":
        if paid.spawned:
            return
        paid.spawned = True
    else:  # all others end it
        paid.finished = True
        book(state).save_paid()
    _info(f"Your bounty on {paid.target}: {text}.")


def _sender_refund(author: IrcUser, fields_: list[str], state: State):
    if len(fields_) != 2 or not CONTRACT_ID_PATTERN.match(fields_[0]):
        return
    contract_id, price_text = fields_
    paid = book(state).paid.get(contract_id)
    if paid is not None and not same_player(
        author, paid.target, paid.target_user
    ):
        return
    if paid is None or paid.finished:
        # taken already (or never mine): just stop the target resending
        _send(state, author.nick, Action.refunded, contract_id)
        return
    if price_text != str(paid.price):
        return
    taken = game_controller.add_money_to_user(
        paid.target,
        str(state.player.reputation),
        str(state.player.rank),
        str(paid.price),
    )
    if taken is False:
        return  # my game is away: the target sends it again in a minute
    paid.finished = True
    book(state).save_paid()
    _send(state, author.nick, Action.refunded, contract_id)
    _info(
        f"Your bounty on {paid.target} was called off, "
        f"{paid.price:,} RU refunded."
    )
