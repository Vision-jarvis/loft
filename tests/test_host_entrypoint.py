"""deploy/host/entrypoint.sh, for real: the actual server, app, first-boot setup and MCP processes (only the screen, Xvfb/VNC, is a stub), on free
ports and a throwaway HOME. This is the part of the hosting setup that can be tested without Docker."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
ENTRY = ROOT / "deploy" / "host" / "entrypoint.sh"
TOKEN = "k" * 43
H = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def host(tmp_path):
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name in ("Xvfb", "websockify"):
        (stubs / name).write_text("#!/bin/sh\nexec sleep 600\n")
    (stubs / "x11vnc").write_text('#!/bin/sh\nif [ "$1" = "-storepasswd" ]; then echo stub > "$3"; exit 0; fi\nexec sleep 600\n')
    for f in stubs.iterdir():
        f.chmod(0o755)
    ext = tmp_path / "ext"
    ext.mkdir()
    (ext / "manifest.json").write_text(json.dumps({"name": "Pigeon", "version": "9.9.9"}))
    ports = {k: free_port() for k in ("SERVER", "APP", "MCP")}
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIGEON_", "LOFT_", "DEEPSEEK"))}
    env.update(
        HOME=str(tmp_path / "home"), PATH=f"{stubs}:{Path(sys.executable).parent}:{env['PATH']}", DISPLAY=":97", PIGEON_DATA_DIR=str(tmp_path / "data"),
        PIGEON_SERVER_PORT=str(ports["SERVER"]), PIGEON_APP_PORT=str(ports["APP"]), PIGEON_MCP_PORT=str(ports["MCP"]),
        PIGEON_MCP_TOKEN=TOKEN, PIGEON_MCP_DOMAIN="mcp.test", PIGEON_OWNER_EMAIL="owner@x.io", PIGEON_OWNER_PASSWORD="password1",
        PIGEON_TEAM_NAME="Agency", PIGEON_VNC_PASSWORD="vnc-secret", PIGEON_EXTENSION_SRC=str(ext), PIGEON_EXTENSION_HOME=str(tmp_path / "ext-installed"),
        PIGEON_MAX_LIVE_PROFILES="3", PYTHONUNBUFFERED="1")
    (tmp_path / "home").mkdir()
    log = open(tmp_path / "entry.log", "w")
    p = subprocess.Popen(["bash", str(ENTRY)], env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    h = type("H", (), {})()
    h.p, h.env, h.ports, h.tmp, h.log = p, env, ports, tmp_path, tmp_path / "entry.log"
    h.url = f"http://127.0.0.1:{ports['MCP']}"
    yield h
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    p.wait(timeout=20)
    log.close()


def wait_ready(h, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if h.p.poll() is not None:
            raise AssertionError(f"the entrypoint exited ({h.p.returncode}):\n{h.log.read_text()[-2500:]}")
        try:
            if httpx.get(h.url + "/health", timeout=2, trust_env=False).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise AssertionError("never came up:\n" + h.log.read_text()[-2500:])


def rpc(h, method, params=None, token=TOKEN, id=1):
    hs = dict(H, Host="mcp.test")
    if token:
        hs["Authorization"] = f"Bearer {token}"
    r = httpx.post(h.url + "/mcp", headers=hs, trust_env=False, timeout=30,
                   content=json.dumps({"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}}))
    return r


@pytest.mark.skipif(not (Path(sys.executable).parent / "pigeon").exists(), reason="the pigeon command isn't installed in this environment")
def test_the_whole_stack_comes_up_and_claude_can_use_it_over_http(host):
    wait_ready(host)
    log = host.log.read_text()
    assert "host-init: created the owner account owner@x.io" in log and "installed the Pigeon extension" in log and "created the team 'Agency'" in log

    # the public door: closed without the token, open with it, and the Host must be the configured domain
    assert rpc(host, "tools/list", token=None).status_code == 401
    assert rpc(host, "tools/list", token="x" * 43).status_code == 401
    r = httpx.post(host.url + "/mcp", headers=dict(H, Authorization=f"Bearer {TOKEN}", Host="evil.example"), content="{}", trust_env=False)
    assert r.status_code in (400, 421)

    names = {t["name"] for t in rpc(host, "tools/list").json()["result"]["tools"]}
    assert {"profiles", "proxy_check", "proxy_open_loft", "shared_limits", "leads_add", "send_lead"} <= names

    # ... and it really reaches Loft on the same machine: the team's starter account is there
    out = rpc(host, "tools/call", {"name": "profiles", "arguments": {}}).json()["result"]
    assert "My Reddit account" in json.dumps(out)

    # a server's own IP is a datacenter IP: with no proxy, the verdict says so, and "add one" explains the SSH tunnel instead of opening a window
    pid = out["structuredContent"]["result"][0]["id"]
    pc = json.dumps(rpc(host, "tools/call", {"name": "proxy_check", "arguments": {"id": pid}}).json())
    assert "not connected" in pc
    ol = json.dumps(rpc(host, "tools/call", {"name": "proxy_open_loft", "arguments": {}}).json())
    assert "ssh -L 4410:127.0.0.1:4410" in ol and "hosted" in ol

    # Loft itself and the team server are NOT reachable through the public door
    for port in (host.ports["APP"], host.ports["SERVER"]):
        assert httpx.get(f"http://127.0.0.1:{port}/", trust_env=False, timeout=5).status_code in (200, 404)  # loopback: yes, here
    assert httpx.get(host.url + "/", trust_env=False).status_code == 401  # but the MCP door serves nothing else


@pytest.mark.skipif(not (Path(sys.executable).parent / "pigeon").exists(), reason="the pigeon command isn't installed in this environment")
def test_stopping_it_stops_everything_it_started(host):
    wait_ready(host)
    ps = subprocess.run(["ps", "-axo", "pid,pgid,command"], capture_output=True, text=True).stdout
    mine = [l for l in ps.splitlines() if str(host.p.pid) in l.split()[1:2] and "pigeon" in l]
    assert len(mine) >= 3, ps  # server, app, mcp
    host.p.send_signal(signal.SIGTERM)
    assert host.p.wait(timeout=30) == 0
    time.sleep(1)
    ps2 = subprocess.run(["ps", "-axo", "pid,pgid,command"], capture_output=True, text=True).stdout
    assert not [l for l in ps2.splitlines() if l.split()[1:2] == [str(host.p.pid)] and "sleep 600" not in l], ps2
    with pytest.raises(httpx.HTTPError):
        httpx.get(host.url + "/health", timeout=2, trust_env=False)


def test_it_refuses_to_start_without_a_token_or_a_domain(tmp_path):
    base = {"PATH": os.environ["PATH"], "HOME": str(tmp_path)}
    r = subprocess.run(["bash", str(ENTRY)], env=base, capture_output=True, text=True, timeout=30)
    assert r.returncode != 0 and "PIGEON_MCP_TOKEN" in r.stderr
    r = subprocess.run(["bash", str(ENTRY)], env=dict(base, PIGEON_MCP_TOKEN=TOKEN), capture_output=True, text=True, timeout=30)
    assert r.returncode != 0 and "PIGEON_MCP_DOMAIN" in r.stderr


def test_the_compose_and_env_files_agree():
    import re
    env = (ROOT / "deploy" / "host" / ".env.example").read_text()
    entry = ENTRY.read_text()
    for name in re.findall(r"^#? ?(PIGEON_[A-Z_]+)=", env, flags=re.M):
        assert name in entry or name in ("PIGEON_MAX_LIVE_PROFILES", "PIGEON_TEAM_NAME", "PIGEON_OWNER_EMAIL"), f"{name} is in .env.example but nothing reads it"
    for name in ("PIGEON_MCP_DOMAIN", "PIGEON_MCP_TOKEN", "PIGEON_OWNER_EMAIL", "PIGEON_OWNER_PASSWORD", "PIGEON_VNC_PASSWORD"):
        assert re.search(rf"^{name}=", env, flags=re.M), name
    compose = (ROOT / "deploy" / "host" / "docker-compose.yml").read_text()
    assert compose.count("network_mode: host") == 2 and "ports:" not in compose  # nothing is published except by Caddy on the host network
    caddy = (ROOT / "deploy" / "host" / "Caddyfile").read_text()
    assert "127.0.0.1:4430" in caddy and "4410" not in caddy.replace("# ", "").split("handle")[1] and "@mcp path /mcp" in caddy
