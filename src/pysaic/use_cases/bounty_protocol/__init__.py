"""
Bounty squads, phase 3: /bounty between two players.

SAICBOUNTY.<ACTION> <version>/<fields...> CTCPs (PRIVMSG):

  sender -> target  QUOTE    1/<request id>/<faction>/<tier>/<size>/<mode>/<map>/<follow>
                             (<map>: level id for Specific map, else "-";
                              <follow>: 1 = keeps hunting across maps, else 0)
  target -> sender  OFFER    1/<request id>/<contract id>/<price>/<breakdown>/<base>
                             (<breakdown>: the 9 multipliers, "9.00,1.10,...";
                              <base>: the target's base price in RU)
  target -> sender  NO       1/<request id or contract id>
  sender -> target  CONFIRM  1/<contract id>/<price>
  target -> sender  ACCEPTED 1/<contract id>/<price>
  sender -> target  PAID     1/<contract id>        (paid: send the squad)
  sender -> target  CANCEL   1/<contract id>        (sender couldn't pay)
  target -> sender  STATUS   1/<contract id>/<status>
                             (spawned, killed, killed_by_other, wiped,
                              died_on_the_way or despawned)
  target -> sender  REFUND   1/<contract id>/<price>
  sender -> target  REFUNDED 1/<contract id>        (got it, stop resending)
  target -> sender  MIRROR   1/<mirror id>/<faction>/<tier>/<size>/<follow>
  sender -> target  MIRRORED 1/<mirror id>/<1|0>

Mirror check: only players who can be hunted can hunt. Before its first
OFFER for a squad, the target asks the sender's app whether it would take
the same squad from the target, here and now (opt-in, rules, blocked
players, prices; not room or the pause). No yes, no offer. A squad
bigger than the sender's own hunter limit is refused too. The sender's
app answers only while it is asking that target for that squad. After
sending a squad, the sender's own opt-in, rules and prices are watched for
15 minutes: change them and until then the sender takes any squad at the
Default prices, opt-in or not, whatever their rank (bounty_penalty.py).

Payment and refunds are confirmed: the target sends the squad to its game
only after PAID (none within 60 s: no squad, and a REFUND in case PAID got
lost; an app that never paid just answers REFUNDED), and resends a REFUND
every minute, to whatever nick the sender's IRC user has now, until that
IRC user answers REFUNDED. The sender knows the target by its IRC user
too, so a nick change on either side loses nothing.

Zero trust both ways: the TARGET's app prices every contract from its own
game's info and decides everything; the sender only pays (once per contract
id it confirmed, after ACCEPTED) and only takes back a refund it is owed.
Blocked nicks, words and addresses never get here (incoming router).

The in-game Place Bounty dialog talks to this app with game lines:

  app -> game  Bounty/Dialog/<nick>/<map id,map id,...>   (/bounty <nick>)
  game -> app  Bounty/Ask/<ask>/<nick>/<faction>/<tier>/<size>/<mode>/<map>/<follow>
  game -> app  Bounty/Pay/<ask>        game -> app  Bounty/Close/<ask>
  app -> game  Bounty/Offer/<ask>/<price>/<breakdown>/<base>
  app -> game  Bounty/Refused/<ask>
  app -> game  Bounty/Accepted/<ask>/<price>

<ask> numbers the dialog's requests, so a late answer to an older one is
ignored by the game.
"""

import logging

import inject

from pysaic.config import Config
from pysaic.entities import IrcUser
from pysaic.state import State
from pysaic.use_cases.bounty_protocol.common import (
    MAX_CTCP_LENGTH,
    PROTOCOL_VERSION,
    REFUSALS,
    Action,
    BountyBook,
    flavour_line,
    self_test_allowed,
)
from pysaic.use_cases.bounty_protocol.dialog import handle_dialog_line
from pysaic.use_cases.bounty_protocol.sender import (
    _sender_accepted,
    _sender_offer,
    _sender_refund,
    _sender_refused,
    _sender_status,
    handle_bounty_command,
)
from pysaic.use_cases.bounty_protocol.target import (
    _sender_mirror,
    _target_cancel,
    _target_confirm,
    _target_mirrored,
    _target_paid,
    _target_quote,
    _target_refunded,
    bounty_sweep_task,
    dispatch_queued,
    expire_contracts,
    handle_game_status,
    send_due_refunds,
)

__all__ = [
    "REFUSALS",
    "BountyBook",
    "bounty_sweep_task",
    "dispatch_queued",
    "expire_contracts",
    "flavour_line",
    "handle_bounty_command",
    "handle_dialog_line",
    "handle_game_status",
    "handle_incoming_ctcp",
    "self_test_allowed",
    "send_due_refunds",
]

logger = logging.getLogger(__name__)


@inject.autoparams()
def handle_incoming_ctcp(
    author: IrcUser, content: str, state: State, config: Config
) -> None:
    if len(content) > MAX_CTCP_LENGTH:
        logger.warning("Bounty CTCP too long from %s", author.nick)
        return
    verb, _, rest = content.partition(" ")
    try:
        action = Action(verb.partition(".")[2])
    except ValueError:
        logger.warning("Unknown bounty CTCP from %s: %r", author.nick, verb)
        return
    version, _, payload = rest.partition("/")
    if version != PROTOCOL_VERSION:
        logger.warning("Bounty version %r from %s", version, author.nick)
        return
    fields_ = payload.split("/")
    logger.info("Bounty %s from %s: %s", action, author.nick, fields_)
    match action:
        case Action.quote:
            _target_quote(author, fields_, state, config)
        case Action.confirm:
            _target_confirm(author, fields_, state, config)
        case Action.cancel:
            _target_cancel(author, fields_, state, config)
        case Action.offer:
            _sender_offer(author, fields_, state)
        case Action.no:
            _sender_refused(author, fields_, state)
        case Action.accepted:
            _sender_accepted(author, fields_, state, config)
        case Action.mirror:
            _sender_mirror(author, fields_, state, config)
        case Action.mirrored:
            _target_mirrored(author, fields_, state)
        case Action.status:
            _sender_status(author, fields_, state)
        case Action.refund:
            _sender_refund(author, fields_, state)
        case Action.paid:
            _target_paid(author, fields_, state, config)
        case Action.refunded:
            _target_refunded(author, fields_, state)
