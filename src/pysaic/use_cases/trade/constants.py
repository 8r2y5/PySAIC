"""Trade protocol constants and error codes."""

# 2 since 1.0.0 (item counts with AMOUNT, CHECK skipped for known
# sections). Beta clients speak 1: trades between the two are refused.
PROTOCOL_VERSION = "2"
HANDSHAKE_TIMEOUT_SECONDS = 30
# an open trade with no message from either side for this long is cancelled
TRADE_INACTIVITY_TIMEOUT_SECONDS = 10 * 60
TRADE_WATCHDOG_INTERVAL_SECONDS = 30
# sanity limits for values coming from the partner's client
MAX_ITEM_AMOUNT = 100_000
# most items (refs) the partner may have in the offer at once, counting
# items still being checked or streamed
MAX_PARTNER_OFFER_ITEMS = 200
# partner ref ids are the game's offer counters: plain digits
MAX_PARTNER_REF_DIGITS = 9
# at most one "other PySAIC version" notice + DM in this many seconds,
# whoever sends the requests (a flood of nicks can't make us spam DMs)
VERSION_NOTICE_MIN_GAP_SECONDS = 5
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
