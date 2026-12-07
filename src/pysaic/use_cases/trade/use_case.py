from pysaic.use_cases.trade.game_events import TradeGameEvents


class TradeUseCase(TradeGameEvents):
    """
    Player-to-player trade over IRC (see TRADE_DESIGN.md).

    The methods are split by where the event comes from, each file building
    on the one before it:
    helpers.py (sending CTCPs, item data, offer hash, session checks)
    -> session.py (starting, cancelling, aborting, partner leaving, timeouts)
    -> incoming.py (the partner's SAICTRADE messages)
    -> game_events.py (our game's trade window).
    """
