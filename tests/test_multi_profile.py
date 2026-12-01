"""Claude controlling several browser profiles at once: staggered start, a cap on live browsers, different jobs on different profiles in one
call, waiting on all of them, and noticing accounts that share a proxy or have none. Each fake profile has its own control channel."""
import json
import re

import httpx
import pytest

from pigeon import control
from pigeon.mcp import Backend

PROXY = {21: ("aaa11111", "resi-1"), 22: ("aaa11111", "resi-2"), 23: ("bbb22222", "resi-3"), 24: None, 25: ("ccc33333", "resi-5")}


class Fleet:
    """The Loft app's profile API plus a control channel per started profile."""
    def __init__(self, home, slow=False):
        self.home, self.slow = home, slow
        self.channels: dict[int, control.SessionControl] = {}
        self.state: dict[int, str] = {}
        self.jobs: dict[int, list] = {}
        self.starts: list[int] = []
        self.stops: list[int] = []
        self.pending: list[int] = []  # started but the browser isn't up yet (slow=True)

    def boot(self, pid):
        ctl = control.SessionControl(pid, home=self.home)
        self.state[pid], self.jobs[pid] = "idle", []
        net = PROXY.get(pid)
        network = {"proxied": bool(net), "proxy_name": net[1] if net else "", "proxy_id": net[0] if net else ""}
        ctl.route("GET", "/pigeon/status", lambda b, p=pid: (200, {"state": self.state[p], "network": network, "leads": {}, "daily": {"count": 0}, "cap": 5, "tag": p}))
        ctl.route("POST", "/pigeon/op", lambda b, p=pid: (200, {"out": "ok"}))
        ctl.route("POST", "/pigeon/job", lambda b, p=pid: (self.jobs[p].append((b["kind"], b["args"])), (200, {"ok": True}))[1])
        self.channels[pid] = ctl.start()

    def handler(self, r: httpx.Request):
        path = r.url.path
        if path == "/v1/profiles":
            return httpx.Response(200, json=[{"id": p, "name": f"acct{p}", "os": "mac", "running": p in self.channels} for p in PROXY])
        m = re.fullmatch(r"/v1/profiles/(\d+)/(start|stop)", path)
        if m:
            pid = int(m.group(1))
            if pid not in PROXY:
                return httpx.Response(404, json={"detail": "no such profile"})
            if m.group(2) == "start":
                self.starts.append(pid)
                (self.pending.append(pid) if self.slow else self.boot(pid))
            else:
                self.stops.append(pid)
                if pid in self.channels:
                    self.channels.pop(pid).close()
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={"detail": path})

    def close(self):
        for c in self.channels.values():
            c.close()


@pytest.fixture
def fleet(tmp_path):
    f = Fleet(tmp_path)
    yield f
    f.close()


def backend(fleet, **kw):
    b = Backend(base="http://127.0.0.1:4410/v1", key="k", home=fleet.home, transport=httpx.MockTransport(fleet.handler), **kw)
    b.max_live = 5  # the product default is 2 (the plan's allowance); these tests drive 3-4 profiles
    return b


@pytest.fixture
def clock(monkeypatch):
    """A fake clock: sleeping advances it, so waits finish instantly and the sleeps can be inspected."""
    t = {"now": 1000.0, "sleeps": []}
    monkeypatch.setattr("pigeon.mcp.time.monotonic", lambda: t["now"])
    monkeypatch.setattr("pigeon.mcp.time.sleep", lambda s: (t["sleeps"].append(s), t.__setitem__("now", t["now"] + s)))
    return t


def test_profiles_start_staggers_and_each_profile_is_its_own_session(fleet, clock):
    out = backend(fleet).profiles_start([21, 23, 25], stagger=6.0)
    assert fleet.starts == [21, 23, 25] and all(p["started"] and p["ready"] for p in out["profiles"])
    assert clock["sleeps"] == [6.0, 6.0]  # staggered, in order, not all at once
    b = backend(fleet)
    assert [b.status(p)["tag"] for p in (21, 23, 25)] == [21, 23, 25]  # each profile answers on its own channel
    assert len({c.token for c in fleet.channels.values()}) == 3


def test_it_warns_about_accounts_that_share_a_proxy_or_have_none(fleet, clock):
    out = backend(fleet).profiles_start([21, 22, 23, 24], stagger=0)
    text = " | ".join(out["warnings"])
    assert "profile 21" in text and "shares one proxy with profile(s) 22" in text
    assert "profile 22" in text and "profile 24: not on a proxy" in text
    assert "profile 23" not in text  # its own proxy: fine
    rows = {r["id"]: r for r in backend(fleet).fleet()}
    assert "warning" in rows[21] and "warning" in rows[22] and "warning" in rows[24] and "warning" not in rows[23]
    assert rows[21]["proxy_id"] == rows[22]["proxy_id"] != rows[23]["proxy_id"]
    assert "px.example" not in json.dumps(rows)  # only a label and a hash, never an address


def test_the_live_limit_counts_browsers_still_starting(fleet, clock):
    fleet.slow = True  # control channels don't exist yet: only the limit's own count can stop the third
    b = backend(fleet)
    b.max_live = 2
    out = b.profiles_start([21, 22, 23], stagger=0, wait=0)
    assert [p["started"] for p in out["profiles"]] == [True, True, False]
    assert "limit 2" in out["profiles"][2]["error"] and "profile_stop" in out["profiles"][2]["error"]
    assert fleet.starts == [21, 22]


def test_the_limit_counts_what_is_already_running(fleet, clock):
    b = backend(fleet)
    b.max_live = 2
    b.profiles_start([21, 22], stagger=0)
    with pytest.raises(RuntimeError, match="2 profiles are already running"):
        b.profile_start(23)
    b.profiles_stop([21])
    b.profile_start(23)  # a place opened up
    assert fleet.starts[-1] == 23


def test_different_jobs_on_different_profiles_in_one_call(fleet, clock):
    b = backend(fleet)
    b.profiles_start([21, 22, 23], stagger=0)
    res = b.fleet_dispatch([
        {"id": 21, "kind": "run", "args": {"mode": "find", "minutes": 10}},
        {"id": 22, "kind": "replies"},
        {"id": 99, "kind": "doctor"},                      # not running: reported, doesn't stop the rest
        {"id": 23, "kind": "browse"},                      # not a job
        {"kind": "run"},                                   # malformed
    ])
    assert fleet.jobs[21] == [("run", {"mode": "find", "minutes": 10})] and fleet.jobs[22] == [("replies", {})] and fleet.jobs[23] == []
    assert [("error" in r) for r in res] == [False, False, True, True, True]
    assert "not running" in res[2]["error"] and "unknown job" in res[3]["error"] and "needs an id" in res[4]["error"]


def test_dispatch_obeys_no_send_per_task(fleet, clock):
    b = backend(fleet, send=False)
    b.profiles_start([21, 22], stagger=0)
    res = b.fleet_dispatch([{"id": 21, "kind": "run", "args": {"mode": "dm"}}, {"id": 22, "kind": "run", "args": {"mode": "find"}}])
    assert "no-send" in res[0]["error"] and "error" not in res[1]  # one refused, the other went


def test_fleet_wait_returns_when_everything_is_idle_or_says_who_is_still_running(fleet, clock):
    b = backend(fleet)
    b.profiles_start([21, 22], stagger=0)
    fleet.state[21] = "running"
    polls = {"n": 0}
    real = b.fleet
    def flipping():
        polls["n"] += 1
        if polls["n"] == 3:
            fleet.state[21] = "idle"
        return real()
    b.fleet = flipping
    done = b.fleet_wait(seconds=60)
    assert done["still_running"] == [] and polls["n"] == 3
    fleet.state[22] = "running"
    b.fleet = real
    assert b.fleet_wait([21, 22], seconds=5)["still_running"] == [22]  # gave up, and says who
    assert [r["id"] for r in b.fleet_wait([21], seconds=5)["profiles"]] == [21]  # only the ones asked about


def test_profiles_stop_reports_each(fleet, clock):
    b = backend(fleet)
    b.profiles_start([21, 22], stagger=0)
    res = b.profiles_stop([21, 22, 99])
    assert [("error" in r) for r in res] == [False, False, True] and fleet.stops == [21, 22]  # the unknown one is refused by the app
    assert not fleet.channels


def test_starting_nothing_is_an_error(fleet):
    with pytest.raises(RuntimeError, match="at least one"):
        backend(fleet).profiles_start([])


def test_default_allowance_is_two_and_the_plan_overrides_it(monkeypatch):
    monkeypatch.delenv("PIGEON_MAX_LIVE_PROFILES", raising=False)
    assert Backend(base="http://127.0.0.1:4410/v1", key="k").max_live == 2
    monkeypatch.setenv("PIGEON_MAX_LIVE_PROFILES", "7")
    assert Backend(base="http://127.0.0.1:4410/v1", key="k").max_live == 7


def test_profile_start_can_wait_until_the_agent_answers(tmp_path, clock, monkeypatch):
    """The MCP tool waits for the browser, so Claude never polls a booting profile and gets 'not running' errors."""
    f = Fleet(tmp_path, slow=True)
    try:
        fake_sleep, polls = __import__("pigeon.mcp", fromlist=["time"]).time.sleep, {"n": 0}

        def sleep(s):
            fake_sleep(s)
            polls["n"] += 1
            if polls["n"] == 2:  # the browser comes up after two polls
                f.boot(f.pending.pop(0))
        monkeypatch.setattr("pigeon.mcp.time.sleep", sleep)
        out = backend(f).profile_start(21, wait=60)
        assert out["ok"] and out["running"] and out["status"]["tag"] == 21 and polls["n"] == 2
    finally:
        f.close()


def test_profile_start_wait_gives_up_without_an_error(tmp_path, clock):
    f = Fleet(tmp_path, slow=True)
    try:
        out = backend(f).profile_start(21, wait=10)
        assert out["ok"] and out["running"] is False and "agent_wait" in out["note"]
    finally:
        f.close()
