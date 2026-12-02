"""`pigeon mcp --http`: the same MCP server over HTTPS, so Claude can reach a Loft that runs on a server (a VPS).

What this is, and isn't:
- Loft and this server run on the SAME machine: the control plane stays loopback-only (nothing here proxies it anywhere). Only Claude's
  connection to this server crosses the network, and that is NOT the account proxy: the accounts' browsers still use their own proxies.
- A client can send `X-Pigeon-No-Send: 1` to make its session read-only (the VS Code panel's Drafts and Plan modes do); it can only tighten.
- Whoever holds the token can send DMs and comments from your Reddit accounts. So: a long random token (checked in constant time), TLS in
  front (Caddy, see deploy/host), loopback bind by default, a Host allow-list against DNS rebinding, and it won't start without a token.
- On a server the machine's own IP is a datacenter IP, which Reddit distrusts. HTTP mode therefore starts with --require-proxy unless you
  pass --allow-direct-ip.
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
from pathlib import Path

from .netguard import is_loopback_host

MIN_TOKEN = 32  # characters; `pigeon mcp-token` makes 43 (256 bits)
TOKEN_ENV = "PIGEON_MCP_TOKEN"
TOKEN_FILE_ENV = "PIGEON_MCP_TOKEN_FILE"
OPEN_PATHS = {"/health"}  # answers only {"ok": true}: for the load balancer and the container healthcheck


def new_token() -> str:
    return secrets.token_urlsafe(32)


def load_token(env: dict | None = None) -> str:
    """The token from PIGEON_MCP_TOKEN or the file named by PIGEON_MCP_TOKEN_FILE (a docker secret). Never from the command line (it would
    show in `ps`). Raises SystemExit with a plain message if it's missing or too short."""
    env = os.environ if env is None else env
    tok = (env.get(TOKEN_ENV) or "").strip()
    if not tok and env.get(TOKEN_FILE_ENV):
        try:
            tok = Path(env[TOKEN_FILE_ENV]).read_text().strip()
        except OSError as e:
            raise SystemExit(f"Can't read {TOKEN_FILE_ENV}: {e}")
    if not tok:
        raise SystemExit(f"The HTTP server needs a token: set {TOKEN_ENV} (make one with `pigeon mcp-token`). Anyone with it can send from your accounts.")
    if len(tok) < MIN_TOKEN:
        raise SystemExit(f"The token is too short ({len(tok)} characters, need {MIN_TOKEN}+). Make one with `pigeon mcp-token`.")
    return tok


class BearerAuth:
    """Pure ASGI middleware (so streaming responses aren't buffered): every request but /health needs `Authorization: Bearer <token>`."""

    def __init__(self, app, token: str):
        self.app, self._token = app, token.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":  # no websockets here
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            return await self.app(scope, receive, send)
        if scope["path"] in OPEN_PATHS and scope["method"] in ("GET", "HEAD"):
            return await self._reply(send, 200, {"ok": True})
        given = b""
        for k, v in scope.get("headers") or []:
            if k == b"authorization":
                given = v
                break
        scheme, _, tok = given.partition(b" ")
        if scheme.lower() != b"bearer" or not hmac.compare_digest(tok.strip(), self._token):
            return await self._reply(send, 401, {"error": "unauthorized"}, {b"www-authenticate": b"Bearer"})
        from .mcp import REQUEST_NO_SEND
        read_only = any(k == b"x-pigeon-no-send" and v.strip() in (b"1", b"true") for k, v in scope.get("headers") or [])
        reset = REQUEST_NO_SEND.set(True) if read_only else None  # a client can switch sending off for its session, never on
        try:
            return await self.app(scope, receive, send)
        finally:
            if reset is not None:
                REQUEST_NO_SEND.reset(reset)

    @staticmethod
    async def _reply(send, status: int, body: dict, headers: dict | None = None):
        payload = json.dumps(body).encode()
        hs = [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode()), (b"cache-control", b"no-store")]
        hs += list((headers or {}).items())
        await send({"type": "http.response.start", "status": status, "headers": hs})
        await send({"type": "http.response.body", "body": payload})


def allowed_hosts(host: str, port: int, public_hosts: list[str]) -> list[str]:
    """Host headers the server accepts (DNS-rebinding protection): the loopback names, the bind address, and the public domain(s)."""
    out = {"127.0.0.1", "localhost", "[::1]", host}
    for h in public_hosts:
        out.add(h.strip())
    return sorted({x for h in out if h for x in (h, f"{h}:*")})


def build_app(token: str, *, host: str = "127.0.0.1", port: int = 4430, public_hosts: list[str] | None = None, server=None):
    """The ASGI app: the MCP server (stateless, plain JSON replies: nothing to lose when it restarts behind a proxy) inside BearerAuth."""
    from mcp.server.transport_security import TransportSecuritySettings
    if server is None:
        from .mcp_server import server
    inner = server.streamable_http_app(
        stateless_http=True, json_response=True, host=host,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                                     allowed_hosts=allowed_hosts(host, port, public_hosts or []), allowed_origins=[]))
    return BearerAuth(inner, token)


def serve(host: str = "127.0.0.1", port: int = 4430, *, send: bool = True, allow_governor: bool = False, require_proxy: bool = True,
          public_hosts: list[str] | None = None, insecure: bool = False) -> None:
    token = load_token()
    if not is_loopback_host(host) and not insecure:
        raise SystemExit(f"Refusing to listen on {host} without TLS in front. Bind 127.0.0.1 and put Caddy in front of it (deploy/host), "
                         "or pass --insecure if something else already terminates TLS.")
    os.environ["PIGEON_HOSTED"] = "1"  # Loft runs on this machine, not the person's: tools say so where it matters (e.g. adding a proxy)
    from .mcp_server import configure, server
    configure(send=send, allow_governor=allow_governor, require_proxy=require_proxy)
    import uvicorn
    app = build_app(token, host=host, port=port, public_hosts=public_hosts, server=server)
    print(f"Pigeon MCP over HTTP on http://{host}:{port}/mcp  (sends {'on' if send else 'OFF'}, "
          f"{'proxy required' if require_proxy else 'DIRECT IP ALLOWED'}, token set)", flush=True)
    uvicorn.run(app, host=host, port=port, log_level="warning", proxy_headers=False, server_header=False)
