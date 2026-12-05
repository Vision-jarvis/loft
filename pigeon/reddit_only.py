"""Loft is for Reddit and nothing else. Every page a profile opens is held to that here, inside the browser itself, so it holds
for the desktop app, the CLI, the Python SDK (`open_profile`), `pigeon exec` scripts, and Claude through the MCP server.

What is blocked: any top-level navigation (typed URL, link, redirect, popup, script) to a site that isn't Reddit. What is allowed:
Reddit's own hosts, `about:`/`data:`/`blob:` pages, and the extension's own pages. Sub-resources (images, fonts, the captcha and
analytics scripts a Reddit page pulls in) are left alone, or Reddit itself would break. So "Continue with Google/Apple" can't open
and logins go by username and password."""
from __future__ import annotations

from typing import Callable
from urllib.parse import urlsplit

from .compat import env

REDDIT_DOMAINS = ("reddit.com", "redd.it", "redditmedia.com", "redditstatic.com")
LOCAL_SCHEMES = ("about", "data", "blob", "moz-extension", "chrome-extension")
VIDEO_HOSTS = ("v.redd.it",)
VIDEO_EXTS = (".mp4", ".m3u8", ".m4s", ".mpd", ".ts", ".webm")


class NotReddit(ValueError):
    """Something asked Loft to open a site that isn't Reddit."""


def is_reddit_host(host: str) -> bool:
    host = (host or "").lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in REDDIT_DOMAINS)


def is_reddit_url(url: str) -> bool:
    """True for an http(s) URL on a Reddit host. Relative or scheme-less input is not a Reddit URL."""
    try:
        u = urlsplit((url or "").strip())
    except ValueError:
        return False
    return u.scheme in ("http", "https") and is_reddit_host(u.hostname or "") and not u.username  # no user@host tricks


def allowed_navigation(url: str) -> bool:
    scheme = urlsplit(url).scheme.lower()
    return scheme in LOCAL_SCHEMES or is_reddit_url(url)


def check_start_url(url: str | None) -> str:
    """Validate a profile's start page: empty (Reddit's front page) or a Reddit URL. Raises ValueError otherwise."""
    url = (url or "").strip()
    if url and not is_reddit_url(url):
        raise NotReddit(f"Loft only opens Reddit. The start page must be on reddit.com, not {url[:80]!r}.")
    return url


def is_heavy_video_request(req) -> bool:
    """True for video/audio streams (especially v.redd.it HLS/DASH segments) that burn residential proxy MBs."""
    rtype = (getattr(req, "resource_type", "") or "").lower()
    if rtype == "media":
        return True
    try:
        u = urlsplit((getattr(req, "url", "") or "").strip())
    except ValueError:
        return False
    host = (u.hostname or "").lower().rstrip(".")
    path = (u.path or "").lower()
    if any(host == h or host.endswith("." + h) for h in VIDEO_HOSTS):
        return rtype in ("", "fetch", "xhr", "other", "media") or path.endswith(VIDEO_EXTS) or "/dash" in path or "/hls" in path
    return False


def _video_blocking_on(override: bool | None) -> bool:
    if override is not None:
        return bool(override)
    return (env("BLOCK_VIDEO", "1") or "1").strip().lower() not in ("0", "false", "no", "off")


def install_guard(context, log: Callable[[str], None] = print, *, block_video: bool | None = None) -> None:
    """Block non-Reddit top-level navigations and (unless disabled) heavy video streams in this browser context."""
    blocked: set[str] = set()
    block_media = _video_blocking_on(block_video)

    def handle(route):
        req = route.request
        try:
            top = req.is_navigation_request() and req.frame.parent_frame is None
        except Exception:
            top = False
        if top and not allowed_navigation(req.url):
            host = urlsplit(req.url).hostname or req.url[:60]
            if host not in blocked:  # once per site, not once per retry
                blocked.add(host)
                log(f"blocked: Loft only opens Reddit, so {host} was not loaded")
            return route.abort("blockedbyclient")
        if block_media and not top and is_heavy_video_request(req):
            return route.abort("blockedbyclient")
        return route.fallback()  # not ours: let any later-added route (or the network) answer

    context.route("**/*", handle)
