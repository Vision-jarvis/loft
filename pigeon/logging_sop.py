"""Agency Logging Standard Operating Procedure (SOP) configuration and evaluation.

Allows teams and agencies to customize what device and agent activities are logged:
- Action types: browsing sessions, dwell/reading time, post/comment upvotes, subreddit joins.
- Session & Infrastructure: proxy exit IP changes, fingerprint audits, session start/stop, errors.
- Safety & Compliance: governor quota hits, pauses, rate limits, warm-up phase transitions.
"""
from __future__ import annotations

from typing import Any

DEFAULT_LOGGING_CONFIG: dict[str, Any] = {
    "preset": "standard",
    # Action types
    "log_browse": True,
    "log_dwell": True,
    "log_upvote": True,
    "log_join": True,
    # Session & Infrastructure
    "log_proxy": True,
    "log_fingerprint": False,
    "log_session": True,
    "log_errors": True,
    # Safety & Compliance
    "log_governor": True,
    "log_pause": False,
    "log_ratelimit": True,
    "log_warmup": True,
}

LOGGING_PRESETS: dict[str, dict[str, Any]] = {
    "full": {
        "preset": "full",
        "log_browse": True,
        "log_dwell": True,
        "log_upvote": True,
        "log_join": True,
        "log_proxy": True,
        "log_fingerprint": True,
        "log_session": True,
        "log_errors": True,
        "log_governor": True,
        "log_pause": True,
        "log_ratelimit": True,
        "log_warmup": True,
    },
    "standard": {
        "preset": "standard",
        "log_browse": True,
        "log_dwell": True,
        "log_upvote": True,
        "log_join": True,
        "log_proxy": True,
        "log_fingerprint": False,
        "log_session": True,
        "log_errors": True,
        "log_governor": True,
        "log_pause": False,
        "log_ratelimit": True,
        "log_warmup": True,
    },
    "safety_only": {
        "preset": "safety_only",
        "log_browse": False,
        "log_dwell": False,
        "log_upvote": False,
        "log_join": False,
        "log_proxy": True,
        "log_fingerprint": False,
        "log_session": True,
        "log_errors": True,
        "log_governor": True,
        "log_pause": True,
        "log_ratelimit": True,
        "log_warmup": True,
    },
    "stealth": {
        "preset": "stealth",
        "log_browse": False,
        "log_dwell": False,
        "log_upvote": False,
        "log_join": False,
        "log_proxy": False,
        "log_fingerprint": False,
        "log_session": True,
        "log_errors": True,
        "log_governor": False,
        "log_pause": False,
        "log_ratelimit": True,
        "log_warmup": False,
    },
}

ACTION_CONFIG_MAP: dict[str, str] = {
    "action.browse": "log_browse",
    "action.read": "log_dwell",
    "action.upvote": "log_upvote",
    "action.join": "log_join",
    "infra.proxy": "log_proxy",
    "infra.fingerprint": "log_fingerprint",
    "infra.session": "log_session",
    "infra.error": "log_errors",
    "safety.governor": "log_governor",
    "safety.pause": "log_pause",
    "safety.ratelimit": "log_ratelimit",
    "safety.warmup": "log_warmup",
}

ACTION_CATEGORY_MAP: dict[str, str] = {
    "action": "actions",
    "infra": "infra",
    "safety": "safety",
}


def normalize_logging_config(raw: dict | None) -> dict[str, Any]:
    """Return a clean logging config dictionary with defaults applied."""
    if not isinstance(raw, dict):
        return dict(DEFAULT_LOGGING_CONFIG)
    preset = raw.get("preset")
    base = dict(LOGGING_PRESETS.get(preset, DEFAULT_LOGGING_CONFIG))
    for k in DEFAULT_LOGGING_CONFIG:
        if k in raw and isinstance(raw[k], bool):
            base[k] = raw[k]
    base["preset"] = preset if preset in LOGGING_PRESETS else "custom"
    return base


def should_log_action(cfg: dict | None, action: str) -> bool:
    """Return True if action should be logged according to the logging SOP."""
    key = ACTION_CONFIG_MAP.get(action)
    if not key:
        return True
    conf = normalize_logging_config(cfg)
    return bool(conf.get(key, True))
