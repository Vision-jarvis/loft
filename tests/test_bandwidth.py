"""Tests for proxy bandwidth conservation: autoplay disabling, video blocking, daily MB cap, and off-proxy public reader."""
import asyncio
import json
from types import SimpleNamespace

from pigeon import mcp as pm, mcp_server as ms
from pigeon.agent import governor
from pigeon.agent.attach import PigeonHost
from pigeon.agent.state import DEFAULT_SETTINGS, State
from pigeon.engine import camoufox_options
from pigeon.reddit_only import install_guard
from pigeon.session import track_bandwidth


def test_camoufox_options_disables_autoplay(monkeypatch, tmp_path):
    monkeypatch.setattr("pigeon.engine.native_fonts", lambda _os: None)
    fp = {"screen": {"width": 1440, "height": 900}, "navigator": {"userAgent": "Mozilla/5.0", "language": "en-US"}}
    opts = camoufox_options({"os": "windows", "canvas": "noise", "fingerprint": fp}, tmp_path / "profile")
    prefs = opts["firefox_user_prefs"]
    assert prefs["media.autoplay.default"] == 5
    assert prefs["media.autoplay.blocking_policy"] == 2
    assert prefs["network.dns.disableIPv6"] is True


class _Route:
    def __init__(self, req):
        self.request = req
        self.did = None

    def abort(self, why):
        self.did = ("abort", why)

    def fallback(self):
        self.did = ("fallback",)


def _req(url, resource_type="xhr", nav=False, top=False):
    frame = SimpleNamespace(parent_frame=None if top else object())
    return SimpleNamespace(url=url, resource_type=resource_type, is_navigation_request=lambda: nav, frame=frame)


def test_install_guard_blocks_heavy_video_when_enabled(monkeypatch):
    handlers = []
    ctx = type("C", (), {"route": lambda self, pat, fn: handlers.append(fn)})()
    monkeypatch.setenv("PIGEON_BLOCK_VIDEO", "1")
    install_guard(ctx, lambda _m: None)
    fn = handlers[0]

    v_mp4 = _Route(_req("https://v.redd.it/abc123/DASH_720.mp4", resource_type="media"))
    v_hls = _Route(_req("https://v.redd.it/abc123/HLSPlaylist.m3u8", resource_type="fetch"))
    img = _Route(_req("https://i.redd.it/xyz.jpg", resource_type="image"))
    doc = _Route(_req("https://www.reddit.com/r/saas/", resource_type="document", nav=True, top=True))
    fn(v_mp4)
    fn(v_hls)
    fn(img)
    fn(doc)
    assert v_mp4.did == ("abort", "blockedbyclient")
    assert v_hls.did == ("abort", "blockedbyclient")
    assert img.did == ("fallback",)
    assert doc.did == ("fallback",)

    # Respect opt-out via env var
    handlers.clear()
    monkeypatch.setenv("PIGEON_BLOCK_VIDEO", "0")
    install_guard(ctx, lambda _m: None)
    v_opt_out = _Route(_req("https://v.redd.it/abc123/DASH_720.mp4", resource_type="media"))
    handlers[0](v_opt_out)
    assert v_opt_out.did == ("fallback",)


def test_daily_bandwidth_cap_and_governor(tmp_path):
    st = State(tmp_path / "state.json")
    assert DEFAULT_SETTINGS["daily_mb_cap"] == 150
    assert "daily_mb_cap" in pm.GOVERNOR_KEYS

    st.settings["daily_mb_cap"] = 10
    st.settings["active_start"] = 0
    st.settings["active_end"] = 24
    st.record_bytes(5 * 1024 * 1024, flush=True)
    assert governor.check_bandwidth(st)["ok"] is True
    assert governor.check_dm(st)["ok"] is True
    assert governor.check_comment(st)["ok"] is True

    st.record_bytes(5 * 1024 * 1024, flush=True)
    bw = governor.check_bandwidth(st)
    assert bw["ok"] is False and "10.0/10 MB" in bw["reason"]
    dm = governor.check_dm(st)
    assert dm["ok"] is False and dm["hard"] is True
    cm = governor.check_comment(st)
    assert cm["ok"] is False

    # Disabling cap (0) clears the block
    st.settings["daily_mb_cap"] = 0
    assert governor.check_bandwidth(st)["ok"] is True


def test_track_bandwidth_and_host_status(tmp_path):
    listeners = {}

    class _Ctx:
        def on(self, name, fn):
            listeners[name] = fn

    st = State(tmp_path / "state.json")
    track_bandwidth(_Ctx(), st, save_step=5000)
    listeners["response"](SimpleNamespace(headers={"content-length": "4096"}))
    listeners["response"](SimpleNamespace(headers={}))  # fallback 2048 -> hits 5000 flush threshold
    reloaded = State(tmp_path / "state.json")
    assert reloaded.get_daily()["bytes"] == 6144

    host = PigeonHost(1, tmp_path)
    host.st.record_bytes(2 * 1024 * 1024, flush=True)
    status = host._status()
    assert status["bandwidth"]["used_mb"] == 2.0
    assert status["bandwidth"]["cap_mb"] == DEFAULT_SETTINGS["daily_mb_cap"]


def test_read_public_reddit_off_proxy(monkeypatch):
    bad = asyncio.run(ms.server.call_tool("read_public_reddit", {"url": "https://example.com/r/saas"}))
    assert json.loads(bad.content[0].text)["ok"] is False

    payload = {
        "data": {
            "children": [
                {"data": {"id": "p1", "title": "Need CRM help", "author": "founder1",
                          "subreddit": "saas", "permalink": "/r/saas/comments/p1/need_crm_help/",
                          "selftext": "Looking for tools", "score": 12, "num_comments": 4, "created_utc": 1700000000}}
            ]
        }
    }

    class _Resp:
        status_code = 200

        def json(self):
            return payload

    class _Client:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url):
            assert url.startswith("https://www.reddit.com/r/saas/hot.json")
            return _Resp()

    monkeypatch.setattr(ms, "direct_client", lambda **kw: _Client())
    res = asyncio.run(ms.server.call_tool("read_public_reddit", {"subreddit": "saas", "sort": "hot", "limit": 5}))
    out = json.loads(res.content[0].text)
    assert out["ok"] is True
    assert out["proxy_bytes"] == 0
    assert out["kind"] == "feed"
    assert out["posts"][0]["author"] == "founder1"


def test_proxy_check_accepts_server_proxy_without_exposing_credentials():
    import httpx
    b = pm.Backend(
        base="http://x/v1",
        key="k",
        transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=[{
            "id": 1,
            "name": "My Reddit account",
            "proxy": {"server": "http://p.webshare.io:80", "username": "siawaiso-773770", "password": "secret"},
        }])),
    )
    res = b.proxy_check(1)
    assert res["proxy_configured"] is True
    assert res["verdict"] == "connected"
    assert res["proxy_host"] == "p.webshare.io:80"
    assert "secret" not in json.dumps(res) and "siawaiso" not in json.dumps(res)
