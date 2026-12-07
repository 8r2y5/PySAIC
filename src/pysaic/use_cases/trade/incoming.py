"""SAICTRADE CTCP messages from the trade partner."""

import logging
from datetime import datetime, timedelta
from typing import Optional

import inject

from pysaic.controllers import game as game_controller
from pysaic.entities import IncomingQueue, OutgoingQueue
from pysaic.enums import SAICTrade
from pysaic.state import State, TradeItem, TradeSession, TradeStatus
from pysaic.use_cases.trade.constants import (
    HANDSHAKE_TIMEOUT_SECONDS,
    MODIFY_CHUNK_MAX_CHARS,
    PROTOCOL_VERSION,
    SAFE_TRADE_ERROR_MESSAGES,
    sanitize_trade_error_code,
)
from pysaic.use_cases.trade.session import TradeSessionLifecycle

logger = logging.getLogger(__name__)


class TradePartnerMessages(TradeSessionLifecycle):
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
        game_controller.send_trade_check_to_game(
            session_id, ref_id, item_id, extra_sections
        )
        # every item (simple or complex) starts with CHECK, so
        # show it as "receiving" until PartnerAdd arrives
        if len(payload) >= 4:
            game_controller.send_trade_partner_pending_to_game(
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
        game_controller.send_trade_partner_add_to_game(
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
        game_controller.send_trade_partner_pending_to_game(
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
        game_controller.send_trade_partner_del_to_game(session_id, ref_id)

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
        game_controller.send_trade_partner_accept_to_game(session_id)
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
        game_controller.send_trade_partner_finalize_to_game(session_id)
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
            game_controller.send_trade_abort_to_game(session_id, clean_reason)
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
            game_controller.send_trade_check_failed_to_game(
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
            game_controller.send_trade_partner_del_to_game(
                session.session_id, ref_id
            )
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
        return [
            section
            for section in dict.fromkeys(sections)
            if section and section != item.item_id
        ]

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
        game_controller.send_trade_check_to_game(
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
        game_controller.send_trade_partner_del_to_game(
            session.session_id, ref_id
        )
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
        game_controller.send_trade_partner_add_to_game(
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
            if not game_controller.add_item_to_inventory(**delivery):
                # game socket is gone right now; don't lose the item, spawn
                # it as soon as the game connects again
                state.pending_trade_deliveries.append(delivery)
                undelivered += 1

        game_controller.send_trade_success_to_game(session.session_id)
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
        game_controller.send_trade_item_state_to_game(
            sid, ref_id, "sending", f"0/{total}"
        )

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
            game_controller.send_trade_item_state_to_game(
                session_id, ref_id, item_state, progress
            )

        return callback
