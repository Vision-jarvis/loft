"""Review: every draft message waiting across all accounts in one list (the product's main job, one click from the sidebar).

Run:  uv run pytest tests/test_review_inbox.py   (UI part needs `cd web && npm run build` first)
"""
import time

import pytest
from fastapi.testclient import TestClient

import pigeon.client as lc
import pigeon.engine as le
from pigeon.agent.state import STATE_NAME, State
from pigeon.desktop import make_app
from tests.conftest import FP
from tests.ux_harness import FakeApi, browser, needs_ui, open_ui, profile, state  # noqa: F401


def lead(username, status="draft", fit=80, message="Hi there, quick question about your post.", sub="saas"):
    return dict(username=username, subreddit=sub, fit=fit, reason="asked for a tool like ours", message=message, status=status,
                created_at=time.time(), post_url="", post_title="", error="")


@pytest.fixture
def app(tmp_path, monkeypatch, server):
    monkeypatch.setattr(lc, "HOME", tmp_path / "home")
    monkeypatch.setattr(lc, "CONFIG", tmp_path / "home" / "config.json")
    monkeypatch.setattr(le, "PROFILES", tmp_path / "home" / "profiles")
    monkeypatch.setattr(le, "new_fingerprint", lambda os_name="windows": dict(FP, os=os_name))
    t = TestClient(make_app(), base_url="http://127.0.0.1")
    t.headers["X-Pigeon"] = "1"
    t.post("/api/login", json={"server": server, "email": "a@x.io", "password": "password1", "signup": True})
    t.post("/api/teams", json={"name": "T"})
    return t


def seed(pid, *leads):
    """Put leads in the account's data the way a closed session leaves them: saved here and synced to the team."""
    from pigeon.agent.runner import with_state

    def put(st):
        for l in leads:
            st.put_lead(l)
    with_state(lc.Client(persist=True), pid, put, home=le.PROFILES)


def pid_of(t, name):
    return next(p["id"] for p in t.get("/api/state").json()["profiles"] if p["name"] == name)


# ---------------------------------------------------------------- backend
def test_review_lists_drafts_across_accounts_best_match_first(app):
    a = app.post("/api/profiles", json={"name": "Alpha"}).json()["id"]
    b = app.post("/api/profiles", json={"name": "Beta"}).json()["id"]
    seed(a, lead("alice", fit=70), lead("sent_one", status="sent"))
    seed(b, lead("bob", fit=95), lead("carol", status="queued"))
    r = app.get("/api/review").json()
    assert [(d["account"], d["username"]) for d in r["drafts"]] == [("Beta", "bob"), ("Alpha", "alice")], "drafts only, best match first"
    assert r["drafts"][0]["profile_id"] == b and r["drafts"][0]["message"].startswith("Hi there")


def test_review_says_which_accounts_it_could_not_read(app):
    a = app.post("/api/profiles", json={"name": "Alpha"}).json()["id"]
    app.post("/api/profiles", json={"name": "Never opened here"})
    seed(a, lead("alice"))
    r = app.get("/api/review").json()
    assert "Never opened here" in r["not_here"] and "Alpha" not in r["not_here"], "accounts with no data on this computer yet are named, not silently skipped"


def test_approve_with_an_edit_saves_the_edit_and_works_on_a_closed_account(app):
    a = app.post("/api/profiles", json={"name": "Alpha"}).json()["id"]
    seed(a, lead("alice"))
    r = app.post(f"/api/review/{a}/op", json={"op": "lead_approve", "args": {"username": "alice", "message": "Edited text"}})
    assert r.status_code == 200, r.text
    st = State(le.PROFILES / str(a) / "data" / STATE_NAME)
    assert st.get_lead("alice")["status"] == "ready" and st.get_lead("alice")["message"] == "Edited text"
    assert app.get("/api/review").json()["drafts"] == [], "approved drafts leave the inbox"


def test_skip_removes_it_and_only_review_ops_are_allowed(app):
    a = app.post("/api/profiles", json={"name": "Alpha"}).json()["id"]
    seed(a, lead("alice"))
    assert app.post(f"/api/review/{a}/op", json={"op": "lead_skip", "args": {"username": "alice"}}).status_code == 200
    assert app.get("/api/review").json()["drafts"] == []
    assert app.post(f"/api/review/{a}/op", json={"op": "leads_clear", "args": {}}).status_code == 400
    assert app.post(f"/api/review/{a}/op", json={"op": "settings_set", "args": {}}).status_code == 400


# ---------------------------------------------------------------- the page
REVIEW = {"drafts": [
    dict(profile_id=2, account="Beta", username="bob", subreddit="saas", fit=95, reason="asked for a CRM", message="Hi Bob, saw your post.", status="draft"),
    dict(profile_id=1, account="Alpha", username="alice", subreddit="startups", fit=70, reason="hiring", message="Hi Alice.", status="draft"),
], "not_here": ["Gamma"]}


def api_with_review():
    api = FakeApi(state(profiles=[profile(1, "Alpha"), profile(2, "Beta"), profile(3, "Gamma")]))
    api.routes[r"GET /review"] = REVIEW
    api.routes[r"POST /review/\d+/op"] = {"ok": True}
    return api


@needs_ui
def test_review_is_one_click_from_the_sidebar_with_a_count(browser):
    page = open_ui(browser, api_with_review(), width=1280)
    nav = page.locator("nav[aria-label='Pages'] button")
    assert "Review" in [t.split("\n")[0].strip() for t in nav.all_inner_texts()]
    assert page.inner_text("nav[aria-label='Pages'] button:has-text('Review') [data-count]").strip() == "2"
    page.click("nav[aria-label='Pages'] button:has-text('Review')")
    page.wait_for_selector("main h1:text-is('Review')")
    page.wait_for_selector("[data-draft='bob']")
    assert page.inner_text("[data-draft='bob']").count("Beta") >= 1 and "Match 95" in page.inner_text("[data-draft='bob']")
    assert "Gamma" in page.inner_text("main"), "accounts it couldn't read are named"


@needs_ui
def test_approve_uses_what_is_on_screen_and_the_card_leaves(browser):
    api = api_with_review()
    page = open_ui(browser, api, hash="review", width=1280)
    page.wait_for_selector("[data-draft='bob']")
    page.fill("[data-draft='bob'] textarea", "Hi Bob, edited.")
    page.click("[data-draft='bob'] button:text-is('Approve')")
    page.wait_for_selector("[data-draft='bob']", state="detached")
    assert api.called("POST", "/review/2/op") == [{"op": "lead_approve", "args": {"username": "bob", "message": "Hi Bob, edited."}}]
    assert page.locator("[data-draft='alice']").count() == 1


@needs_ui
def test_skip_and_empty_state(browser):
    api = api_with_review()
    page = open_ui(browser, api, hash="review", width=1280)
    page.wait_for_selector("[data-draft='alice']")
    page.click("[data-draft='alice'] button:text-is('Skip')")
    page.wait_for_selector("[data-draft='alice']", state="detached")
    assert api.called("POST", "/review/1/op") == [{"op": "lead_skip", "args": {"username": "alice"}}]
    api.routes[r"GET /review"] = {"drafts": [], "not_here": []}
    page.reload()
    page.wait_for_selector("text=Nothing is waiting for you")
