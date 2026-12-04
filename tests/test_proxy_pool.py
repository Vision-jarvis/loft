"""Tests for 1-to-1 residential proxy pool allocation (`pigeon.proxy_pool`) and separate profile/live-browser allowance."""
import pytest
from starlette.testclient import TestClient

from pigeon import allowance, desktop, engine, extension, proxy_pool


def test_allowance_separates_profile_count_from_live_browsers(monkeypatch):
    monkeypatch.setenv("PIGEON_MAX_LIVE_PROFILES", "1")
    monkeypatch.delenv("PIGEON_MAX_PROFILES", raising=False)
    assert allowance.browsers() == 1
    assert allowance.profiles() == 1
    assert allowance.refusal("profile", 1) is not None

    monkeypatch.setenv("PIGEON_MAX_PROFILES", "25")
    assert allowance.browsers() == 1
    assert allowance.profiles() == 25
    assert allowance.refusal("profile", 24) is None
    assert allowance.refusal("profile", 25) is not None
    assert allowance.refusal("running", 1) is not None


def test_load_proxy_pool_deduplicates_and_preserves_order(tmp_path, monkeypatch):
    pool_file = tmp_path / "proxy_pool.txt"
    pool_file.write_text(
        "# comment\n"
        "u1:p1@gw.example:80\n"
        "u2:p1@gw.example:80\n"
        "u1:p1@gw.example:80\n"  # duplicate
        "http://u3:p1@gw.example:80\n",
        encoding="utf-8",
    )
    monkeypatch.delenv(proxy_pool.POOL_ENV, raising=False)
    monkeypatch.setenv(proxy_pool.POOL_FILE_ENV, str(pool_file))
    pool = proxy_pool.load_proxy_pool()
    assert [p["username"] for p in pool] == ["u1", "u2", "u3"]
    assert all(p["server"] == "http://gw.example:80" for p in pool)


def test_desktop_auto_allocates_unique_proxies_and_refuses_clashes(tmp_path, monkeypatch):
    pool_file = tmp_path / "pool.txt"
    pool_file.write_text(
        "acct-1:pw@p.webshare.io:80\n"
        "acct-2:pw@p.webshare.io:80\n"
        "acct-3:pw@p.webshare.io:80\n",
        encoding="utf-8",
    )
    monkeypatch.setenv(proxy_pool.POOL_FILE_ENV, str(pool_file))
    monkeypatch.setenv("PIGEON_UNIQUE_IP", "1")
    monkeypatch.setenv("PIGEON_MAX_PROFILES", "5")
    monkeypatch.setenv("PIGEON_MAX_LIVE_PROFILES", "1")
    monkeypatch.setattr(extension, "require", lambda: None)
    monkeypatch.setattr(engine, "new_fingerprint", lambda os_name: {"browser": "Firefox"})
    monkeypatch.setattr(engine, "PROFILES", tmp_path)

    store: list[dict] = []

    class FakeClient:
        token = "tok"
        def me(self): return {"teams": [{"id": 1, "name": "T", "role": "owner"}]}
        def profiles(self, tid): return list(store)
        def profile(self, pid): return next(p for p in store if p["id"] == pid)
        def create_profile(self, tid, **kw):
            pid = len(store) + 1
            row = {"id": pid, "running": None, "version": 1, **kw}
            store.append(row)
            return row
        def patch_profile(self, pid, **kw):
            p = self.profile(pid)
            p.update(kw)
            return p

    monkeypatch.setattr(desktop, "load_config", lambda: {"team": 1, "api_key": "k"})
    monkeypatch.setattr(desktop, "Client", lambda *a, **k: FakeClient())
    monkeypatch.setattr(desktop, "Jobs", lambda: type("J", (), {"alive": lambda s, n: False})())

    app = desktop.make_app()
    with TestClient(app, base_url="http://127.0.0.1:4410") as c:
        h = {"X-API-Key": "k"}
        # Create 1 profile with no explicit proxy -> gets acct-1
        r1 = c.post("/v1/profiles", json={"name": "Reddit 1"}, headers=h)
        assert r1.status_code == 200 and r1.json()["proxy"]["username"] == "acct-1"

        # Bulk create 2 more -> get acct-2 and acct-3 cleanly without wrapping
        r2 = c.post("/v1/profiles/bulk", json={"count": 2, "name": "Reddit {n}"}, headers=h)
        assert r2.status_code == 200
        assert [p["proxy"]["username"] for p in r2.json()] == ["acct-2", "acct-3"]

        # Pool is now exhausted -> next create is refused instead of unproxied/clashing
        r4 = c.post("/v1/profiles", json={"name": "Reddit 4"}, headers=h)
        assert r4.status_code == 409 and "already assigned" in r4.text

        # Patching profile 2 to profile 1's proxy is refused
        rp_dup = c.patch("/v1/profiles/2", json={"proxy": "acct-1:pw@p.webshare.io:80"}, headers=h)
        assert rp_dup.status_code == 409 and "already assigned" in rp_dup.text

        # Patching profile 2 to a brand new unused proxy succeeds
        rp_ok = c.patch("/v1/profiles/2", json={"proxy": "acct-99:pw@p.webshare.io:80"}, headers=h)
        assert rp_ok.status_code == 200 and rp_ok.json()["proxy"]["username"] == "acct-99"

        # Now acct-2 is free again, so creating Reddit 4 claims acct-2
        r4_ok = c.post("/v1/profiles", json={"name": "Reddit 4"}, headers=h)
        assert r4_ok.status_code == 200 and r4_ok.json()["proxy"]["username"] == "acct-2"
