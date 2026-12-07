import asyncio
import hashlib
import logging
import math
import secrets
from datetime import datetime, timedelta
from typing import Optional

import inject

from pysaic.controllers.game import (
    add_item_to_inventory,
    send_trade_abort_to_game,
    send_trade_check_failed_to_game,
    send_trade_check_to_game,
    send_trade_item_state_to_game,
    send_trade_notice_to_game,
    send_trade_open_to_game,
    send_trade_partner_accept_to_game,
    send_trade_partner_add_to_game,
    send_trade_partner_del_to_game,
    send_trade_partner_finalize_to_game,
    send_trade_partner_pending_to_game,
    send_trade_reset_accept_to_game,
    send_trade_success_to_game,
)
from pysaic.entities import (
    IncomingEvent,
    IncomingQueue,
    OutgoingCTCP,
    OutgoingQueue,
)
from pysaic.enums import IrcEvents, SAICCTCPEnum, SAICTrade
from pysaic.state import State, TradeItem, TradeSession, TradeStatus

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = "1"
HANDSHAKE_TIMEOUT_SECONDS = 30
# an open trade with no message from either side for this long is cancelled
TRADE_INACTIVITY_TIMEOUT_SECONDS = 10 * 60
TRADE_WATCHDOG_INTERVAL_SECONDS = 30
# sanity limits for values coming from the partner's client
MAX_ITEM_AMOUNT = 100_000
# max length of the data part of one MODIFY message; keeps the whole IRC
# line (prefix + target + CTCP header + data) well under 512 bytes
MODIFY_CHUNK_MAX_CHARS = 300

ALLOWED_TRADE_ERROR_CODES = {
    "user_cancelled",
    "timeout",
    "handshake_timeout",
    "incompatible_item",
    "item_check_failed",
    "inventory_verification_failed",
    "internal_error",
    "trade_aborted",
    "window_closed",
    "connection_lost",
}

SAFE_TRADE_ERROR_MESSAGES = {
    "user_cancelled": "Trade was cancelled by user.",
    "timeout": "Trade timed out.",
    "handshake_timeout": "Handshake timed out.",
    "incompatible_item": "Incompatible item in trade.",
    "item_check_failed": "Item check failed.",
    "inventory_verification_failed": "Inventory verification failed.",
    "internal_error": "Internal trade error occurred.",
    "trade_aborted": "Trade was aborted.",
    "window_closed": "Trade window was closed.",
    "connection_lost": "Connection lost.",
}


def sanitize_trade_error_code(code: str) -> str:
    cleaned = code.strip().lower() if code else ""
    if cleaned in ALLOWED_TRADE_ERROR_CODES:
        return cleaned
    return "trade_aborted"


class TradeUseCase:
    # -------------------------------------------------------------------------
    # Internal Helpers to Eliminate Duplication
    # -------------------------------------------------------------------------

    @staticmethod
    def _send_info(incoming_queue: IncomingQueue, text: str):
        """
        Shows a trade notice in the PySAIC chat and sends it to the game as
        Trade/Notice, so the in-game trade window can show it in its own
        chat (a plain Information line would pop up under the window).
        """
        incoming_queue.put_nowait(
            IncomingEvent.create_information_event(text, target="only_chat")
        )
        send_trade_notice_to_game(text)

    @staticmethod
    def _send_trade_ctcp(
        outgoing_queue: OutgoingQueue,
        target: str,
        action: SAICTrade,
        session_id: str,
        *payload_parts: object,
        send_as: IrcEvents = IrcEvents.PRIVMSG,
        on_sent=None,
    ):
        """Constructs and queues a standardized SAICTRADE CTCP message."""
        suffix = (
            ("/" + "/".join(str(p) for p in payload_parts))
            if payload_parts
            else ""
        )
        action_name = (
            action.name if isinstance(action, SAICTrade) else str(action)
        )
        action_str = getattr(SAICCTCPEnum.SAICTrade, action_name, action_name)
        content = f"{action_str} {PROTOCOL_VERSION}/{session_id}{suffix}"
        logger.info(
            "Sending trade CTCP to %s (%s): %s",
            target,
            send_as.value if hasattr(send_as, "value") else send_as,
            content,
        )
        outgoing_queue.put_nowait(
            OutgoingCTCP(
                target=target,
                content=content,
                send_as=send_as,
                on_sent=on_sent,
            )
        )

    @staticmethod
    def _serialize_item_details(item: TradeItem) -> tuple[str, str, str]:
        """Serializes parts, upgrades, and attachments into game pipe-delimited format."""
        parts_string = (
            "|".join(
                f"{sec}:{cond}:{int(float(cond) * 1000)}"
                for sec, cond in item.parts.items()
            )
            if item.parts
            else "none"
        )
        upgrades_string = (
            "|".join(f"{upg}:1000" for upg in item.upgrades)
            if item.upgrades
            else "none"
        )
        attachments_string = (
            "|".join(
                f"{att_type}:{sec}:1000"
                for att_type, sec in item.attachments.items()
            )
            if item.attachments
            else "none"
        )
        return parts_string, upgrades_string, attachments_string

    @staticmethod
    def _parse_amount(value) -> Optional[int]:
        try:
            amount = int(value)
        except (TypeError, ValueError):
            return None
        if 1 <= amount <= MAX_ITEM_AMOUNT:
            return amount
        return None

    @staticmethod
    def _parse_condition(value) -> Optional[float]:
        try:
            condition = float(value)
        except (TypeError, ValueError):
            return None
        if math.isfinite(condition) and 0.0 <= condition <= 1.0:
            return condition
        return None

    @staticmethod
    def _parse_part_condition(value) -> Optional[float]:
        """Part conditions come from the game as 0-100, not 0-1."""
        try:
            condition = float(value)
        except (TypeError, ValueError):
            return None
        if math.isfinite(condition) and 0.0 <= condition <= 100.0:
            return condition
        return None

    @staticmethod
    def _touch(session: TradeSession):
        session.last_activity = datetime.now()

    @staticmethod
    def _visible_my_items(session: TradeSession) -> dict[str, TradeItem]:
        """My items the partner has been told about (CHECK answered)."""
        return {
            ref_id: item
            for ref_id, item in session.my_items.items()
            if ref_id not in session.awaiting_partner_check
        }

    @classmethod
    def _offer_hash(cls, session: TradeSession) -> str:
        """
        Fingerprint of the whole deal as both sides should see it. Sent with
        ACCEPT and COMMIT, so an accept/commit that was made for an older
        version of the offer (crossed with an add/remove) is never applied.
        """

        def canonical(items: dict[str, TradeItem]):
            return sorted(
                (
                    item.ref_id,
                    item.item_id,
                    int(item.amount),
                    repr(float(item.condition)),
                    tuple(
                        sorted(
                            (sec, repr(float(cond)))
                            for sec, cond in item.parts.items()
                        )
                    ),
                    tuple(item.upgrades),
                    tuple(sorted(item.attachments.items())),
                )
                for item in items.values()
            )

        mine = canonical(cls._visible_my_items(session))
        theirs = canonical(session.partner_items)
        initiator, responder = (
            (mine, theirs) if session.is_initiator else (theirs, mine)
        )
        digest = hashlib.sha1(
            repr((session.session_id, initiator, responder)).encode()
        )
        return digest.hexdigest()[:8].upper()

    @staticmethod
    def _offer_in_flight(session: TradeSession) -> bool:
        """True while some item is still being checked or streamed."""
        return bool(
            session.partial_partner_items
            or session.awaiting_detail_check
            or session.awaiting_partner_check
        )

    @classmethod
    def _reject_stale_acceptance(
        cls,
        session: TradeSession,
        outgoing_queue: OutgoingQueue,
        incoming_queue: Optional[IncomingQueue],
        what: str,
    ):
        """
        Partner accepted/committed a different version of the offer than we
        have. Reset both sides (UNLOCK) so both players accept again.
        """
        logger.warning(
            "Ignoring %s for trade %s: offer changed meanwhile",
            what,
            session.session_id,
        )
        cls._reset_acceptance(session)
        cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.UNLOCK,
            session.session_id,
        )
        if incoming_queue is not None:
            cls._send_info(
                incoming_queue,
                "The offer changed while accepting. Both players need to accept again.",
            )

    @staticmethod
    def _reset_acceptance(session: TradeSession, notify_game: bool = True):
        """Resets offer acceptance flags for both parties when offer contents change."""
        session.my_accepted = False
        session.partner_accepted = False
        session.my_finalized = False
        session.partner_finalized = False
        session.status = TradeStatus.ACTIVE
        if notify_game:
            send_trade_reset_accept_to_game(session.session_id)

    @classmethod
    def _start_active_session(
        cls,
        state: State,
        session_id: str,
        partner: str,
        is_initiator: bool,
        incoming_queue: IncomingQueue,
    ):
        """Initializes a new active trade session and alerts the game client."""
        state.trade = TradeSession(
            session_id=session_id,
            partner_nick=partner,
            is_initiator=is_initiator,
            status=TradeStatus.ACTIVE,
            created_at=datetime.now(),
        )
        # Only one trade at a time: other outgoing requests are void now, so a
        # late ACCEPT_REQ for them gets a CANCEL instead of replacing this one.
        state.pending_outgoing_trades.clear()
        send_trade_open_to_game(session_id, partner)
        cls._send_info(
            incoming_queue, f"Trade session started with {partner}."
        )
        try:
            asyncio.get_running_loop().create_task(
                cls._watch_inactivity(session_id),
                name=f"trade_watchdog_{session_id}",
            )
        except RuntimeError:
            # no running loop (unit tests)
            pass

    @classmethod
    @inject.autoparams()
    async def _watch_inactivity(cls, session_id: str, state: State):
        while True:
            await asyncio.sleep(TRADE_WATCHDOG_INTERVAL_SECONDS)
            session = state.trade
            if session is None or session.session_id != session_id:
                return
            idle = (datetime.now() - session.last_activity).total_seconds()
            if idle >= TRADE_INACTIVITY_TIMEOUT_SECONDS:
                logger.info("Trade %s timed out after %ds", session_id, idle)
                cls.abort_trade(reason="timeout")
                return

    @staticmethod
    def _get_active_session_payload(
        state: State, payload: str, min_fields: int = 1
    ) -> tuple[Optional[TradeSession], list[str]]:
        """Validates that a trade session is active and matches the incoming socket payload session_id."""
        session = state.trade
        if not session:
            return None, []
        fields = payload.strip().split("/")
        if len(fields) < min_fields or session.session_id != fields[0]:
            return None, []
        return session, fields

    @staticmethod
    def _parse_game_item_components(
        fields: list[str],
    ) -> tuple[dict[str, float], list[str], dict[str, str]]:
        """Parses optional parts, upgrades, and attachments arrays from socket fields."""
        parts = {}
        if len(fields) > 6 and fields[6] != "none":
            for part in fields[6].split("|"):
                if ":" in part:
                    sec, cond = part.split(":")[:2]
                    parts[sec] = float(cond)

        upgrades = []
        if len(fields) > 7 and fields[7] != "none":
            for upg in fields[7].split("|"):
                sec = upg.split(":")[0]
                if sec:
                    upgrades.append(sec)

        attachments = {}
        if len(fields) > 8 and fields[8] != "none":
            for att in fields[8].split("|"):
                if ":" in att:
                    att_type, sec = att.split(":")[:2]
                    attachments[att_type] = sec

        return parts, upgrades, attachments

    @staticmethod
    def _is_valid_session(state: State, author: str, session_id: str) -> bool:
        if (
            state.trade is None
            or state.trade.partner_nick.lower() != author.lower()
            or state.trade.session_id != session_id
        ):
            logger.debug(
                "Trade message discarded: mismatch or no active trade. Author: %s, session: %s",
                author,
                session_id,
            )
            return False
        return True

    # -------------------------------------------------------------------------
    # Core Handshake & Lifecycle Use Cases
    # -------------------------------------------------------------------------

    @classmethod
    @inject.autoparams()
    def initiate_trade(
        cls,
        target: str,
        state: State,
        incoming_queue: IncomingQueue,
        outgoing_queue: OutgoingQueue,
    ) -> bool:
        """
        Handles user executing /trade <target>.
        Validates readiness, matches mutual requests, or registers an outgoing request.
        """
        logger.info(
            "initiate_trade called: target=%r, state.nick=%r, is_game_running=%s",
            target,
            state.nick,
            state.is_game_running,
        )

        if not state.is_game_running:
            logger.warning("initiate_trade: game is not running")
            cls._send_info(incoming_queue, "You need to be in game to trade.")
            return False

        if target.startswith("@"):
            target = target[1:]

        if target.lower() == state.nick.lower():
            logger.warning(
                "initiate_trade: cannot trade with self (%r)", target
            )
            cls._send_info(incoming_queue, "You cannot trade with yourself.")
            return False

        if state.trade is not None:
            logger.warning(
                "initiate_trade: already in trade session with %s",
                state.trade.partner_nick,
            )
            cls._send_info(
                incoming_queue,
                f"You are already in a trade session with {state.trade.partner_nick!r}. "
                "Type '/trade cancel' to abort.",
            )
            return False

        state.clean_expired_trades()

        # Check if partner already sent us a request (case-insensitive lookup)
        matching_partner = next(
            (
                k
                for k in state.pending_incoming_trades
                if k.lower() == target.lower()
            ),
            None,
        )
        if matching_partner:
            session_id, _ = state.pending_incoming_trades.pop(matching_partner)
            logger.info(
                "Matched pending incoming trade request from %s (session %s). Accepting handshake!",
                matching_partner,
                session_id,
            )
            cls._start_active_session(
                state, session_id, matching_partner, False, incoming_queue
            )
            cls._send_trade_ctcp(
                outgoing_queue,
                matching_partner,
                SAICTrade.ACCEPT_REQ,
                session_id,
                send_as=IrcEvents.PRIVMSG,
            )
            return True

        # Player is initiating a new trade: validate target in chat_users (case-insensitive)
        target_user = state.chat_users.get(target)
        if not target_user:
            matching_nick = next(
                (k for k in state.chat_users if k.lower() == target.lower()),
                None,
            )
            if matching_nick:
                target = matching_nick
                target_user = state.chat_users[target]

        if not target_user:
            logger.warning(
                "initiate_trade: target %r not in chat_users (available: %s)",
                target,
                list(state.chat_users.keys())[:10],
            )
            cls._send_info(incoming_queue, f"{target!r} is not in the chat.")
            return False

        if not target_user.in_game:
            logger.warning("initiate_trade: target %r is not in game", target)
            cls._send_info(incoming_queue, f"{target!r} is not in game.")
            return False

        # Check if we already have an active outgoing request to target (case-insensitive)
        matching_outgoing = next(
            (
                k
                for k in state.pending_outgoing_trades
                if k.lower() == target.lower()
            ),
            None,
        )
        if matching_outgoing:
            logger.info("Trade request to %s is already pending.", target)
            cls._send_info(
                incoming_queue,
                f"Trade request to {target} is already pending. Waiting for response...",
            )
            return True

        # Generate unique 4-character hex session ID and record outgoing request
        session_id = secrets.token_hex(2).upper()
        expires_at = datetime.now() + timedelta(
            seconds=HANDSHAKE_TIMEOUT_SECONDS
        )
        state.pending_outgoing_trades[target] = (session_id, expires_at)
        logger.info(
            "Registered outgoing trade request to %s (session %s)",
            target,
            session_id,
        )

        cls._send_trade_ctcp(
            outgoing_queue,
            target,
            SAICTrade.REQ,
            session_id,
            send_as=IrcEvents.PRIVMSG,
        )
        cls._send_info(
            incoming_queue,
            f"Trade request sent to {target}. Waiting for {target} to type /trade {state.nick} ({HANDSHAKE_TIMEOUT_SECONDS}s timeout)...",
        )

        try:
            loop = asyncio.get_running_loop()
            loop.create_task(
                cls._schedule_handshake_timeout(target, session_id)
            )
        except RuntimeError:
            pass
        return True

    @classmethod
    @inject.autoparams()
    async def _schedule_handshake_timeout(
        cls,
        target: str,
        session_id: str,
        state: State,
        incoming_queue: IncomingQueue,
    ):
        await asyncio.sleep(HANDSHAKE_TIMEOUT_SECONDS)
        if target in state.pending_outgoing_trades:
            stored_session, _ = state.pending_outgoing_trades[target]
            if stored_session == session_id:
                state.pending_outgoing_trades.pop(target, None)
                logger.debug("Trade request with %s expired.", target)
                cls._send_info(
                    incoming_queue, f"Trade request with {target} expired."
                )

    @classmethod
    @inject.autoparams()
    def cancel_active_trade(
        cls,
        reason: str,
        state: State,
        incoming_queue: IncomingQueue,
        outgoing_queue: OutgoingQueue,
    ):
        """Cancels active trade session or clears pending requests."""
        state.pending_incoming_trades.clear()
        state.pending_outgoing_trades.clear()

        if not cls.abort_trade(
            reason=reason,
            state=state,
            incoming_queue=incoming_queue,
            outgoing_queue=outgoing_queue,
        ):
            cls._send_info(
                incoming_queue, "No active trade session to cancel."
            )

    @classmethod
    # only these: autoparams() would also try to inject notify_partner (bool)
    @inject.autoparams("state", "incoming_queue", "outgoing_queue")
    def abort_trade(
        cls,
        reason: str,
        state: State,
        incoming_queue: IncomingQueue,
        outgoing_queue: OutgoingQueue,
        notify_partner: bool = True,
    ) -> bool:
        """
        Ends the active trade (if any): tells the partner, closes the game
        window and informs the user. Returns False when there was no trade.
        """
        session = state.trade
        if not session:
            return False

        clean_reason = sanitize_trade_error_code(reason)
        if notify_partner:
            cls._send_trade_ctcp(
                outgoing_queue,
                session.partner_nick,
                SAICTrade.CANCEL,
                session.session_id,
                clean_reason,
            )
        send_trade_abort_to_game(session.session_id, clean_reason)
        display_msg = SAFE_TRADE_ERROR_MESSAGES.get(
            clean_reason, "Trade aborted."
        )
        cls._send_info(
            incoming_queue,
            f"Trade with {session.partner_nick} aborted: {display_msg}",
        )
        state.trade = None
        return True

    # -------------------------------------------------------------------------
    # IRC / app lifecycle hooks
    # -------------------------------------------------------------------------

    @classmethod
    @inject.autoparams()
    def handle_user_left(cls, nick: str, state: State):
        """Someone parted/quit: forget their requests, end our trade with them."""
        lowered = nick.lower()
        for pending in (
            state.pending_incoming_trades,
            state.pending_outgoing_trades,
        ):
            for key in [k for k in pending if k.lower() == lowered]:
                pending.pop(key, None)

        if state.trade and state.trade.partner_nick.lower() == lowered:
            logger.info("Trade partner %s left, cancelling trade", nick)
            cls.abort_trade(reason="connection_lost", state=state)

    @staticmethod
    @inject.autoparams()
    def handle_user_renamed(old_nick: str, new_nick: str, state: State):
        """Keep the trade (and pending requests) bound to the renamed user."""
        lowered = old_nick.lower()
        for pending in (
            state.pending_incoming_trades,
            state.pending_outgoing_trades,
        ):
            for key in [k for k in pending if k.lower() == lowered]:
                pending[new_nick] = pending.pop(key)

        if state.trade and state.trade.partner_nick.lower() == lowered:
            logger.info("Trade partner renamed %s -> %s", old_nick, new_nick)
            state.trade.partner_nick = new_nick

    @classmethod
    @inject.autoparams()
    def handle_lost_server_connection(cls, state: State):
        """We lost IRC: nothing can reach the partner, end the trade locally."""
        state.pending_incoming_trades.clear()
        state.pending_outgoing_trades.clear()
        cls.abort_trade(
            reason="connection_lost", state=state, notify_partner=False
        )

    @classmethod
    @inject.autoparams()
    def deliver_pending_items(cls, state: State):
        """
        Retry spawning items from a finished trade that could not be sent to
        the game at the time (game socket closed / reconnecting).
        """
        if not state.pending_trade_deliveries:
            return
        still_pending = []
        for delivery in state.pending_trade_deliveries:
            if not add_item_to_inventory(**delivery):
                still_pending.append(delivery)
        delivered = len(state.pending_trade_deliveries) - len(still_pending)
        state.pending_trade_deliveries = still_pending
        if delivered:
            logger.info("Delivered %d pending traded item(s)", delivered)

    # -------------------------------------------------------------------------
    # Incoming CTCP Routing (Partner -> PySAIC)
    # -------------------------------------------------------------------------

    @classmethod
    @inject.autoparams()
    def handle_incoming_ctcp(
        cls,
        author: str,
        content: str,
        state: State,
        incoming_queue: IncomingQueue,
        outgoing_queue: OutgoingQueue,
    ):
        """
        Parses and handles incoming SAICTRADE CTCP messages:
        Format: SAICTRADE.<ACTION> <version>/<session_id>/<payload>
        """
        try:
            verb, rest = content.split(" ", 1)
        except ValueError:
            logger.warning("Malformed trade CTCP: %r", content)
            return

        action = verb.split(".", 1)[-1]
        try:
            parts = rest.split("/")
            version = parts[0]
            session_id = parts[1]
            payload = parts[2:]
        except Exception:
            logger.exception("Failed to parse trade CTCP parameters: %r", rest)
            return

        if version != PROTOCOL_VERSION:
            logger.warning(
                "Unsupported trade protocol version %r from %s",
                version,
                author,
            )
            return

        state.clean_expired_trades()

        # Session-bound actions require an active session matching author and session_id
        if action not in (
            SAICTrade.REQ,
            SAICTrade.ACCEPT_REQ,
        ):
            if not cls._is_valid_session(state, author, session_id):
                return
            cls._touch(state.trade)

        logger.info(
            "handle_incoming_ctcp: action=%s, author=%s, session_id=%s, payload=%s",
            action,
            author,
            session_id,
            payload,
        )

        match action:
            case SAICTrade.REQ:
                cls._handle_req(author, session_id, state, incoming_queue)
            case SAICTrade.ACCEPT_REQ:
                cls._handle_accept_req(
                    author, session_id, state, incoming_queue, outgoing_queue
                )
            case SAICTrade.CHECK:
                cls._handle_check(session_id, payload)
            case SAICTrade.CHECK_RESP:
                cls._handle_check_resp(
                    payload, state, incoming_queue, outgoing_queue
                )
            case SAICTrade.ADD:
                cls._handle_add(session_id, payload, state, outgoing_queue)
            case SAICTrade.ADDCOMPLEX:
                cls._handle_addcomplex(
                    session_id, payload, state, outgoing_queue
                )
            case SAICTrade.MODIFY:
                cls._handle_modify(payload, state, outgoing_queue)
            case SAICTrade.ITEMDONE:
                cls._handle_itemdone(payload, state)
            case SAICTrade.DEL:
                cls._handle_del(session_id, payload, state)
            case SAICTrade.ACCEPT:
                cls._handle_accept(
                    session_id, payload, state, incoming_queue, outgoing_queue
                )
            case SAICTrade.UNLOCK:
                cls._handle_unlock(session_id, state, incoming_queue)
            case SAICTrade.COMMIT:
                cls._handle_commit(
                    session_id, payload, state, incoming_queue, outgoing_queue
                )
            case SAICTrade.CANCEL:
                cls._handle_cancel(
                    author, session_id, payload, state, incoming_queue
                )
            case _:
                logger.warning("Unknown trade action: %r", action)

    @classmethod
    def _handle_req(
        cls,
        author: str,
        session_id: str,
        state: State,
        incoming_queue: IncomingQueue,
    ):
        """REQ: someone wants to trade with us."""
        logger.info(
            "Received trade request (REQ) from %s (session %s)",
            author,
            session_id,
        )
        # One notice per request: a sender who repeats the request
        # while it is still pending must not spam popups.
        already_pending = any(
            pending_nick.lower() == author.lower()
            for pending_nick in state.pending_incoming_trades
        )
        state.pending_incoming_trades[author] = (
            session_id,
            datetime.now() + timedelta(seconds=HANDSHAKE_TIMEOUT_SECONDS),
        )
        logger.info(
            "Recorded pending incoming trade from %s (session %s). Total pending incoming: %s",
            author,
            session_id,
            list(state.pending_incoming_trades.keys()),
        )
        if not already_pending:
            cls._send_info(
                incoming_queue,
                f"{author} wants to trade with you. Type /trade "
                f"{author} within {HANDSHAKE_TIMEOUT_SECONDS} seconds "
                "to accept.",
            )

    @classmethod
    def _handle_accept_req(
        cls,
        author: str,
        session_id: str,
        state: State,
        incoming_queue: IncomingQueue,
        outgoing_queue: OutgoingQueue,
    ):
        """ACCEPT_REQ: the partner accepted our REQ."""
        logger.info(
            "Received ACCEPT_REQ from %s (session %s). Pending outgoing: %s",
            author,
            session_id,
            list(state.pending_outgoing_trades.keys()),
        )
        if state.trade is not None and state.trade.session_id == session_id:
            logger.info("Duplicate ACCEPT_REQ for %s", session_id)
            return

        matching_target = next(
            (
                pending_nick
                for pending_nick in state.pending_outgoing_trades
                if pending_nick.lower() == author.lower()
            ),
            None,
        )
        stored_session = (
            state.pending_outgoing_trades[matching_target][0]
            if matching_target
            else None
        )
        if state.trade is None and stored_session == session_id:
            state.pending_outgoing_trades.pop(matching_target)
            logger.info(
                "ACCEPT_REQ matched session %s for %s! Starting active session.",
                session_id,
                matching_target,
            )
            cls._start_active_session(
                state,
                session_id,
                matching_target,
                True,
                incoming_queue,
            )
        else:
            # The partner already opened a trade window for this
            # session; tell them it won't happen (we're busy, the
            # request expired, or it was never ours).
            logger.warning(
                "Rejecting ACCEPT_REQ from %s (session %s): busy=%s, pending=%s",
                author,
                session_id,
                state.trade is not None,
                list(state.pending_outgoing_trades.keys()),
            )
            cls._send_trade_ctcp(
                outgoing_queue,
                author,
                SAICTrade.CANCEL,
                session_id,
                "trade_aborted",
            )

    @staticmethod
    def _handle_check(session_id: str, payload: list[str]):
        """CHECK: ask our game whether the partner's item section exists."""
        if len(payload) < 2:
            return
        ref_id, item_id = payload[0], payload[1]
        # payload[4] (optional): attachment sections; older
        # clients don't send it, so default to "none".
        extra_sections = payload[4] if len(payload) > 4 else "none"
        send_trade_check_to_game(session_id, ref_id, item_id, extra_sections)
        # every item (simple or complex) starts with CHECK, so
        # show it as "receiving" until PartnerAdd arrives
        if len(payload) >= 4:
            send_trade_partner_pending_to_game(
                session_id, ref_id, item_id, payload[2], payload[3]
            )

    @classmethod
    def _handle_check_resp(
        cls,
        payload: list[str],
        state: State,
        incoming_queue: IncomingQueue,
        outgoing_queue: OutgoingQueue,
    ):
        """CHECK_RESP: partner's game answered the CHECK for my item."""
        if len(payload) < 2:
            return
        ref_id, status = payload[0], payload[1]
        cls._handle_check_response(
            ref_id, status, state, outgoing_queue, incoming_queue
        )

    @classmethod
    def _handle_add(
        cls,
        session_id: str,
        payload: list[str],
        state: State,
        outgoing_queue: OutgoingQueue,
    ):
        """ADD: a simple partner item, shown right away."""
        if len(payload) < 4:
            return
        ref_id, item_id, amount, condition = payload[:4]
        item = cls._make_partner_item(ref_id, item_id, amount, condition)
        if item is None:
            cls._reject_partner_item(state, outgoing_queue, ref_id)
            return
        state.trade.partner_items[ref_id] = item
        cls._reset_acceptance(state.trade)
        send_trade_partner_add_to_game(
            session_id=session_id,
            ref_id=ref_id,
            item_id=item_id,
            amount=amount,
            condition=condition,
        )

    @classmethod
    def _handle_addcomplex(
        cls,
        session_id: str,
        payload: list[str],
        state: State,
        outgoing_queue: OutgoingQueue,
    ):
        """ADDCOMPLEX: start of a streamed item (MODIFYs, then ITEMDONE)."""
        if len(payload) < 4:
            return
        ref_id, item_id, amount, condition = payload[:4]
        item = cls._make_partner_item(ref_id, item_id, amount, condition)
        if item is None:
            cls._reject_partner_item(state, outgoing_queue, ref_id)
            return
        state.trade.partial_partner_items[ref_id] = item
        # the offer will change once it's done
        cls._reset_acceptance(state.trade)
        # show it as "receiving" until ITEMDONE + detail check
        send_trade_partner_pending_to_game(
            session_id, ref_id, item_id, amount, condition
        )

    @classmethod
    def _handle_modify(
        cls,
        payload: list[str],
        state: State,
        outgoing_queue: OutgoingQueue,
    ):
        """MODIFY: one chunk of parts/upgrades/attachments of a streamed item."""
        if len(payload) < 3:
            return
        ref_id, mod_type, data = payload[0], payload[1], payload[2]
        if not cls._handle_streamed_modify(ref_id, mod_type, data, state):
            cls._reject_partner_item(state, outgoing_queue, ref_id)

    @classmethod
    def _handle_itemdone(cls, payload: list[str], state: State):
        """ITEMDONE: a streamed item is complete; verify its sections."""
        if len(payload) < 1:
            return
        cls._request_detail_check(payload[0], state)

    @classmethod
    def _handle_del(cls, session_id: str, payload: list[str], state: State):
        """DEL: the partner took an item out of their offer."""
        if len(payload) < 1:
            return
        ref_id = payload[0]
        state.trade.partner_items.pop(ref_id, None)
        state.trade.partial_partner_items.pop(ref_id, None)
        state.trade.awaiting_detail_check.discard(ref_id)
        cls._reset_acceptance(state.trade)
        send_trade_partner_del_to_game(session_id, ref_id)

    @classmethod
    def _handle_accept(
        cls,
        session_id: str,
        payload: list[str],
        state: State,
        incoming_queue: IncomingQueue,
        outgoing_queue: OutgoingQueue,
    ):
        """ACCEPT <offer hash>: the partner accepted the offer they see."""
        session = state.trade
        their_hash = payload[0] if payload else ""
        if cls._offer_in_flight(session) or their_hash != (
            cls._offer_hash(session)
        ):
            cls._reject_stale_acceptance(
                session, outgoing_queue, incoming_queue, "ACCEPT"
            )
            return
        session.partner_accepted = True
        send_trade_partner_accept_to_game(session_id)
        cls._check_both_accepted(state)

    @classmethod
    def _handle_unlock(
        cls, session_id: str, state: State, incoming_queue: IncomingQueue
    ):
        """UNLOCK: partner saw a different offer than the one we accepted."""
        logger.info("Partner reset acceptance of %s", session_id)
        cls._reset_acceptance(state.trade)
        cls._send_info(
            incoming_queue,
            "The offer changed. Both players need to accept again.",
        )

    @classmethod
    def _handle_commit(
        cls,
        session_id: str,
        payload: list[str],
        state: State,
        incoming_queue: IncomingQueue,
        outgoing_queue: OutgoingQueue,
    ):
        """COMMIT <offer hash>: the partner finalized the trade."""
        session = state.trade
        their_hash = payload[0] if payload else ""
        if (
            not (session.my_accepted and session.partner_accepted)
            or cls._offer_in_flight(session)
            or their_hash != cls._offer_hash(session)
        ):
            cls._reject_stale_acceptance(
                session, outgoing_queue, incoming_queue, "COMMIT"
            )
            return
        session.partner_finalized = True
        logger.info("Partner finalized trade session %s", session_id)
        send_trade_partner_finalize_to_game(session_id)
        if session.my_finalized:
            cls._execute_trade_swap(state, incoming_queue)
        else:
            logger.info(
                "Partner finalized trade session %s; waiting for local finalization.",
                session_id,
            )

    @classmethod
    def _handle_cancel(
        cls,
        author: str,
        session_id: str,
        payload: list[str],
        state: State,
        incoming_queue: IncomingQueue,
    ):
        """CANCEL <reason>: the partner ended the trade."""
        raw_reason = payload[0] if payload else "user_cancelled"
        clean_reason = sanitize_trade_error_code(raw_reason)
        # session validity (incl. author == partner) checked in
        # handle_incoming_ctcp
        if state.trade and state.trade.session_id == session_id:
            send_trade_abort_to_game(session_id, clean_reason)
            display_msg = SAFE_TRADE_ERROR_MESSAGES.get(
                clean_reason, "Trade aborted."
            )
            cls._send_info(
                incoming_queue,
                f"Trade aborted by {author}: {display_msg}",
            )
            state.trade = None

    @classmethod
    def _handle_check_response(
        cls,
        ref_id: str,
        status: str,
        state: State,
        outgoing_queue: OutgoingQueue,
        incoming_queue: IncomingQueue,
    ):
        session = state.trade
        if not session or ref_id not in session.my_items:
            return

        session.awaiting_partner_check.discard(ref_id)
        item = session.my_items[ref_id]
        if status != "1":
            logger.warning(
                "Target player does not have item section %r", item.item_id
            )
            session.my_items.pop(ref_id, None)
            send_trade_check_failed_to_game(
                session.session_id, ref_id, item.item_id
            )
            cls._send_info(
                incoming_queue,
                f"Target player's game does not recognize item: {item.item_id}",
            )
            return

        # the partner is about to see a new item: earlier accepts are void
        cls._reset_acceptance(session)

        is_complex = bool(item.parts or item.upgrades or item.attachments)
        if not is_complex:
            cls._send_trade_ctcp(
                outgoing_queue,
                session.partner_nick,
                SAICTrade.ADD,
                session.session_id,
                ref_id,
                item.item_id,
                item.amount,
                item.condition,
                on_sent=cls._item_state_callback(
                    session.session_id, ref_id, "done"
                ),
            )
            return

        cls._handle_check_response_complex(
            ref_id, item, session, outgoing_queue
        )

    @classmethod
    def _make_partner_item(
        cls, ref_id: str, item_id: str, amount: str, condition: str
    ) -> Optional[TradeItem]:
        parsed_amount = cls._parse_amount(amount)
        parsed_condition = cls._parse_condition(condition)
        if not item_id or parsed_amount is None or parsed_condition is None:
            logger.warning(
                "Rejecting partner item %r: amount=%r condition=%r",
                item_id,
                amount,
                condition,
            )
            return None
        return TradeItem(
            ref_id=ref_id,
            item_id=item_id,
            amount=parsed_amount,
            condition=parsed_condition,
        )

    @classmethod
    def _reject_partner_item(
        cls, state: State, outgoing_queue: OutgoingQueue, ref_id: str
    ):
        """Drop a malformed partner item; their side removes it from the offer."""
        session = state.trade
        was_pending = session.partial_partner_items.pop(ref_id, None)
        session.awaiting_detail_check.discard(ref_id)
        was_shown = session.partner_items.pop(ref_id, None)
        if was_pending is not None or was_shown is not None:
            # the game shows pending items too
            send_trade_partner_del_to_game(session.session_id, ref_id)
        cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.CHECK_RESP,
            session.session_id,
            ref_id,
            "0",
        )

    @classmethod
    def _handle_streamed_modify(
        cls, ref_id: str, mod_type: str, data: str, state: State
    ) -> bool:
        """Applies one MODIFY chunk. Returns False if the data is invalid."""
        item = state.trade.partial_partner_items.get(ref_id)
        if not item:
            return True

        if mod_type == "parts":
            for part_entry in data.split(","):
                if ":" in part_entry:
                    p_sec, p_cond = part_entry.split(":", 1)
                    condition = cls._parse_part_condition(p_cond)
                    if not p_sec or condition is None:
                        logger.warning("Invalid part entry: %r", part_entry)
                        return False
                    item.parts[p_sec] = condition
                else:
                    logger.warning(f"Invalid part entry: {part_entry}")
        elif mod_type == "upgrades":
            for upg_sec in data.split(","):
                if upg_sec:
                    item.upgrades.append(upg_sec)
                else:
                    logger.warning(f"Invalid upgrade entry: {upg_sec}")
        elif mod_type == "attach":
            for att_entry in data.split(","):
                if ":" in att_entry:
                    att_sec, att_type = att_entry.split(":", 1)
                    item.attachments[att_type] = att_sec
                else:
                    logger.warning(f"Invalid attachment entry: {att_entry}")
        return True

    @staticmethod
    def _item_detail_sections(item: TradeItem) -> list[str]:
        """All part, upgrade and attachment sections of an item, deduplicated."""
        sections = [
            *item.parts.keys(),
            *item.upgrades,
            *item.attachments.values(),
        ]
        return [s for s in dict.fromkeys(sections) if s and s != item.item_id]

    @classmethod
    def _request_detail_check(cls, ref_id: str, state: State):
        """
        Partner finished streaming a complex item (ITEMDONE). Parts and
        upgrades never fit into the initial CHECK (IRC 512-byte limit), so
        before showing the item ask our own game whether every part,
        upgrade and attachment section exists. The answer comes back through
        handle_game_check_result; spawning an unknown section would CTD.
        """
        session = state.trade
        item = session.partial_partner_items.get(ref_id)
        if not item:
            return

        sections = cls._item_detail_sections(item)
        if not sections:
            cls._handle_complex_item_done(ref_id, state)
            return

        session.awaiting_detail_check.add(ref_id)
        send_trade_check_to_game(
            session.session_id, ref_id, item.item_id, ",".join(sections)
        )

    @classmethod
    def _handle_detail_check_result(
        cls,
        ref_id: str,
        status: str,
        state: State,
        outgoing_queue: OutgoingQueue,
    ):
        session = state.trade
        session.awaiting_detail_check.discard(ref_id)
        if ref_id not in session.partial_partner_items:
            # Partner removed the item while our game was checking it
            return

        if status == "1":
            cls._handle_complex_item_done(ref_id, state)
            return

        item = session.partial_partner_items.pop(ref_id)
        logger.warning(
            "Our game is missing a part/upgrade/attachment of %r; rejecting",
            item.item_id,
        )
        # drop the pending (orange) cell
        send_trade_partner_del_to_game(session.session_id, ref_id)
        # Same rejection the partner gets for a failed CHECK: their side
        # drops the item from the offer. The game already DM'd them which
        # sections are missing.
        cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.CHECK_RESP,
            session.session_id,
            ref_id,
            "0",
        )

    @classmethod
    def _handle_complex_item_done(cls, ref_id: str, state: State):
        session = state.trade
        item = session.partial_partner_items.pop(ref_id, None)
        if not item:
            return

        session.partner_items[ref_id] = item
        cls._reset_acceptance(session)

        parts_string, upgrades_string, attachments_string = (
            cls._serialize_item_details(item)
        )
        send_trade_partner_add_to_game(
            session_id=session.session_id,
            ref_id=ref_id,
            item_id=item.item_id,
            amount=str(item.amount),
            condition=str(item.condition),
            parts_string=parts_string,
            upgrades_string=upgrades_string,
            attachments_string=attachments_string,
        )

    @staticmethod
    def _check_both_accepted(state: State):
        session = state.trade
        if session and session.my_accepted and session.partner_accepted:
            logger.info(
                "Both players accepted trade session %s. Both players must now click Finalize.",
                session.session_id,
            )
            session.status = TradeStatus.ACCEPTED

    @classmethod
    def _execute_trade_swap(cls, state: State, incoming_queue: IncomingQueue):
        session = state.trade
        if not session:
            return

        logger.info(
            "Executing final trade swap for session %s with %s",
            session.session_id,
            session.partner_nick,
        )

        undelivered = 0
        for item in session.partner_items.values():
            parts_string, upgrades_string, attachments_string = (
                cls._serialize_item_details(item)
            )
            delivery = dict(
                item_id=item.item_id,
                amount=str(item.amount),
                amount_type=item.amount_type,
                condition=str(item.condition),
                parts_string=parts_string,
                upgrades_string=upgrades_string,
                attachments_string=attachments_string,
            )
            if not add_item_to_inventory(**delivery):
                # game socket is gone right now; don't lose the item, spawn
                # it as soon as the game connects again
                state.pending_trade_deliveries.append(delivery)
                undelivered += 1

        send_trade_success_to_game(session.session_id)
        cls._send_info(
            incoming_queue,
            f"Trade Successful with {session.partner_nick}! Items swapped.",
        )
        if undelivered:
            logger.warning(
                "%d traded item(s) queued until the game reconnects",
                undelivered,
            )
            cls._send_info(
                incoming_queue,
                f"{undelivered} item(s) will be added once the game is connected again.",
            )
        state.trade = None

    @staticmethod
    def _chunk_entries(
        entries: list[str], max_chars: int = MODIFY_CHUNK_MAX_CHARS
    ) -> list[str]:
        """Joins entries with "," into strings no longer than max_chars."""
        chunks, current = [], ""
        for entry in entries:
            candidate = f"{current},{entry}" if current else entry
            if current and len(candidate) > max_chars:
                chunks.append(current)
                current = entry
            else:
                current = candidate
        if current:
            chunks.append(current)
        return chunks

    @classmethod
    def _handle_check_response_complex(
        cls,
        ref_id: str,
        item: TradeItem,
        session: TradeSession,
        outgoing_queue: OutgoingQueue,
    ):
        sid = session.session_id
        streams = (
            ("parts", [f"{sec}:{cond}" for sec, cond in item.parts.items()]),
            ("upgrades", list(item.upgrades)),
            (
                "attach",
                [
                    f"{sec}:{att_type}"
                    for att_type, sec in item.attachments.items()
                ],
            ),
        )
        # the receiver appends, so long lists can go in several messages
        modifies = [
            (mod_type, chunk)
            for mod_type, entries in streams
            for chunk in cls._chunk_entries(entries)
        ]
        # ADDCOMPLEX + MODIFYs + ITEMDONE; the game shows "<sent>/<total>"
        total = len(modifies) + 2
        send_trade_item_state_to_game(sid, ref_id, "sending", f"0/{total}")

        cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.ADDCOMPLEX,
            sid,
            ref_id,
            item.item_id,
            item.amount,
            item.condition,
            on_sent=cls._item_state_callback(
                sid, ref_id, "sending", f"1/{total}"
            ),
        )
        for index, (mod_type, chunk) in enumerate(modifies, start=2):
            cls._send_trade_ctcp(
                outgoing_queue,
                session.partner_nick,
                SAICTrade.MODIFY,
                sid,
                ref_id,
                mod_type,
                chunk,
                on_sent=cls._item_state_callback(
                    sid, ref_id, "sending", f"{index}/{total}"
                ),
            )
        cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.ITEMDONE,
            sid,
            ref_id,
            on_sent=cls._item_state_callback(sid, ref_id, "done"),
        )

    @staticmethod
    def _item_state_callback(
        session_id: str, ref_id: str, item_state: str, progress: str = ""
    ):
        """on_sent hook: tells the game how far an offered item got."""

        def callback():
            send_trade_item_state_to_game(
                session_id, ref_id, item_state, progress
            )

        return callback

    # -------------------------------------------------------------------------
    # Game Socket IPC Handlers (Game -> PySAIC)
    # -------------------------------------------------------------------------

    @classmethod
    @inject.autoparams()
    def handle_game_add_item(
        cls,
        payload: str,
        state: State,
        outgoing_queue: OutgoingQueue,
        incoming_queue: IncomingQueue,
    ):
        """
        Game notified us player put item in barter window:
        Payload: session_id/ref_id/item_id/amount/amount_type/condition[/parts/upgrades/attachments]
        """
        session, fields = cls._get_active_session_payload(
            state, payload, min_fields=6
        )
        if not session:
            return

        if session.my_finalized:
            # the deal was already committed; changing it now could leave the
            # two sides with different trades
            logger.warning("Offer changed after finalizing, aborting trade")
            cls.abort_trade(
                reason="trade_aborted",
                state=state,
                incoming_queue=incoming_queue,
                outgoing_queue=outgoing_queue,
            )
            return
        cls._touch(session)

        session_id, ref_id, item_id, amount, amount_type, condition = fields[
            :6
        ]
        parts, upgrades, attachments = cls._parse_game_item_components(fields)

        item = TradeItem(
            ref_id=ref_id,
            item_id=item_id,
            amount=int(amount),
            amount_type=amount_type,
            condition=float(condition),
            parts=parts,
            upgrades=upgrades,
            attachments=attachments,
        )
        session.my_items[ref_id] = item
        # hidden from the offer hash until the partner answers the CHECK
        session.awaiting_partner_check.add(ref_id)
        cls._reset_acceptance(session, notify_game=False)

        # Attachments are spawned as separate items on the partner's side,
        # so their sections must exist in the partner's game too.
        extra_sections = ",".join(attachments.values()) or "none"
        cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.CHECK,
            session_id,
            ref_id,
            item_id,
            amount,
            condition,
            extra_sections,
        )

    @classmethod
    @inject.autoparams()
    def handle_game_del_item(
        cls,
        payload: str,
        state: State,
        outgoing_queue: OutgoingQueue,
        incoming_queue: IncomingQueue,
    ):
        """
        Game notified us player removed an item from barter window:
        Payload: session_id/ref_id
        """
        session, fields = cls._get_active_session_payload(
            state, payload, min_fields=2
        )
        if not session:
            return

        if session.my_finalized:
            logger.warning("Offer changed after finalizing, aborting trade")
            cls.abort_trade(
                reason="trade_aborted",
                state=state,
                incoming_queue=incoming_queue,
                outgoing_queue=outgoing_queue,
            )
            return
        cls._touch(session)

        ref_id = fields[1]
        session.my_items.pop(ref_id, None)
        session.awaiting_partner_check.discard(ref_id)
        cls._reset_acceptance(session, notify_game=False)

        cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.DEL,
            session.session_id,
            ref_id,
        )

    @classmethod
    @inject.autoparams()
    def handle_game_check_result(
        cls,
        payload: str,
        state: State,
        outgoing_queue: OutgoingQueue,
    ):
        """
        Game answered section existence check:
        Payload: session_id/ref_id/status (1=OK, 0=Missing)
        """
        session, fields = cls._get_active_session_payload(
            state, payload, min_fields=3
        )
        if not session:
            return
        cls._touch(session)

        ref_id, status = fields[1], fields[2]
        if ref_id in session.awaiting_detail_check:
            # Answer to the post-ITEMDONE parts/upgrades check, not to CHECK
            cls._handle_detail_check_result(
                ref_id, status, state, outgoing_queue
            )
            return

        if status != "1":
            # our game can't show this item: drop the pending cell
            send_trade_partner_del_to_game(session.session_id, ref_id)
        cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.CHECK_RESP,
            session.session_id,
            ref_id,
            status,
        )

    @classmethod
    @inject.autoparams()
    def handle_game_accept(
        cls,
        payload: str,
        state: State,
        outgoing_queue: OutgoingQueue,
        incoming_queue: IncomingQueue,
    ):
        """
        Local player clicked `Accept` in game:
        Payload: session_id
        """
        session, _ = cls._get_active_session_payload(
            state, payload, min_fields=1
        )
        if not session:
            return
        cls._touch(session)

        if cls._offer_in_flight(session):
            # an item is still being checked/streamed; accepting now would
            # accept an offer the other side doesn't see yet
            cls._reset_acceptance(session)
            cls._send_info(
                incoming_queue,
                "Wait until all items are loaded, then accept again.",
            )
            return

        session.my_accepted = True
        cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.ACCEPT,
            session.session_id,
            cls._offer_hash(session),
        )
        cls._check_both_accepted(state)

    @classmethod
    @inject.autoparams()
    def handle_game_verify_result(
        cls,
        payload: str,
        state: State,
        outgoing_queue: OutgoingQueue,
        incoming_queue: IncomingQueue,
    ):
        """
        Game finished pre-swap inventory integrity check:
        Payload: session_id/status (1=Verified, 0=Exploit/Missing)
        """
        session, fields = cls._get_active_session_payload(
            state, payload, min_fields=1
        )
        if not session:
            return

        cls._touch(session)
        status = fields[1] if len(fields) > 1 else "0"
        if status == "1":
            if not (
                session.my_accepted and session.partner_accepted
            ) or cls._offer_in_flight(session):
                cls._reject_stale_acceptance(
                    session, outgoing_queue, incoming_queue, "finalize"
                )
                return
            session.my_finalized = True
            cls._send_trade_ctcp(
                outgoing_queue,
                session.partner_nick,
                SAICTrade.COMMIT,
                session.session_id,
                cls._offer_hash(session),
            )
            if session.partner_finalized:
                cls._execute_trade_swap(state, incoming_queue)
            else:
                logger.info(
                    "Local player finalized trade session %s. Waiting for partner.",
                    session.session_id,
                )
        else:
            logger.warning(
                "Inventory verification failed for trade session %s",
                session.session_id,
            )
            cls.cancel_active_trade(
                reason="inventory_verification_failed",
                state=state,
                incoming_queue=incoming_queue,
                outgoing_queue=outgoing_queue,
            )

    @classmethod
    @inject.autoparams()
    def handle_game_cancel(
        cls,
        payload: str,
        state: State,
    ):
        """
        Local player closed the trade window or pressed Esc in game:
        Payload: session_id/reason
        """
        fields = payload.strip().split("/")
        session = state.trade
        if session and fields[0] and fields[0] != session.session_id:
            # a late cancel from an older trade window
            logger.info("Ignoring TradeCancel for old session %r", fields[0])
            return
        reason = fields[1] if len(fields) > 1 else "window_closed"
        cls.cancel_active_trade(reason=reason, state=state)
