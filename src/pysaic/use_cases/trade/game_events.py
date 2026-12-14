"""Trade events coming from our game (Trade* lines from the Lua window)."""

import logging

import inject

from pysaic.controllers import game as game_controller
from pysaic.entities import IncomingQueue, OutgoingQueue
from pysaic.enums import SAICTrade
from pysaic.state import State, TradeItem
from pysaic.use_cases.trade.incoming import TradePartnerMessages

logger = logging.getLogger(__name__)


class TradeGameEvents(TradePartnerMessages):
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
        cls._reset_acceptance(session, notify_game=False)

        # The partner's game already answered for these sections earlier in
        # this trade (e.g. the second stack of the same ammo): no new CHECK.
        signature = cls._check_signature(item)
        if signature in session.partner_refused_items:
            cls._drop_refused_item(session, ref_id, item, incoming_queue)
            return
        if session.partner_known_sections.issuperset(signature):
            cls._send_offered_item(session, ref_id, item, outgoing_queue)
            return

        # hidden from the offer hash until the partner answers the CHECK
        session.awaiting_partner_check.add(ref_id)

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
        # a queued AMOUNT still goes out before the DEL; it's just not
        # tracked any more
        session.queued_amount_updates.pop(ref_id, None)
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
    def handle_game_set_amount(
        cls,
        payload: str,
        state: State,
        outgoing_queue: OutgoingQueue,
        incoming_queue: IncomingQueue,
    ):
        """
        Player added identical items to an offered item, or took some out:
        Payload: session_id/ref_id/amount (total rounds, uses or pieces)
        """
        session, fields = cls._get_active_session_payload(
            state, payload, min_fields=3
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

        ref_id, raw_amount = fields[1], fields[2]
        item = session.my_items.get(ref_id)
        amount = cls._parse_amount(raw_amount)
        if item is None or amount is None:
            logger.warning(
                "Ignoring TradeSetAmount for %r: %r", ref_id, raw_amount
            )
            return

        item.amount = amount
        cls._reset_acceptance(session, notify_game=False)
        if ref_id in session.awaiting_partner_check:
            # the ADD that follows the CHECK carries the new amount
            return

        queued = session.queued_amount_updates.get(ref_id)
        if queued is not None:
            # still waiting in the send queue: send the newest count only
            cls._rewrite_queued_ctcp(
                queued, SAICTrade.AMOUNT, session.session_id, ref_id, amount
            )
            return
        session.queued_amount_updates[ref_id] = cls._send_trade_ctcp(
            outgoing_queue,
            session.partner_nick,
            SAICTrade.AMOUNT,
            session.session_id,
            ref_id,
            amount,
            on_sent=cls._amount_sent_callback(session, ref_id),
        )

    @staticmethod
    def _amount_sent_callback(session, ref_id: str):
        """on_sent hook: the AMOUNT line left the queue, stop tracking it."""

        def callback():
            session.queued_amount_updates.pop(ref_id, None)

        return callback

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
        checked_sections = session.sections_in_game_check.pop(ref_id, [])
        if status == "1":
            session.my_game_known_sections.update(checked_sections)
        if ref_id in session.awaiting_detail_check:
            # Answer to the post-ITEMDONE parts/upgrades check, not to CHECK
            cls._handle_detail_check_result(
                ref_id, status, state, outgoing_queue
            )
            return

        if status != "1":
            # our game can't show this item: drop the pending cell
            game_controller.send_trade_partner_del_to_game(
                session.session_id, ref_id
            )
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
