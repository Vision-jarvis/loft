"""The team's shared limits (DMs, comments, posts across ALL accounts, enforced by the server) for code that isn't the agent:
the direct MCP tools use this so they can't go around the pool the agent is held to."""
from __future__ import annotations

import re

from .agent.central import CentralBrain, Claim, Unreachable

KINDS = {"dm": "team_dm_per_day", "comment": "team_comment_per_day", "post": "team_post_per_day"}


def brain(info: dict | None = None, profile_id: int | None = None) -> CentralBrain | None:
    """The team's central brain for this machine's signed-in user, or None when there's no team to answer to (not signed in:
    a standalone profile, held only by its own limits). The profile's own team wins over the app's current team."""
    from .client import Client, load_config
    cfg = load_config()
    if not cfg.get("token"):
        return None
    tid = (info or {}).get("team_id") or cfg.get("team")
    if not tid:
        return None
    pid = profile_id if profile_id is not None else (info or {}).get("id")
    return CentralBrain(Client(persist=True), int(tid), pid)


def subreddit_of(url: str) -> str:
    m = re.search(r"/r/([A-Za-z0-9_]+)", url or "")
    return m.group(1) if m else ""


def claim(b: CentralBrain | None, kind: str, target: str, **fields) -> tuple[Claim | None, str | None]:
    """(claim, None) if the team lets us act, else (None, why). No team (b is None): (None, None), i.e. nothing to ask.
    Fails closed: if the team can't be asked, we don't send."""
    if b is None:
        return None, None
    try:
        c = b.claim(kind, target, **fields)
    except Unreachable as e:
        return None, f"{e}. Not sending, so the team's shared limits and de-duplication can't be bypassed."
    if c.ok:
        return c, None
    return None, ("Held by the team's shared limit: " if c.limit else "Not sending: ") + c.why()


def finish(b: CentralBrain | None, c: Claim | None, ok: bool, error: str = "") -> None:
    if b is not None and c is not None:
        b.finish(c, "done" if ok else "failed", error)


def usage(b: CentralBrain | None) -> dict:
    """What's used of the shared pool in the last 24h, per kind: {dm: {used, cap, left}, ...}; cap None = no limit set."""
    if b is None:
        return {"shared": False, "note": "not signed in to a team: only this account's own limits apply"}
    try:
        s = b.summary(1)
    except Exception as e:
        return {"shared": True, "error": f"couldn't read the team's limits: {e}"}
    lim, used = s.get("limits") or {}, s.get("last_24h") or {}
    out: dict = {"shared": True}
    for kind, key in KINDS.items():
        cap = lim.get(key)
        out[kind] = {"used": used.get(kind, 0), "cap": cap, "left": None if not cap else max(0, cap - used.get(kind, 0))}
    return out
