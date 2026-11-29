"""What a team's accounts write to the team's activity history (the "logging SOP").

This module is the only place the options, their wording and the presets live. The dashboard reads them from
GET /teams/{tid}/pigeon/logging, so nothing is copied into the UI.

No preset turns off the safety events (DM limits, Reddit rate limits, warm-up, errors, sessions): the history has to show
when and why an account was held back.
"""
from __future__ import annotations

from typing import Any

# key -> (action it controls, label, description). Grouped for the settings page.
GROUPS: list[tuple[str, list[tuple[str, str, str, str]]]] = [
    ("What accounts do", [
        ("log_browse", "action.browse", "Browsing subreddits", "When an account opens a subreddit and looks through its posts."),
        ("log_dwell", "action.read", "Reading posts", "When an account opens a post to read it, and for how long."),
        ("log_upvote", "action.upvote", "Upvotes", "Each post or comment an account upvotes."),
        ("log_join", "action.join", "Joining subreddits", "When an account joins a subreddit."),
    ]),
    ("Browser and connection", [
        ("log_session", "infra.session", "Browser opened and closed", "When an account's browser starts or stops, and on which computer."),
        ("log_proxy", "infra.proxy", "Proxy checks", "When the proxy is checked, with the address it connected from."),
        ("log_fingerprint", "infra.fingerprint", "Browser identity checks", "When the browser's identity (screen, system, graphics) is checked. Usually noisy."),
        ("log_errors", "infra.error", "Errors", "Pages that didn't load and steps that failed."),
    ]),
    ("Limits and safety", [
        ("log_governor", "safety.governor", "Daily message limit reached", "When messages are held because the account hit its daily limit or is outside its hours."),
        ("log_ratelimit", "safety.ratelimit", "Reddit rate limits and captchas", "When Reddit slows an account down or shows a captcha, and how long it's paused."),
        ("log_warmup", "safety.warmup", "Warm-up progress", "When an account moves to the next warm-up step and can send more."),
        ("log_pause", "safety.pause", "Waits between messages", "Each wait between messages. Usually noisy."),
    ]),
]

ACTION_CONFIG_MAP: dict[str, str] = {action: key for _, opts in GROUPS for key, action, _, _ in opts}
ALL_KEYS = [key for _, opts in GROUPS for key, *_ in opts]
SAFETY_KEYS = ("log_session", "log_errors", "log_governor", "log_ratelimit", "log_warmup")  # every preset keeps these on


def _preset(name: str, off: tuple[str, ...] = ()) -> dict[str, Any]:
    assert not set(off) & set(SAFETY_KEYS)
    return {"preset": name, **{k: k not in off for k in ALL_KEYS}}


LOGGING_PRESETS: dict[str, dict[str, Any]] = {
    "standard": _preset("standard", off=("log_fingerprint", "log_pause")),
    "full": _preset("full"),
    "safety_only": _preset("safety_only", off=("log_browse", "log_dwell", "log_upvote", "log_join", "log_proxy", "log_fingerprint")),
    "minimal": _preset("minimal", off=("log_browse", "log_dwell", "log_upvote", "log_join", "log_proxy", "log_fingerprint", "log_pause")),
}
PRESET_LABELS = {"standard": "Standard (recommended)", "full": "Everything", "safety_only": "Safety and connection",
                 "minimal": "Only limits and safety"}
LEGACY_PRESETS = {"stealth": "minimal"}  # renamed: an old "stealth" setting keeps working
DEFAULT_LOGGING_CONFIG: dict[str, Any] = dict(LOGGING_PRESETS["standard"])


def logging_options() -> dict[str, Any]:
    """The presets and options as the settings page shows them."""
    return {"presets": [{"id": p, "label": PRESET_LABELS[p], "values": v} for p, v in LOGGING_PRESETS.items()],
            "groups": [{"title": title, "options": [{"key": k, "label": label, "description": desc} for k, _, label, desc in opts]}
                       for title, opts in GROUPS]}


def normalize_logging_config(raw: dict | None) -> dict[str, Any]:
    """A clean config: a known preset's values, then any on/off overrides. Overrides that differ from the preset make it custom."""
    if not isinstance(raw, dict):
        return dict(DEFAULT_LOGGING_CONFIG)
    preset = LEGACY_PRESETS.get(raw.get("preset"), raw.get("preset"))
    out = dict(LOGGING_PRESETS.get(preset, DEFAULT_LOGGING_CONFIG))
    for k in ALL_KEYS:
        if isinstance(raw.get(k), bool):
            out[k] = raw[k]
    out["preset"] = preset if preset in LOGGING_PRESETS and all(out[k] == LOGGING_PRESETS[preset][k] for k in ALL_KEYS) else "custom"
    return out


def should_log_action(cfg: dict | None, action: str) -> bool:
    """Whether this action goes into the history under this config. Actions it doesn't know about always do."""
    key = ACTION_CONFIG_MAP.get(action)
    return True if not key else bool(normalize_logging_config(cfg).get(key, True))
