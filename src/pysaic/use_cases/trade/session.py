"""Trade lifecycle: starting, cancelling and aborting trades, and what
happens when the partner leaves or the server connection drops."""

import asyncio
import logging
import secrets
from datetime import datetime, timedelta

import inject

from pysaic.config import Config
from pysaic.controllers import game as game_controller
from pysaic.entities import IncomingQueue, OutgoingQueue
from pysaic.enums import IrcEvents, SAICTrade
from pysaic.state import State, TradeSession, TradeStatus
from pysaic.tasks.background import keep_task_reference
from pysaic.use_cases.trade.constants import (
    HANDSHAKE_TIMEOUT_SECONDS,
    SAFE_TRADE_ERROR_MESSAGES,
    TRADE_INACTIVITY_TIMEOUT_SECONDS,
    TRADE_WATCHDOG_INTERVAL_SECONDS,
    sanitize_trade_error_code,
)
from pysaic.use_cases.trade.helpers import TradeHelpers

logger = logging.getLogger(__name__)


class TradeSessionLifecycle(TradeHelpers):
    # -------------------------------------------------------------------------
    # Core Handshake & Lifecycle Use Cases
    # -------------------------------------------------------------------------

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
        game_controller.send_trade_open_to_game(session_id, partner)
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

    @classmethod
    @inject.autoparams()
    def initiate_trade(
        cls,
        target: str,
        state: State,
        incoming_queue: IncomingQueue,
        outgoing_queue: OutgoingQueue,
        config: Config,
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

        if config.block_trades:
            cls._send_info(
                incoming_queue,
                "Trades are blocked. Change it in Options > Gameplay.",
            )
            return False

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
                nick
                for nick in state.pending_incoming_trades
                if nick.lower() == target.lower()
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
                (
                    nick
                    for nick in state.chat_users
                    if nick.lower() == target.lower()
                ),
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
                nick
                for nick in state.pending_outgoing_trades
                if nick.lower() == target.lower()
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
            keep_task_reference(
                loop.create_task(
                    cls._schedule_handshake_timeout(target, session_id)
                )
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
                    incoming_queue,
                    f"Trade request with {target} expired. They may have"
                    " trades blocked, or an older PySAIC version.",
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
        game_controller.send_trade_abort_to_game(
            session.session_id, clean_reason
        )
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
            for key in [
                pending_nick
                for pending_nick in pending
                if pending_nick.lower() == lowered
            ]:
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
            for key in [
                pending_nick
                for pending_nick in pending
                if pending_nick.lower() == lowered
            ]:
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
            if not game_controller.add_item_to_inventory(**delivery):
                still_pending.append(delivery)
        delivered = len(state.pending_trade_deliveries) - len(still_pending)
        state.pending_trade_deliveries = still_pending
        if delivered:
            logger.info("Delivered %d pending traded item(s)", delivered)
