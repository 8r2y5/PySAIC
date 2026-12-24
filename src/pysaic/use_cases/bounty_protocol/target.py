"""The target's side: prices, rules, contracts, refunds and the game's
reports about squads on me."""

import asyncio
import logging
import random
import time
import uuid
from typing import Optional

import inject

from pysaic.config import Config
from pysaic.controllers import game as game_controller
from pysaic.crc_strings.use_case import random_name_based_on_faction
from pysaic.entities import IncomingMessage, IncomingQueue, IrcUser
from pysaic.settings import END_OF_ACTOR_CHARACTER, START_OF_ACTOR_CHARACTER
from pysaic.state import State
from pysaic.use_cases.bounty import FACTION_NAMES, TIERS
from pysaic.use_cases.bounty_notes import (
    BountyNoteUseCase,
    BountyPayoutUseCase,
    Order,
)
from pysaic.use_cases.bounty_penalty import punished
from pysaic.use_cases.bounty_price_profiles import active_tables
from pysaic.use_cases.bounty_pricing import (
    DEFAULT_TABLES,
    MAX_SIZE,
    LocationMode,
    PriceTables,
)
from pysaic.use_cases.bounty_protocol.common import (
    GAME_MAX_CONTRACTS,
    MAX_AGE_SECONDS,
    MAX_MIRRORS,
    MAX_QUOTES,
    MIRROR_OK_SECONDS,
    MIRROR_SECONDS,
    NEXT_MAP_PRICE_ID,
    NICK_PATTERN,
    NO_MAP,
    PAY_SECONDS,
    QUOTE_MIN_GAP_SECONDS,
    QUOTE_REPLIES_PER_MINUTE,
    QUOTE_SECONDS,
    REFUND_RETRY_SECONDS,
    REQUEST_ID_PATTERN,
    Action,
    BountyBook,
    PendingMirror,
    Quote,
    QuoteAsk,
    _send,
    _stalker_news,
    book,
    flavour_line,
    known_map_id,
    self_test_allowed,
    sender_id,
    taken_with,
)
from pysaic.use_cases.bounty_protocol.sender import give_up_unanswered
from pysaic.use_cases.bounty_rules import (
    ContractFacts,
    Profile,
    ProfileSettings,
    active_name,
    allowing_entry,
    blocking_entry,
    decide,
    learn_address,
    load_profiles,
    map_rules_for_game,
    penalty_profile,
    save_profiles,
)
from pysaic.use_cases.bounty_state import (
    MAX_PDA_OWNER_LENGTH,
    BountyContract,
    BountyContractStore,
    ContractStatus,
    price_for_target,
)

logger = logging.getLogger(__name__)


def _is_myself(author: IrcUser, state: State) -> bool:
    return author.nick.lower() == state.nick.lower()


def _bounties_on(config: Config, author: IrcUser, state: State) -> bool:
    if _is_myself(author, state):
        return self_test_allowed(config)
    return bool(config.bounty_enabled) or punished(config)


def _tables(config: Config) -> PriceTables:
    """My prices; Default while punished for changing my settings."""
    return DEFAULT_TABLES if punished(config) else active_tables(config)


def hunters_after_me(store: BountyContractStore) -> int:
    """Men in every open contract, whoever sent them. A squad counts in
    full until it's gone: refilling it man by man would never end."""
    return sum(contract.size for contract in store.open_contracts())


def last_squad_ended(store: BountyContractStore) -> float:
    """When the last squad was wiped out or gone (0 if never)."""
    return max(
        (
            contract.updated_at
            for contract in store.all_contracts()
            if contract.status == ContractStatus.finished
        ),
        default=0.0,
    )


def cooldown_until(
    store: BountyContractStore, settings: ProfileSettings
) -> float:
    """Cooldown starts when a contract ends (squad wiped out or gone); the
    rule that would accept the new squad says how long it is. /bounty ready
    ends it early."""
    ended = max(
        (
            contract.updated_at
            for contract in store.all_contracts()
            if contract.status == ContractStatus.finished
            and not contract.pause_over
        ),
        default=0.0,
    )
    if not ended:
        return 0.0
    return ended + settings.cooldown_minutes * 60


def next_squad_due(
    store: BountyContractStore, contract: BountyContract, now: float
) -> bool:
    """One after another: nothing out there, and the contract's gap after
    the last squad has passed (0 seconds = right away)."""
    if any(
        other.status == ContractStatus.active
        for other in store.open_contracts()
    ):
        return False
    return now >= last_squad_ended(store) + contract.next_squad_seconds


def _can_take(
    store: BountyContractStore,
    settings: ProfileSettings,
    size: int,
    now: float,
    self_test: bool = False,
) -> bool:
    # the only limit is how many men are after me, whoever sent them:
    # nicks, saves and users can be changed, so nothing counts per sender
    if not self_test and now < cooldown_until(store, settings):
        return False
    return hunters_after_me(store) + size <= settings.max_hunters


def _profile_for(author: IrcUser, config: Config) -> Optional[Profile]:
    """The profile in use, or None when the asker is blocked in it (by
    nick, IRC user or host) or not on its "Who can attack" list. A
    blocked nick's address is remembered, so a new nick doesn't help.
    I sent a squad and changed my settings since: penalty_profile,
    nobody blocked.
    """
    if punished(config):
        logger.info(
            "Bounty from %s: my settings changed, no protection", author.nick
        )
        return penalty_profile()
    profiles = load_profiles(config)
    name = active_name(config, profiles)
    profile = profiles[name]
    who = (author.nick, author.user or "", author.host or "")
    blocked = blocking_entry(profile, *who)
    allowed = None
    if blocked is None and profile.allowed:
        allowed = allowing_entry(profile, *who)
    learned = (
        learn_address(profile, blocked, *who[1:])
        if blocked is not None
        else allowed is not None
        and learn_address(profile, allowed, *who[1:], allowed=True)
    )
    if learned:
        save_profiles(config, profiles, name)
        save = getattr(config, "save_config", None)
        if callable(save):
            save()
    if blocked is not None:
        logger.info(
            "Bounty from %s refused: blocked (%s)", author.nick, blocked
        )
        return None
    if profile.allowed and allowed is None:
        logger.info("Bounty from %s refused: not on the list", author.nick)
        return None
    return profile


def _parse_quote(fields_: list[str], state: State) -> Optional[QuoteAsk]:
    """QUOTE fields -> what is asked for, or None when they're invalid."""
    if len(fields_) != 7:
        return None
    request_id, faction, tier, size_text, mode_text, map_text = fields_[:6]
    if fields_[6] not in ("0", "1"):
        return None
    follow = fields_[6] == "1"
    if not REQUEST_ID_PATTERN.match(request_id):
        return None
    if not size_text.isdigit() or len(size_text) > 2:
        return None
    try:
        mode = LocationMode(mode_text)
    except ValueError:
        return None
    player = state.player
    if mode == LocationMode.specific_map:
        if not known_map_id(map_text):
            return None
        map_id = price_map = map_text
    elif map_text != NO_MAP:
        return None
    else:
        map_id = price_map = player.location.name
        if mode == LocationMode.next_map:
            price_map = NEXT_MAP_PRICE_ID
    size = int(size_text)
    facts = ContractFacts(
        map_id=None if mode == LocationMode.next_map else map_id,
        squad=tier,
        faction=faction,
        size=size,
        follow=follow,
        my_rank=player.rank,
        my_reputation=player.reputation,
    )
    return QuoteAsk(
        request_id=request_id,
        faction=faction,
        tier=tier,
        size=size,
        mode=mode,
        map_id=map_id,
        price_map=price_map,
        follow=follow,
        facts=facts,
    )


def _price(
    ask: QuoteAsk,
    state: State,
    base_price: int,
    tables: PriceTables,
    already: int,
):
    """The price with the deciding rule's base and my price profile, on
    top of the hunters already after me. None if it can't be offered
    (stale info, unknown faction, squad or map).
    """
    return price_for_target(
        state.bounty_info,
        rank=state.player.rank,
        reputation=state.player.reputation,
        map_id=ask.price_map,
        faction=ask.faction,
        tier=ask.tier,
        size=ask.size,
        mode=ask.mode,
        follow=ask.follow,
        base_price=base_price,
        tables=tables,
        already=already,
    )


def _reply_allowed(bounty_book: BountyBook, now: float) -> bool:
    """At most QUOTE_REPLIES_PER_MINUTE quote answers in all."""
    bounty_book.quote_replies = [
        answered_at
        for answered_at in bounty_book.quote_replies
        if now - answered_at < 60
    ]
    if len(bounty_book.quote_replies) >= QUOTE_REPLIES_PER_MINUTE:
        logger.info("Bounty quote dropped: too many asks this minute")
        return False
    bounty_book.quote_replies.append(now)
    return True


def _target_quote(
    author: IrcUser, fields_: list[str], state: State, config: Config
):
    bounty_book = book(state)
    now = time.time()
    user = sender_id(author)
    # a flood of requests is dropped without an answer
    if now - bounty_book.last_quote_request.get(user, 0) < (
        QUOTE_MIN_GAP_SECONDS
    ):
        logger.info("Bounty quote flood from %s dropped", author.nick)
        return
    # forget old askers: a new IRC user per request can't grow this forever
    for asker, asked_at in list(bounty_book.last_quote_request.items()):
        if now - asked_at >= QUOTE_MIN_GAP_SECONDS:
            del bounty_book.last_quote_request[asker]
    bounty_book.last_quote_request[user] = now
    request_id = fields_[0] if fields_ else ""
    if not REQUEST_ID_PATTERN.match(request_id):
        return
    # no answer at all when it's broken, bounties are off or the asker is
    # blocked or not on "Who can attack": nothing to reply means nothing
    # to flood my chat with, and it looks the same as being offline
    ask = _parse_quote(fields_, state)
    if ask is None or not _bounties_on(config, author, state):
        return
    profile = _profile_for(author, config)
    if profile is None or not _reply_allowed(bounty_book, now):
        return
    if not state.is_game_running:
        _send(state, author.nick, Action.no, request_id)
        return
    settings = decide(profile, ask.facts)
    if settings is None or not _can_take(
        bounty_book.store, settings, ask.size, now, _is_myself(author, state)
    ):
        _send(state, author.nick, Action.no, request_id)
        return
    already = hunters_after_me(bounty_book.store)
    price = _price(ask, state, settings.base_price, _tables(config), already)
    if price is None:
        _send(state, author.nick, Action.no, request_id)
        return
    quote = Quote(
        contract_id=uuid.uuid4().hex[:12],
        sender_nick=author.nick,
        sender_user=user,
        faction=ask.faction,
        tier=ask.tier,
        size=ask.size,
        mode=ask.mode,
        map_id=ask.map_id,
        follow=ask.follow,
        price=price.total,
        facts=ask.facts,
        info_received_at=state.bounty_info.received_at,
        expires_at=now + QUOTE_SECONDS,
        already=already,
    )
    offer = (
        quote.contract_id,
        quote.price,
        ",".join(f"{value:.2f}" for _, value in price.breakdown),
        settings.base_price,
    )
    squad = (ask.faction, ask.tier, ask.size, ask.follow)
    if (
        _is_myself(author, state)
        or bounty_book.mirror_ok.get((user, squad), 0) > now
    ):
        _offer(state, bounty_book, quote, request_id, offer, now)
        return
    _ask_mirror(
        state,
        bounty_book,
        PendingMirror(
            sender_nick=author.nick,
            sender_user=user,
            squad=squad,
            quote=quote,
            offer=offer,
            request_id=request_id,
            expires_at=now + MIRROR_SECONDS,
        ),
        now,
    )


def _offer(
    state: State,
    bounty_book: BountyBook,
    quote: Quote,
    request_id: str,
    offer: tuple,
    now: float,
):
    # a new request replaces the asker's old offer; old offers expire
    for contract_id, old in list(bounty_book.quotes.items()):
        if old.sender_user == quote.sender_user or old.expires_at <= now:
            del bounty_book.quotes[contract_id]
    while len(bounty_book.quotes) >= MAX_QUOTES:
        del bounty_book.quotes[next(iter(bounty_book.quotes))]
    bounty_book.quotes[quote.contract_id] = quote
    _send(state, quote.sender_nick, Action.offer, request_id, *offer)


def _ask_mirror(
    state: State, bounty_book: BountyBook, pending: PendingMirror, now: float
):
    """Hold the offer and ask the sender's app whether it would take the
    same squad from me. No answer in time: the offer is dropped and the
    sender gives up as if nobody answered."""
    for mirror_id, old in list(bounty_book.mirrors.items()):
        if old.sender_user == pending.sender_user or old.expires_at <= now:
            del bounty_book.mirrors[mirror_id]
    while len(bounty_book.mirrors) >= MAX_MIRRORS:
        del bounty_book.mirrors[next(iter(bounty_book.mirrors))]
    mirror_id = uuid.uuid4().hex[:12]
    bounty_book.mirrors[mirror_id] = pending
    faction, tier, size, follow = pending.squad
    _send(
        state,
        pending.sender_nick,
        Action.mirror,
        mirror_id,
        faction,
        tier,
        size,
        int(follow),
    )


def _target_mirrored(author: IrcUser, fields_: list[str], state: State):
    """The sender's app says whether it would take the same squad."""
    bounty_book = book(state)
    now = time.time()
    if len(fields_) != 2 or fields_[1] not in ("0", "1"):
        return
    mirror_id, answer = fields_
    pending = bounty_book.mirrors.get(mirror_id)
    if (
        pending is None
        or author.nick.lower() != pending.sender_nick.lower()
        or sender_id(author) != pending.sender_user
    ):
        return
    del bounty_book.mirrors[mirror_id]
    if pending.expires_at <= now:
        return
    if answer != "1":
        logger.info(
            "Bounty from %s refused: they wouldn't take that squad",
            author.nick,
        )
        _send(state, author.nick, Action.no, pending.request_id)
        return
    for key, until in list(bounty_book.mirror_ok.items()):
        if until <= now:
            del bounty_book.mirror_ok[key]
    if len(bounty_book.mirror_ok) < MAX_MIRRORS:
        bounty_book.mirror_ok[(pending.sender_user, pending.squad)] = (
            now + MIRROR_OK_SECONDS
        )
    info = state.bounty_info
    if info is None or info.received_at != pending.quote.info_received_at:
        # my game reloaded meanwhile: the price may be stale
        _send(state, author.nick, Action.no, pending.request_id)
        return
    _offer(
        state,
        bounty_book,
        pending.quote,
        pending.request_id,
        pending.offer,
        now,
    )


def _parse_mirror(fields_: list[str]) -> Optional[tuple]:
    if len(fields_) != 5:
        return None
    mirror_id, faction, tier, size_text, follow_text = fields_
    if (
        not REQUEST_ID_PATTERN.match(mirror_id)
        or faction not in FACTION_NAMES
        or tier not in TIERS
        or not size_text.isdigit()
        or len(size_text) > 2
        or not 1 <= int(size_text) <= MAX_SIZE
        or follow_text not in ("0", "1")
    ):
        return None
    return mirror_id, faction, tier, int(size_text), follow_text == "1"


def would_take(
    author: IrcUser, squad: tuple, state: State, config: Config
) -> bool:
    """Would my app take this squad from them, here and now? Hunters
    already after me and the pause after a squad don't count: someone
    hunted can hunt back."""
    faction, tier, size, follow = squad
    if not state.is_game_running or not _bounties_on(config, author, state):
        return False
    profile = _profile_for(author, config)
    if profile is None:
        return False
    settings = taken_with(profile, squad, state)
    if settings is None:
        return False
    player = state.player
    price = price_for_target(
        state.bounty_info,
        rank=player.rank,
        reputation=player.reputation,
        map_id=player.location.name,
        faction=faction,
        tier=tier,
        size=size,
        mode=LocationMode.current_map,
        follow=follow,
        base_price=settings.base_price,
        tables=_tables(config),
    )
    return price is not None


def _sender_mirror(
    author: IrcUser, fields_: list[str], state: State, config: Config
):
    """The player I'm asking checks I'd take the same squad. Answered
    only while I'm asking them for that squad, so nobody else can probe
    my rules."""
    request = book(state).sent
    parsed = _parse_mirror(fields_)
    if (
        parsed is None
        or request is None
        or request.contract_id is not None
        or author.nick.lower() != request.target.lower()
    ):
        return
    mirror_id, *squad = parsed
    if tuple(squad) != (
        request.faction,
        request.tier,
        request.size,
        request.follow,
    ):
        return
    answer = would_take(author, tuple(squad), state, config)
    _send(state, author.nick, Action.mirrored, mirror_id, int(answer))


def _target_confirm(
    author: IrcUser, fields_: list[str], state: State, config: Config
):
    if len(fields_) != 2:
        return
    contract_id, price_text = fields_
    bounty_book = book(state)
    quote = bounty_book.quotes.pop(contract_id, None)  # single use
    now = time.time()
    user = sender_id(author)
    if quote is None:
        return
    info = state.bounty_info
    if (
        quote.sender_user != user
        or quote.sender_nick.lower() != author.nick.lower()
        or price_text != str(quote.price)
        or quote.expires_at <= now
        or info is None
        or info.received_at != quote.info_received_at
        # someone else was quicker: this squad costs more now
        or hunters_after_me(bounty_book.store) > quote.already
        or not _bounties_on(config, author, state)
    ):
        _send(state, author.nick, Action.no, contract_id)
        return
    profile = _profile_for(author, config)
    settings = None if profile is None else decide(profile, quote.facts)
    if settings is None or not _can_take(
        bounty_book.store, settings, quote.size, now, _is_myself(author, state)
    ):
        _send(state, author.nick, Action.no, contract_id)
        return
    contract = BountyContract(
        contract_id=quote.contract_id,
        sender_nick=author.nick,
        sender_user=user,
        faction=quote.faction,
        tier=quote.tier,
        size=quote.size,
        mode=quote.mode,
        map_id=quote.map_id,
        follow=quote.follow,
        price=quote.price,
        # locked now: later rule or profile changes don't touch it
        map_rules=map_rules_for_game(profile, quote.facts),
        all_at_once=settings.all_at_once,
        next_squad_seconds=settings.next_squad_seconds,
        ttl_minutes=settings.ttl_minutes,
        wave_size=settings.wave_size,
    )
    if not bounty_book.store.add(contract):
        _send(state, author.nick, Action.no, contract_id)
        return
    # the squad waits for PAID from the sender's app
    _send(state, author.nick, Action.accepted, contract_id, quote.price)


def _target_paid(
    author: IrcUser, fields_: list[str], state: State, config: Config
):
    """The sender's app paid: now the squad can go out."""
    if len(fields_) != 1:
        return
    store = book(state).store
    contract = store.get(fields_[0])
    if (
        contract is None
        or contract.sender_user != sender_id(author)
        or contract.status != ContractStatus.accepted
        or not store.mark_paid(contract.contract_id)
    ):
        return
    dispatch_queued(state, config)


def _target_cancel(
    author: IrcUser, fields_: list[str], state: State, config: Config
):
    """The sender couldn't pay: drop it if the squad isn't out yet."""
    if len(fields_) != 1:
        return
    store = book(state).store
    contract = store.get(fields_[0])
    if (
        contract is None
        or contract.sender_user != sender_id(author)
        or contract.status != ContractStatus.accepted
    ):
        return
    store.set_status(contract.contract_id, ContractStatus.cancelled)
    logger.info("Bounty %s cancelled by its sender", contract.contract_id)


@inject.autoparams()
def dispatch_queued(state: State, config: Config) -> None:
    """Sends accepted contracts to the game (retried while it's away)."""
    store = book(state).store
    now = time.time()
    # each contract keeps how its rule wanted it: with the others at once,
    # or one after another (nothing else out, then a gap)
    waiting = sorted(
        (
            contract
            for contract in store.open_contracts()
            if contract.status == ContractStatus.accepted and contract.paid
        ),
        key=lambda contract: contract.created_at,
    )
    for contract in waiting:
        one_by_one = not contract.all_at_once
        if one_by_one and not next_squad_due(store, contract, now):
            continue
        if _send_spawn(contract, now) is False:
            return
        store.set_status(contract.contract_id, ContractStatus.active)


def _send_spawn(contract: BountyContract, now: float):
    limit = GAME_MAX_CONTRACTS if contract.all_at_once else 1
    age = int(min(max(now - contract.created_at, 0), MAX_AGE_SECONDS))
    line = (
        f"Bounty/Spawn/{contract.contract_id}/{contract.faction}/"
        f"{contract.tier}/{contract.size}/{contract.mode}/"
        f"{contract.map_id}/{age}/{limit}/"
        f"{int(contract.follow)}/{contract.map_rules}/"
        f"{contract.wave_size}"
    )
    if NICK_PATTERN.match(contract.sender_nick):
        line += f"/{contract.sender_nick}"  # for the hunters' PDAs
    return game_controller.send_bounty_line_to_game(line)


def resend_active_contracts(state: State) -> None:
    """After the game (re)connects: an older save may not have a squad that
    is out, and the contract would stay open for good. The game skips the
    ones it still has."""
    now = time.time()
    for contract in list(book(state).store.open_contracts()):
        if contract.status == ContractStatus.active:
            _send_spawn(contract, now)


def _cancel_with_refund(state: State, contract: BountyContract):
    store = book(state).store
    store.set_status(
        contract.contract_id, ContractStatus.cancelled, refund_due=True
    )
    send_due_refunds(state)


def _sender_nick_now(state: State, contract: BountyContract):
    """The nick the sender uses now, found by their IRC user (one per
    PC), or None while they're offline."""
    if contract.sender_nick.lower() == state.nick.lower():
        return state.nick
    for user in list(state.chat_users.values()):
        if user.irc_user is not None and (
            sender_id(user.irc_user) == contract.sender_user
        ):
            return user.name
    if contract.sender_nick in state.chat_users:
        return contract.sender_nick  # not seen talking yet: try the nick
    return None


def _tell_sender(state: State, contract: BountyContract, status: str):
    _send(
        state,
        _sender_nick_now(state, contract) or contract.sender_nick,
        Action.status,
        contract.contract_id,
        status,
    )


# refunds sent at once: apps that never answer REFUNDED can't hold up my chat
MAX_REFUNDS_AT_ONCE = 3


def send_due_refunds(state: State):
    """Refunds go out when the sender is online, and again every minute
    until their app says it got it (REFUNDED)."""
    bounty_book = book(state)
    now = time.time()
    sent_at = bounty_book.refund_sent_at
    sent = 0
    for contract in sorted(
        bounty_book.store.refunds_due(),
        key=lambda contract: sent_at.get(contract.contract_id, 0),
    ):
        if sent == MAX_REFUNDS_AT_ONCE:
            return
        if now - sent_at.get(contract.contract_id, 0) < REFUND_RETRY_SECONDS:
            continue
        nick = _sender_nick_now(state, contract)
        if nick is None:
            continue
        sent += 1
        sent_at[contract.contract_id] = now
        _send(
            state,
            nick,
            Action.refund,
            contract.contract_id,
            contract.price,
        )


def _target_refunded(author: IrcUser, fields_: list[str], state: State):
    """The sender's app got its refund: stop sending it. Only from the
    IRC user who paid, so someone on their old nick can't stop it."""
    if len(fields_) != 1:
        return
    bounty_book = book(state)
    contract = bounty_book.store.get(fields_[0])
    if contract is None or contract.sender_user != sender_id(author):
        return
    bounty_book.store.clear_refund(contract.contract_id)
    bounty_book.refund_sent_at.pop(contract.contract_id, None)


@inject.autoparams()
def handle_game_status(rest: str, state: State, config: Config) -> None:
    """Bounty/<rest> from my game, for contracts on me."""
    action, _, tail = rest.partition("/")
    contract_id = tail.partition("/")[0]
    store = book(state).store
    contract = store.get(contract_id)
    if contract is None:
        return
    if action == "PdaOpened":
        contract.pda_opened = True
        contract.pda_owner = tail.partition("/")[2][:MAX_PDA_OWNER_LENGTH]
        if contract.reward_at:
            # the whole squad is dead: the money is on that PDA
            contract.reward_at = time.time()
        store.save()
        pay_due_rewards(state)
        return
    if not contract.is_open:
        if action == "Despawned":
            # a mod revived me without a load, and the squad has left
            tell_death_news(state)
        if action in ("Spawned", "Alive", "Moved"):
            # refunded or over while the game was away: call it off there
            game_controller.send_bounty_line_to_game(
                f"Bounty/Cancel/{contract_id}"
            )
        return
    match action:
        case "Spawned":
            first_spawn = not contract.spawned
            store.mark_spawned(contract_id)
            first_wave = tail.split("/")[1:2] == ["1"]
            if first_wave:
                # again after each Follow move, naming the new map
                _send_pda_notes(state, contract, moved=not first_spawn)
                _tell_sender(state, contract, "spawned")
        case "Alive":
            # its Spawned is lost when I was AFK: no refund any more
            store.mark_spawned(contract_id)
        case "Near":
            _announce_squad(state, contract)
        case "Wiped" | "DiedOnTheWay" | "Despawned":
            # only a squad I (or my companions) fought pays me its price
            contract.died_on_the_way = action == "DiedOnTheWay"
            if action != "Despawned":
                # not at once: it would tell me that the last one is dead
                contract.reward_at = time.time() + random.uniform(
                    PAYOUT_DELAY_SECONDS[0],
                    PAYOUT_DELAY_SECONDS[1] - SWEEP_SECONDS,
                )
            store.set_status(contract_id, ContractStatus.finished)
            book(state).informants.pop(contract_id, None)
            _tell_sender(
                state,
                contract,
                (
                    "died_on_the_way"
                    if contract.died_on_the_way
                    else action.lower()
                ),
            )
            dispatch_queued(state, config)
        case "Failed":
            _cancel_with_refund(state, contract)
            dispatch_queued(state, config)
        case "Killed":
            # the squad got me: the contract is over, or loading a save made
            # with hunters around would get me killed by them again and
            # again. Now I may learn who paid for it.
            store.set_status(contract_id, ContractStatus.finished)
            _tell_after_load(
                state,
                contract,
                f"They got you. {contract.sender_nick} paid for that squad.",
            )
            book(state).informants.pop(contract_id, None)
            _tell_sender(state, contract, "killed")
        case "KilledByOther":
            # it was out when somebody or something else got me, so it's over
            # as well
            store.set_status(contract_id, ContractStatus.finished)
            _tell_after_load(
                state,
                contract,
                "Someone else got you first. "
                f"{contract.sender_nick} paid for our squad.",
            )
            book(state).informants.pop(contract_id, None)
            _tell_sender(state, contract, "killed_by_other")


def _send_pda_notes(
    state: State, contract: BountyContract, moved: bool = False
):
    """The notes the game puts on the PDAs of squad leaders who die, each
    naming who paid."""
    if not NICK_PATTERN.match(contract.sender_nick):
        return  # the game's own note then
    order = _order(state, contract, moved)
    for note in BountyNoteUseCase(order, FACTION_NAMES).notes():
        game_controller.send_bounty_line_to_game(
            f"Bounty/Note/{contract.contract_id}/{note}"
        )


def _order(
    state: State, contract: BountyContract, moved: bool = False
) -> Order:
    info = state.bounty_info
    standing = info.standings.get(contract.faction) if info else None
    return Order(
        attacker=contract.sender_nick,
        target=state.nick,
        faction=contract.faction,
        target_faction=info.base_faction if info else "stalker",
        relation=standing.name if standing else "neutral",
        tier=contract.tier,
        # a squad that followed me hunts where I am now
        mode="current" if moved else str(contract.mode),
        follow=contract.follow,
        map_id=state.player.location.name,
        size=contract.size,
        price=contract.price,
    )


# who may bring the money: these talk to strangers
PAYER_FACTIONS = [
    faction
    for faction in FACTION_NAMES
    if faction not in ("monolith", "greh", "isg")
]


def pay_due_rewards(state: State) -> None:
    """Wiping out a squad earns its price; the sender paid it at accept. It
    comes a while later from a made-up stalker, with a message that names
    who paid for the squad. Once I opened the leader's PDA it comes from
    that PDA, without a message. When only others killed the squad, there
    is no money, just the message."""
    if state.game_away_since is not None:
        return  # it would miss the message
    store = book(state).store
    now = time.time()
    for contract in store.all_contracts():
        if not contract.reward_at or now < contract.reward_at:
            continue
        actor = f"actor_{random.choice(PAYER_FACTIONS)}"
        author = random_name_based_on_faction(actor)
        if not contract.died_on_the_way:
            owner = contract.pda_owner
            sent = game_controller.add_money_to_user(
                f"{owner}'s PDA" if owner else author,
                str(state.player.reputation),
                str(state.player.rank),
                str(contract.price),
            )
            if sent is False:
                return  # the game can't take it now, try again next sweep
        contract.reward_at = 0.0
        store.save()
        if contract.pda_opened:
            continue
        order = _order(state, contract)
        _stalker_news(
            actor,
            author,
            BountyPayoutUseCase(
                order, FACTION_NAMES, with_money=not contract.died_on_the_way
            ).execute()
            or f"{contract.sender_nick} paid for that squad.",
        )


# News about a squad comes this long after it (from, to), so it doesn't
# help me: that a squad is out after its first hunter got close to me, the
# money and who paid after the last hunter died
ARRIVAL_DELAY_SECONDS = (30, 60)
PAYOUT_DELAY_SECONDS = (90, 180)


def _later(seconds: float, callback, *args):
    """Runs callback after a while on the app's event loop (right away
    when there is none, e.g. in tests)."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        callback(*args)
        return
    loop.call_later(seconds, callback, *args)


def _announce_squad(state: State, contract: BountyContract):
    """Once per squad, also when Follow brings it to another map."""
    if contract.contract_id in book(state).informants:
        return
    _informant(state, contract)
    _later(
        random.uniform(*ARRIVAL_DELAY_SECONDS), _arrival_news, state, contract
    )


def _arrival_news(state: State, contract: BountyContract):
    if not contract.is_open:
        return  # dead or gone already
    line = flavour_line(
        contract.faction, state.nick, state.player.location.name
    )
    if line:
        _squad_news(state, contract, line)


def _informant(state: State, contract: BountyContract) -> str:
    """The made-up stalker of the hired faction who tells about a squad."""
    informants = book(state).informants
    if contract.contract_id not in informants:
        while len(informants) >= MAX_QUOTES:
            del informants[next(iter(informants))]
        informants[contract.contract_id] = random_name_based_on_faction(
            f"actor_{contract.faction}"
        )
    return informants[contract.contract_id]


def _squad_news(state: State, contract: BountyContract, text: str):
    """News about a squad on me, in my game only, like a death report: a
    made-up stalker of the hired faction tells it, never PySAIC itself."""
    _stalker_news(
        f"actor_{contract.faction}", _informant(state, contract), text
    )


def _tell_after_load(state: State, contract: BountyContract, text: str):
    """Nobody has time to read who paid on the death screen, so it's told
    after the save is loaded. Some mods revive the player without a load:
    then it comes when the game says that the squad has left."""
    book(state).death_news.append(
        f"{_informant(state, contract)}{START_OF_ACTOR_CHARACTER}"
        f"actor_{contract.faction}{END_OF_ACTOR_CHARACTER}{text}"
    )


def tell_death_news(state: State):
    """Shown like a death report, in my app and game only: it never goes
    to the network."""
    death_news = book(state).death_news
    while death_news:
        inject.instance(IncomingQueue).put_nowait(
            IncomingMessage(
                author=IrcUser(state.nick),
                target=state.config.server.previous_channel,
                content=death_news.pop(0),
            )
        )


@inject.autoparams()
def expire_contracts(state: State, config: Config) -> None:
    """Paid contracts that never spawned within the TTL are refunded. The
    time starts again whenever a squad ends, so a contract waiting its
    turn in the queue isn't refunded while the squads before it hunt."""
    now = time.time()
    store = book(state).store
    ended = last_squad_ended(store)
    for contract in list(store.open_contracts()):
        if not contract.paid:
            if now - contract.created_at > PAY_SECONDS:
                # the sender's app never said it paid: no squad. If it did
                # pay and PAID was lost, it takes the money back.
                logger.info("Bounty %s never paid", contract.contract_id)
                store.set_status(
                    contract.contract_id,
                    ContractStatus.cancelled,
                    refund_due=True,
                )
            continue
        if contract.follow:
            continue  # Follow never expires
        if now - max(contract.created_at, ended) <= (
            contract.ttl_minutes * 60
        ):
            continue
        if contract.status == ContractStatus.accepted:
            _cancel_with_refund(state, contract)
        elif not contract.spawned:
            # still waiting in the game (Next/Specific map, no spawn point)
            game_controller.send_bounty_line_to_game(
                f"Bounty/Cancel/{contract.contract_id}"
            )
            _cancel_with_refund(state, contract)
    bounty_book = book(state)
    for contract_id, quote in list(bounty_book.quotes.items()):
        if quote.expires_at <= now:
            del bounty_book.quotes[contract_id]


SWEEP_SECONDS = 15


async def bounty_sweep_task():
    """TTL refunds, refunds waiting for their sender, queued contracts."""
    while True:
        await asyncio.sleep(SWEEP_SECONDS)
        try:
            state = inject.instance(State)
            expire_contracts()
            give_up_unanswered(state)
            send_due_refunds(state)
            pay_due_rewards(state)
            dispatch_queued()
        except Exception:
            logger.exception("Bounty sweep failed")
