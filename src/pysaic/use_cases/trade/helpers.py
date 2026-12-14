"""Shared helpers of the trade use case: CTCP sending, item (de)serialising,
offer hash and session checks."""

import hashlib
import logging
import math
from datetime import datetime
from typing import Optional

from pysaic.controllers import game as game_controller
from pysaic.entities import (
    IncomingEvent,
    IncomingQueue,
    OutgoingCTCP,
    OutgoingQueue,
)
from pysaic.enums import IrcEvents, SAICCTCPEnum, SAICTrade
from pysaic.state import State, TradeItem, TradeSession, TradeStatus
from pysaic.use_cases.trade.constants import MAX_ITEM_AMOUNT, PROTOCOL_VERSION

logger = logging.getLogger(__name__)


class TradeHelpers:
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
        game_controller.send_trade_notice_to_game(text)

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
        """
        Constructs and queues a standardized SAICTRADE CTCP message. Returns
        the queued event, so a line still waiting in the (rate limited) queue
        can be rewritten with _rewrite_queued_ctcp.
        """
        content = TradeHelpers._trade_ctcp_content(
            action, session_id, *payload_parts
        )
        logger.info(
            "Sending trade CTCP to %s (%s): %s",
            target,
            send_as.value if hasattr(send_as, "value") else send_as,
            content,
        )
        event = OutgoingCTCP(
            target=target,
            content=content,
            send_as=send_as,
            on_sent=on_sent,
        )
        outgoing_queue.put_nowait(event)
        return event

    @staticmethod
    def _trade_ctcp_content(
        action: SAICTrade, session_id: str, *payload_parts: object
    ) -> str:
        """SAICTRADE.<ACTION> <version>/<session_id>[/<payload>...]"""
        suffix = (
            ("/" + "/".join(str(part) for part in payload_parts))
            if payload_parts
            else ""
        )
        action_name = (
            action.name if isinstance(action, SAICTrade) else str(action)
        )
        action_str = getattr(SAICCTCPEnum.SAICTrade, action_name, action_name)
        return f"{action_str} {PROTOCOL_VERSION}/{session_id}{suffix}"

    @classmethod
    def _rewrite_queued_ctcp(
        cls,
        event: OutgoingCTCP,
        action: SAICTrade,
        session_id: str,
        *payload_parts: object,
    ):
        """New content for a CTCP line that hasn't left the send queue yet."""
        content = cls._trade_ctcp_content(action, session_id, *payload_parts)
        logger.info("Updating queued trade CTCP: %s", content)
        event.content = OutgoingCTCP(target="", content=content).content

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
        """True while some item is still being checked, streamed or recounted."""
        return bool(
            session.partial_partner_items
            or session.awaiting_detail_check
            or session.awaiting_partner_check
            or session.queued_amount_updates
        )

    @staticmethod
    def _check_signature(item: TradeItem) -> tuple[str, ...]:
        """
        What a CHECK of this item asks the partner's game about: the item
        section, then its attachment sections (spawned as separate items).
        """
        return (item.item_id, *sorted(item.attachments.values()))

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
            game_controller.send_trade_reset_accept_to_game(session.session_id)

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
