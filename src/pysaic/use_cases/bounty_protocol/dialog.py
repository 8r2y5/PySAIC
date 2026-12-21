"""Ask/Pay/Close lines from my game's Place Bounty dialog."""

import logging

import inject

from pysaic.config import Config
from pysaic.state import State
from pysaic.use_cases.bounty_pricing import LocationMode
from pysaic.use_cases.bounty_protocol.common import (
    ASK_PATTERN,
    _dialog_refused,
    book,
)
from pysaic.use_cases.bounty_protocol.sender import _confirm, _request_quote

logger = logging.getLogger(__name__)


@inject.autoparams()
def handle_dialog_line(rest: str, state: State, config: Config) -> None:
    """Ask/Pay/Close from my game's Place Bounty dialog."""
    action, _, tail = rest.partition("/")
    fields_ = tail.split("/")
    ask = fields_[0]
    if not ASK_PATTERN.match(ask):
        logger.warning("Bad bounty dialog line: %r", rest)
        return
    request = book(state).sent
    match action:
        case "Ask" if len(fields_) == 8:
            _dialog_ask(fields_, state, config)
        case "Pay" if len(fields_) == 1:
            if request is None or request.dialog_ask != ask:
                _dialog_refused(ask)
                return
            _confirm(state)
            request = book(state).sent
            if request is None or not request.confirmed:
                _dialog_refused(ask)
        case "Close" if len(fields_) == 1:
            if request is not None and request.dialog_ask == ask:
                if not request.confirmed:
                    book(state).sent = None
        case _:
            logger.warning("Bad bounty dialog line: %r", rest)


def _dialog_ask(fields_: list[str], state: State, config: Config):
    ask, nick, faction, tier, size, mode, map_id, follow = fields_
    words = [nick, faction, tier, size]
    match mode:
        case LocationMode.specific_map:
            words.append(f"map:{map_id}")
        case LocationMode.current_map | LocationMode.next_map:
            words.append(str(mode))
        case _:
            _dialog_refused(ask)
            return
    if follow == "1":
        words.append("follow")
    elif follow != "0":
        _dialog_refused(ask)
        return
    _request_quote(words, state, config, dialog_ask=ask)
    request = book(state).sent
    if request is None or request.dialog_ask != ask:
        _dialog_refused(ask)
