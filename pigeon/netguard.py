"""Where the proxy applies, and where it must not.

A Loft profile's proxy belongs to ONE thing: that profile's browser (and the extension inside it). It is a per-browser setting, never a
process-wide one, so Loft never sets HTTP_PROXY/ALL_PROXY. Everything on Claude's side of the line talks directly:

    Claude  --stdio-->  pigeon mcp  --127.0.0.1-->  Loft app and the session's control channel  ==proxy==>  browser + extension --> Reddit
    (never proxied)     (never proxied)             (never proxied)                                          (the profile's proxy only)

`httpx` honours HTTP_PROXY/HTTPS_PROXY/ALL_PROXY from the environment by default, and it does so even for 127.0.0.1: a person who has
routed their shell through a proxy would otherwise hand Loft's control token, and every command Claude sends a session, to the proxy
operator. So every control-plane and Claude-side call is built with `trust_env=False`."""
from __future__ import annotations

import ipaddress
import os
from urllib.parse import urlsplit

import httpx


def is_loopback_host(host: str) -> bool:
    host = (host or "").strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def require_loopback(url: str, what: str) -> str:
    """The control plane (the Loft app's API) is local. Refuse anything else, so Claude's commands can't be pointed at another machine
    by an environment variable, unless the person says so with PIGEON_ALLOW_REMOTE_API=1."""
    if not is_loopback_host(urlsplit(url).hostname or "") and os.environ.get("PIGEON_ALLOW_REMOTE_API") != "1":
        raise RuntimeError(f"{what} must point at this machine (127.0.0.1), not {url!r}. Loft's control plane is local-only; "
                           "set PIGEON_ALLOW_REMOTE_API=1 only if you really mean to expose it.")
    return url


def direct_client(**kw) -> httpx.Client:
    """An HTTP client that never uses a proxy, whatever the environment says."""
    return httpx.Client(trust_env=False, **kw)


PROXY_ENV = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy")


def device_proxy_env() -> list[str]:
    """Proxy variables set in this process's environment (a device-level proxy, as opposed to a profile's)."""
    return [k for k in PROXY_ENV if os.environ.get(k)]
