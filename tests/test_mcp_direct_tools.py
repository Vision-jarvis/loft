"""The direct tools in mcp_server.py (browse, read, post, DM, screenshots): Reddit-only, no-send and file-read limits.
These never launch a browser: every case here is refused or previewed before one would start."""
import asyncio
import json

import pytest

from pigeon import mcp_server as m


def call(name, args):
    res = asyncio.run(m.server.call_tool(name, args))
    return json.loads(res.content[0].text)


@pytest.fixture(autouse=True)
def reset_send():
    m.SEND_ENABLED = True
    yield
    m.SEND_ENABLED = True


def test_threads_and_comments_must_be_on_reddit():
    for url in ("https://example.com/x", "https://reddit.com.evil.io/r/x", "file:///etc/passwd"):
        assert "only opens Reddit" in call("read_reddit_thread", {"url": url})["error"]
        assert "only opens Reddit" in call("post_reddit_comment", {"thread_url": url, "comment_text": "hi"})["error"]
    ok = call("post_reddit_comment", {"thread_url": "https://www.reddit.com/r/x/comments/1/", "comment_text": "hi"})
    assert ok["mode"] == "dry_run"


def test_feed_and_dm_inputs_are_checked():
    assert not call("browse_reddit_feed", {"subreddit": "../../etc", "sort": "hot"})["ok"]
    assert not call("browse_reddit_feed", {"subreddit": "webdev", "sort": "x?y=1"})["ok"]
    assert not call("send_reddit_dm", {"recipient": "a/../b", "message": "hi"})["ok"]
    assert call("send_reddit_dm", {"recipient": "u/Curious-Mind9401", "message": "hi"})["preview"]["recipient"] == "Curious-Mind9401"


def test_no_send_refuses_live_comments_and_dms_but_not_previews():
    m.SEND_ENABLED = False
    live = call("post_reddit_comment", {"thread_url": "https://www.reddit.com/r/x/comments/1/", "comment_text": "hi", "dry_run": False})
    assert not live["ok"] and "no-send" in live["error"]
    assert "no-send" in call("send_reddit_dm", {"recipient": "someone", "message": "hi", "dry_run": False})["error"]
    assert call("send_reddit_dm", {"recipient": "someone", "message": "hi"})["mode"] == "dry_run"


def test_screenshot_reader_only_reads_images_in_the_working_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ok.png").write_bytes(b"\x89PNG" + b"0" * 200)
    (tmp_path / ".env").write_text("SECRET=1")
    secret = tmp_path.parent / "outside.png"
    secret.write_bytes(b"x" * 10)
    assert call("get_proof_screenshot", {"image_path": "ok.png"})["ok"] is True
    for bad in (".env", str(secret), "/etc/passwd", "../outside.png", str(tmp_path / ".env")):
        r = call("get_proof_screenshot", {"image_path": bad})
        assert not r["ok"] and "Only image files" in r["error"], bad


# ---- the direct tools obey the same limits as the agent ----
@pytest.fixture
def profile(tmp_path, monkeypatch):
    """A standalone profile folder with the agent's limits file in it, always open hours and no warm-up so only the caps matter."""
    from pigeon.agent.state import State
    root = tmp_path / "prof"
    root.mkdir()
    monkeypatch.setattr(m, "DEFAULT_PROFILE_DIR", root)
    st = State(root / "pigeon.json")
    st.settings.update(active_start=0, active_end=24, warmup=False, daily_dm_cap=2, comments_per_day=2, min_gap_sec=0, max_gap_sec=0)
    st.save()
    return root, st


LIVE_DM = {"recipient": "someone_new", "message": "hello", "dry_run": False}
LIVE_COMMENT = {"thread_url": "https://www.reddit.com/r/x/comments/1/", "comment_text": "hi", "dry_run": False}


def test_a_live_dm_past_the_daily_cap_is_held_before_any_browser(profile):
    root, st = profile
    st.get_daily()["count"] = 2
    st.save()
    r = call("send_reddit_dm", LIVE_DM)
    assert not r["ok"] and "Held by the account's limits" in r["error"] and "cap" in r["error"].lower()


def test_a_live_dm_is_held_while_paused_and_never_goes_twice(profile):
    from pigeon.agent import governor
    root, st = profile
    governor.pause_for(st, 3600)
    assert "Held by the account's limits" in call("send_reddit_dm", LIVE_DM)["error"]
    st.get_daily()["paused_until"] = 0
    st.contacted["someone_new"] = 1.0
    st.save()
    assert "already messaged" in call("send_reddit_dm", LIVE_DM)["error"]


def test_limits_that_pass_let_the_call_reach_the_browser_step(profile):
    """No profile_meta.json here, so getting past the limits fails at loading the profile: proof the limits were the only thing that stopped the cases above."""
    with pytest.raises(Exception):
        call("send_reddit_dm", LIVE_DM)
    with pytest.raises(Exception):
        call("post_reddit_comment", LIVE_COMMENT)


def test_a_live_comment_past_the_daily_comment_cap_is_held(profile):
    root, st = profile
    st.get_daily()["comments"] = 2
    st.save()
    r = call("post_reddit_comment", LIVE_COMMENT)
    assert not r["ok"] and "daily comment cap" in r["error"]


def test_previews_say_whether_a_live_send_would_be_held_right_now(profile):
    root, st = profile
    assert call("send_reddit_dm", {"recipient": "someone_new", "message": "hi"})["limits"]["ok"] is True
    st.get_daily()["count"] = 2
    st.save()
    lim = call("send_reddit_dm", {"recipient": "someone_new", "message": "hi"})["limits"]
    assert lim["ok"] is False and "cap" in lim["reason"].lower()


def test_a_preview_creates_nothing_when_the_profile_folder_doesnt_exist(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "DEFAULT_PROFILE_DIR", tmp_path / "nowhere")
    assert call("post_reddit_comment", {"thread_url": "https://www.reddit.com/r/x/comments/1/", "comment_text": "hi"})["mode"] == "dry_run"
    assert not (tmp_path / "nowhere").exists()


# ---- ...and the team's SHARED pool (all accounts), not just this account's own caps ----
class FakeTeam:
    """Stands in for the central brain: what the server would answer to a claim, and what it was told afterwards."""
    def __init__(self, answer=None, summary=None):
        from pigeon.agent.central import Claim
        self.Claim, self.answer, self.claims, self.finished = Claim, answer, [], []
        self._summary = summary or {"limits": {"team_dm_per_day": 10, "team_comment_per_day": 5}, "last_24h": {"dm": 4, "comment": 5, "post": 0}}

    def claim(self, kind, target, **fields):
        self.claims.append((kind, target, fields))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer or self.Claim(True, id=len(self.claims))

    def finish(self, claim, status, error=""):
        self.finished.append((claim.id, status, error))

    def summary(self, days=1):
        return self._summary


@pytest.fixture
def team(profile, monkeypatch):
    from pigeon import shared
    root, _ = profile
    (root / "profile_meta.json").write_text(json.dumps({"id": 7, "team_id": 3}))
    t = FakeTeam()
    monkeypatch.setattr(shared, "brain", lambda info=None, profile_id=None: t)
    ran = []
    monkeypatch.setattr(m, "_live_dm", lambda *a: ran.append(("dm", a)) or {"ok": True})
    monkeypatch.setattr(m, "_live_comment", lambda *a: ran.append(("comment", a)) or {"ok": True})
    return t, ran


def test_a_live_dm_is_claimed_with_the_team_first_and_reported_done(team):
    t, ran = team
    assert call("send_reddit_dm", LIVE_DM)["ok"]
    assert t.claims[0][:2] == ("dm", "someone_new") and ran and t.finished == [(1, "done", "")]


def test_a_live_comment_is_claimed_with_its_subreddit(team):
    t, ran = team
    assert call("post_reddit_comment", LIVE_COMMENT)["ok"]
    kind, target, fields = t.claims[0]
    assert kind == "comment" and fields["subreddit"] == "x" and t.finished[0][1] == "done"


def test_the_shared_limit_stops_a_direct_dm_before_any_browser(team):
    from pigeon.agent.central import Claim
    t, ran = team
    t.answer = Claim(False, limit={"scope": "team", "kind": "dm", "cap": 10, "used": 10})
    r = call("send_reddit_dm", LIVE_DM)
    assert not r["ok"] and "shared limit" in r["error"] and "10/10" in r["error"] and not ran and not t.finished


def test_the_shared_limit_stops_a_direct_comment_and_so_does_a_teammate_having_it(team):
    from pigeon.agent.central import Claim
    t, ran = team
    t.answer = Claim(False, limit={"scope": "team", "kind": "comment", "cap": 5, "used": 5})
    assert "shared limit" in call("post_reddit_comment", LIVE_COMMENT)["error"]
    t.answer = Claim(False, existing={"profile": "acct-2", "status": "done", "at": 1})
    r = call("post_reddit_comment", LIVE_COMMENT)
    assert not r["ok"] and "acct-2" in r["error"] and not ran


def test_if_the_team_cant_be_asked_nothing_is_sent(team):
    from pigeon.agent.central import Unreachable
    t, ran = team
    t.answer = Unreachable("central brain unreachable: down")
    r = call("send_reddit_dm", LIVE_DM)
    assert not r["ok"] and "Not sending" in r["error"] and not ran


def test_a_failed_send_is_reported_failed_so_the_slot_isnt_counted_as_done(team, monkeypatch):
    t, ran = team
    monkeypatch.setattr(m, "_live_dm", lambda *a: {"ok": False, "error": "Chat is not enabled"})
    assert not call("send_reddit_dm", LIVE_DM)["ok"]
    assert t.finished == [(1, "failed", "Chat is not enabled")]


def test_without_a_team_only_the_accounts_own_limits_apply(profile, monkeypatch):
    from pigeon import shared
    root, _ = profile
    (root / "profile_meta.json").write_text(json.dumps({"id": 7}))
    monkeypatch.setattr(shared, "brain", lambda info=None, profile_id=None: None)
    monkeypatch.setattr(m, "_live_dm", lambda *a: {"ok": True})
    assert call("send_reddit_dm", LIVE_DM)["ok"]
    assert shared.usage(None)["shared"] is False


def test_the_preview_and_the_tool_show_how_much_of_the_pool_is_left(team):
    t, _ = team
    pool = call("send_reddit_dm", {"recipient": "someone_new", "message": "hi"})["limits"]["shared"]
    assert pool["dm"] == {"used": 4, "cap": 10, "left": 6} and pool["comment"]["left"] == 0 and pool["post"]["cap"] is None
