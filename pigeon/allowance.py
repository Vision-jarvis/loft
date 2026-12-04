"""How many browsers the person's plan includes. One browser = one profile, so it caps both how many profiles exist and
how many run at once. Source, in order: PIGEON_MAX_LIVE_PROFILES, `browsers` in the Pigeon config (written when the plan
is known), else DEFAULT. DMs, comments and posts are NOT counted here: those are the team's shared limits, enforced
across every account by the server (see `pigeon team limits`)."""
from __future__ import annotations

import os

DEFAULT = 2


def browsers() -> int:
    raw = os.environ.get("PIGEON_MAX_LIVE_PROFILES")
    if not raw:
        try:
            from .client import load_config
            raw = str(load_config().get("browsers") or "")
        except Exception:
            raw = ""
    try:
        n = int(raw)
    except ValueError:
        return DEFAULT
    return n if n > 0 else DEFAULT


def profiles() -> int:
    """Maximum stored profiles allowed (`PIGEON_MAX_PROFILES` overrides `browsers()`, e.g. 25 pooled accounts with 1 concurrent VM browser)."""
    raw = os.environ.get("PIGEON_MAX_PROFILES")
    if raw:
        try:
            n = int(raw)
            if n > 0:
                return n
        except ValueError:
            pass
    return browsers()


def refusal(kind: str, have: int, adding: int = 1) -> str | None:
    """None if `adding` more is fine, else the sentence to show the person."""
    n = profiles() if kind == "profile" else browsers()
    if have + adding <= n:
        return None
    if kind == "profile":
        return f"Your plan includes {n} browser{'s' if n != 1 else ''}, one profile each; you already have {have}. Remove one or upgrade to add another."
    return f"Your plan includes {n} browser{'s' if n != 1 else ''} running at once; {have} {'is' if have == 1 else 'are'} running. Stop one first."
