"""
The offer fingerprint carried by ACCEPT/COMMIT must be computed the same
way by every trade peer. The crcr trade bot asserts the same vector in
crcr/tests/test_trade_engine.py::test_offer_hash_matches_client, so if the
hashing changes here, change the bot too (or trades with it stop working).
"""

from datetime import datetime

from pysaic.state import TradeItem, TradeSession, TradeStatus
from pysaic.use_cases.trade import TradeUseCase


def test_offer_hash_vector_shared_with_bot():
    session = TradeSession(
        session_id="AB12",
        partner_nick="CRCR_Bot",
        is_initiator=False,
        status=TradeStatus.ACTIVE,
        created_at=datetime.now(),
    )
    session.partner_items["1"] = TradeItem(
        ref_id="1", item_id="beer", amount=3, condition=1.0
    )
    session.my_items["5"] = TradeItem(
        ref_id="5",
        item_id="wpn_ump45",
        amount=1,
        condition=0.93,
        parts={"barrel_ump": 0.93, "trigger_ump": 0.8},
        upgrades=["up_firsta_ump45", "up_secona_ump45"],
        attachments={"s": "wpn_addon_scope_ump", "sl": "wpn_addon_silencer"},
    )
    assert TradeUseCase._offer_hash(session) == "3CC04BAB"
