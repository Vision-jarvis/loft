# Where the proxy applies

A Loft profile's proxy belongs to **one thing: that profile's browser, and the Pigeon extension inside it.** Claude, the MCP server and
Loft's control channel never go through it.

```
 Claude (Claude Code / Desktop)
    │  stdio                                   never proxied
    ▼
 pigeon mcp  (the middle layer)
    │  127.0.0.1, no proxy                     never proxied: trust_env=False, local-only
    ▼
 Loft app (:4410)  ──►  the profile's session control channel (127.0.0.1, token)
                                │
              ══════════════════╪════════  the proxy boundary  ════════
                                ▼
                   Loft's Camoufox browser  +  Pigeon extension
                                │  the profile's proxy, and only that one
                                ▼
                             Reddit
```

| Traffic | Route | Why |
|---|---|---|
| Claude ↔ the MCP server | stdio | no network at all |
| MCP → Loft app API, → session control channel | 127.0.0.1, direct | local control plane; never leaves the machine |
| Loft's browser and the extension in it → Reddit | **the profile's proxy** | this is the account's identity |
| Loft agent → the grading model (DeepSeek) | direct | model traffic is not tied to the Reddit identity |

## What keeps it that way

- **The proxy is per-browser, never process-wide.** Loft passes it to that profile's Camoufox only. It never sets `HTTP_PROXY`,
  `HTTPS_PROXY` or `ALL_PROXY` for itself or anything it starts.
- **Claude-side calls ignore proxy variables.** `httpx` honours `HTTP_PROXY`/`ALL_PROXY` from the environment by default, **even for
  127.0.0.1**. Someone who routes their shell through a proxy would otherwise send Loft's control token, and every command Claude sends
  a session, to the proxy operator. The MCP server and the control channel are built with `trust_env=False`
  (`pigeon/netguard.py`), and a test proves a recording proxy in the environment sees none of it.
- **The control plane is local-only.** `PIGEON_API_BASE` must be a loopback address, so an environment variable can't point Claude's
  commands at another machine. `PIGEON_ALLOW_REMOTE_API=1` overrides it, deliberately.
- **A proxied profile never falls back to your own IP.** If its proxy doesn't answer, the launch is refused (`proxy not working`).
- **Claude can see whether an account is on a proxy.** `fleet` and `agent_status` report `proxied` (true/false) and the proxy's label.
  They never include the proxy's address or credentials. The playbooks tell Claude not to send from an account with `proxied: false`
  unless the person says it's fine.
- **`pigeon mcp --require-proxy`** goes further: no job runs on a profile that isn't confirmed to be on a proxy.

## The proxy is on the profile, not on the device

- **Set per profile.** A profile's proxy is handed to that profile's browser only. A profile with no proxy gets *no* proxy
  (`network.proxy.type = 0`), so Firefox never quietly picks one up from the machine's network settings.
- **The machine's proxy variables are ignored by browsers.** If `HTTP_PROXY` and friends are set where Loft runs, a note says so at
  launch; they don't reach any browser, and (see above) they don't reach Claude's side either.

## The extension's own calls

The extension runs inside the profile's browser, so its calls are browser traffic and would ride the account's proxy. That is wrong for
anything that isn't Reddit, so:

- **Model calls go direct.** `api.deepseek.com` is on the browser's proxy bypass list (`DIRECT_HOSTS` in `pigeon/engine.py`), so a
  model call made from the extension never carries the account's IP. No Reddit page loads from that host, so nothing about the
  page changes. A test proves a bypassed host reaches its server directly while Reddit stays on the proxy.
- **The product website isn't fetched by the browser.** In a Loft profile the extension knows it is inside Loft (Loft installs it
  with a `loft.json` marker) and declines to read your site, because your site would see the account's proxy. The agent reads it
  instead, direct (`agent_setup`, or `pigeon agent setup`). A store install of the extension is unchanged.

## Many profiles at once

Claude can run several profiles together: `profiles_start` (staggered, waits until each answers), `fleet_dispatch` (a different job on
each), `fleet_wait`, `fleet`, `profiles_stop`. Each profile is its own browser, control channel and token, so a command to one never
reaches another. Because each account should look like its own person:

- **`fleet` and `profiles_start` warn when two running accounts share a proxy** (Reddit links accounts on one IP), and when an account
  has none. Sharing is judged by a hash of the proxy's server and username (`proxy_id`), never the address, so a gateway that gives
  each account its own sticky username counts as separate.
- **At most 2 browsers run at once by default** (set `PIGEON_MAX_LIVE_PROFILES` to the number of accounts the plan includes), counting ones still starting, since each is a full browser.

## Hosted on a server (`pigeon mcp --http`)

Loft, the agent and the MCP all run on the **same** server, so every rule above still holds there: the control plane is loopback (on the server), nothing proxies it, and each browser uses its own account proxy. What is new is one hop: Claude's connection to the MCP crosses the internet.

| Hop | Route | Protection |
|---|---|---|
| Claude → MCP (HTTPS) | direct, **not** the account proxy | bearer token (constant-time check, 256-bit), TLS from Caddy, Host allow-list, only `/mcp` and `/health` exposed |
| MCP → Loft app → browsers | loopback on the server | unchanged |
| Browser → Reddit | the profile's own proxy | unchanged; `--require-proxy` is on by default because a VPS has a datacenter IP |

A client can make its own session read-only (`X-Pigeon-No-Send: 1`); it can never turn sending on for a server started with `--no-send`. Loft's UI and the screen are reached over SSH (`ssh -L`), never published.

## What this does not cover

- A proxy only hides the IP. Fingerprint, language and timezone consistency are handled separately (`pigeon/engine.py`).
- Anything you configure outside Loft (a system-wide proxy or VPN on the machine) applies to everything on that machine, Claude
  included. Per-profile proxies are the way to keep it to the browser.
