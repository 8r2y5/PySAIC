"""
Fair play after sending a squad: for 15 minutes the sender's own bounty
settings (the opt-in tick, the rules profile and the price profile) are
watched. Changing any of them in that time doesn't stop squads coming:
until the 15 minutes are up the sender takes every squad sent after them
whatever their rank (only Rostok stays safe), at the Default prices,
opt-in or not. Leave them as they were and they count as usual. Restarting
the app must not reset the timer.
"""

import hashlib
import json
import math
import time
from typing import Optional

from pysaic.use_cases.bounty_price_profiles import (
    active_tables,
    tables_to_dict,
)
from pysaic.use_cases.bounty_rules import active_profile

WATCH_SECONDS = 15 * 60


def settings_fingerprint(config) -> str:
    # addresses the app learns by itself for blocked players don't count
    profile = active_profile(config).to_dict()
    for kind in ("blocked", "allowed"):
        profile[kind] = sorted(profile[kind])
    settings = {
        "enabled": bool(getattr(config, "bounty_enabled", False)),
        "rules": profile,
        "prices": tables_to_dict(active_tables(config)),
    }
    text = json.dumps(settings, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def watch_my_settings(
    config, fingerprint: Optional[str] = None, now: Optional[float] = None
):
    """Already watched: the settings of my first squad still count, so
    sending another one doesn't wipe out a punishment."""
    now = time.time() if now is None else now
    already = watched_seconds(config, now) and getattr(
        config, "bounty_settings_when_sent", ""
    )
    if not already:
        config.bounty_settings_when_sent = fingerprint or settings_fingerprint(
            config
        )
    config.bounty_watch_until = now + WATCH_SECONDS
    save = getattr(config, "save_config", None)
    if callable(save):
        save()


def watched_seconds(config, now: Optional[float] = None) -> int:
    until = getattr(config, "bounty_watch_until", 0)
    if isinstance(until, bool) or not isinstance(until, (int, float)):
        return 0
    left = until - (time.time() if now is None else now)
    return max(0, math.ceil(left))


def punished(config, now: Optional[float] = None) -> bool:
    if not watched_seconds(config, now):
        return False
    sent = getattr(config, "bounty_settings_when_sent", "")
    return sent != settings_fingerprint(config)
