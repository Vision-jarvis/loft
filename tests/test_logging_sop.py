import shutil
import tempfile
from pathlib import Path
from fastapi.testclient import TestClient

from pigeon.server import create_app
from pigeon.logging_sop import DEFAULT_LOGGING_CONFIG, LOGGING_PRESETS, should_log_action
from pigeon.agent.state import State


def test_logging_sop_full_flow():
    d = Path(tempfile.mkdtemp(prefix="pigeon_sop_test_"))
    try:
        app = create_app(d, open_signup=True)
        tc = TestClient(app)

        # 1. Register Agency Owner
        r1 = tc.post("/auth/register", json={"email": "owner@agency.com", "password": "password123", "name": "Agency Owner"})
        assert r1.status_code == 200, r1.text
        owner_token = r1.json()["token"]
        owner_h = {"Authorization": f"Bearer {owner_token}"}

        # Create team
        rt = tc.post("/teams", json={"name": "Apex Agency"}, headers=owner_h)
        assert rt.status_code == 200, rt.text
        tid = rt.json()["id"]

        # 2. Check Default Logging Config (Standard SOP)
        rl = tc.get(f"/teams/{tid}/pigeon/logging", headers=owner_h)
        assert rl.status_code == 200, rl.text
        cfg = rl.json()["config"]
        assert cfg["preset"] == "standard"
        assert cfg["log_browse"] is True
        assert cfg["log_dwell"] is True
        assert cfg["log_upvote"] is True
        assert cfg["log_proxy"] is True
        assert cfg["log_fingerprint"] is False
        assert cfg["log_governor"] is True
        assert cfg["log_pause"] is False

        # 3. Test Presets Switching
        for p_name in ("full", "safety_only", "minimal", "standard"):
            r = tc.put(f"/teams/{tid}/pigeon/logging", json={"config": {"preset": p_name}}, headers=owner_h)
            assert r.status_code == 200, r.text
            cur = r.json()["config"]
            assert cur["preset"] == p_name
            assert cur["log_browse"] == LOGGING_PRESETS[p_name]["log_browse"]

        # Switch to full preset for emitting all event types
        tc.put(f"/teams/{tid}/pigeon/logging", json={"config": {"preset": "full"}}, headers=owner_h)

        # 4. Create Profile
        rp = tc.post(f"/teams/{tid}/profiles", json={"name": "Nintendo_France", "fingerprint": "cipher", "canvas": "noise"},
                     headers={"Authorization": f"Bearer {owner_token}", "X-Key-Epoch": "1"})
        assert rp.status_code == 200, rp.text
        pid = rp.json()["id"]

        # 5. Emit all 12 agency activity types
        events = [
            ("action.browse", "r/gaming (42 posts scanned)"),
            ("action.read", "r/gaming: New Zelda release date (dwell 55s)"),
            ("action.upvote", "post /r/gaming/comments/xyz123"),
            ("action.join", "r/AskReddit"),
            ("infra.proxy", "exit IP verified: 198.51.100.22 (FR)"),
            ("infra.fingerprint", "canvas noise and WebGL verified"),
            ("infra.session", "started on DESKTOP-AGENCY"),
            ("infra.error", "tab media decode warning on r/movies"),
            ("safety.governor", "daily cap 40 reached (40/40)"),
            ("safety.pause", "spacing pause 120s between DMs"),
            ("safety.ratelimit", "Reddit rate limit: paused for 6 hours"),
            ("safety.warmup", "warm-up Day 4 milestone: 18 DMs/day allowed"),
        ]

        for action, detail in events:
            r = tc.post(f"/teams/{tid}/audit", json={"action": action, "profile_id": pid, "detail": detail}, headers=owner_h)
            assert r.status_code == 200, f"Failed on {action}: {r.text}"
            assert r.json()["logged"] is True, f"Expected {action} to be logged in full mode"

        # 6. Verify Category Filtering via GET /teams/{tid}/audit
        r_actions = tc.get(f"/teams/{tid}/audit?category=actions", headers=owner_h)
        assert r_actions.status_code == 200
        assert len(r_actions.json()) == 4
        assert all(a["action"].startswith("action.") for a in r_actions.json())

        r_infra = tc.get(f"/teams/{tid}/audit?category=infra", headers=owner_h)
        assert r_infra.status_code == 200
        assert len(r_infra.json()) == 4
        assert all(a["action"].startswith("infra.") for a in r_infra.json())

        r_safety = tc.get(f"/teams/{tid}/audit?category=safety", headers=owner_h)
        assert r_safety.status_code == 200
        assert len(r_safety.json()) == 4
        assert all(a["action"].startswith("safety.") for a in r_safety.json())

        r_all = tc.get(f"/teams/{tid}/audit", headers=owner_h)
        assert r_all.status_code == 200
        assert len(r_all.json()) >= 14

        # 7. Switch to Safety Only SOP: verify action suppression
        tc.put(f"/teams/{tid}/pigeon/logging", json={"config": {"preset": "safety_only"}}, headers=owner_h)
        r_suppressed = tc.post(f"/teams/{tid}/audit", json={"action": "action.browse", "profile_id": pid, "detail": "r/science"}, headers=owner_h)
        assert r_suppressed.status_code == 200
        assert r_suppressed.json()["logged"] is False
        assert "suppressed" in r_suppressed.json()["reason"]

        r_allowed = tc.post(f"/teams/{tid}/audit", json={"action": "safety.governor", "profile_id": pid, "detail": "daily cap 50 reached"}, headers=owner_h)
        assert r_allowed.status_code == 200
        assert r_allowed.json()["logged"] is True

        # 8. Test State and CentralBrain integration
        st_path = d / "test_profile" / "pigeon.json"
        st = State(st_path)
        assert "logging_config" in st.settings
        st.settings["logging_config"] = {"preset": "safety_only", "log_browse": False, "log_governor": True}
        assert st.record_activity("action.browse", "should be skipped") is False
        assert st.record_activity("safety.governor", "quota checked") is True
        assert any("[safety.governor] quota checked" in l["msg"] for l in st.logs)

        # 9. Test Client helper methods
        from pigeon.client import Client
        c = Client(server="http://testserver", token=owner_token, transport=tc._transport)
        cfg_via_client = c.logging_config(tid)
        assert cfg_via_client["config"]["preset"] == "safety_only"

        # Update via client
        c.set_logging_config(tid, {"preset": "standard"})
        cfg_updated = c.logging_config(tid)
        assert cfg_updated["config"]["preset"] == "standard"

        # Post audit via client
        r_cli = c.post_audit(tid, "action.browse", profile_id=pid, detail="r/AskReddit")
        assert r_cli["logged"] is True

        # Category query via client
        aud_actions = c.audit(tid, category="actions")
        assert len(aud_actions) >= 5
        assert all(a["action"].startswith("action.") for a in aud_actions)

    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    test_logging_sop_full_flow()
    print("ALL LOGGING SOP TESTS PASSED!")


def test_old_database_gets_the_logging_column(tmp_path):
    """A database made before the logging SOP gains the column on startup, and opening it again doesn't fail."""
    import sqlite3
    from pigeon.storage import Database
    db_file = tmp_path / "old.db"
    con = sqlite3.connect(db_file)
    con.execute("CREATE TABLE pigeon_config(team_id INTEGER PRIMARY KEY, setup TEXT NOT NULL DEFAULT '', "
                "limits TEXT NOT NULL DEFAULT '{}', version INTEGER NOT NULL, updated REAL NOT NULL, updated_by INTEGER)")
    con.execute("INSERT INTO pigeon_config(team_id,version,updated) VALUES(1,3,0)")
    con.commit(); con.close()
    Database(str(db_file)); Database(str(db_file))
    cols = [r[1] for r in sqlite3.connect(db_file).execute("PRAGMA table_info(pigeon_config)")]
    assert "logging" in cols


def _owner(tmp_path):
    tc = TestClient(create_app(tmp_path, open_signup=True))
    tok = tc.post("/auth/register", json={"email": "o@x.io", "password": "password123"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    return tc, h, tc.post("/teams", json={"name": "T"}, headers=h).json()["id"]


def test_server_is_the_one_place_presets_and_labels_live(tmp_path):
    tc, h, tid = _owner(tmp_path)
    r = tc.get(f"/teams/{tid}/pigeon/logging", headers=h).json()
    assert [p["id"] for p in r["presets"]] == ["standard", "full", "safety_only", "minimal"]
    assert all(p["values"] == LOGGING_PRESETS[p["id"]] for p in r["presets"])
    keys = [o["key"] for g in r["groups"] for o in g["options"]]
    assert sorted(keys) == sorted(k for k in DEFAULT_LOGGING_CONFIG if k != "preset")
    for text in [g["title"] for g in r["groups"]] + [o["label"] for g in r["groups"] for o in g["options"]] + [p["label"] for p in r["presets"]]:
        assert text[0].isupper() and text[1:] == text[1:].lower() or "Reddit" in text, f"sentence case: {text!r}"
    blob = " ".join([g["title"] for g in r["groups"]] + [o["label"] + " " + o["description"] for g in r["groups"] for o in g["options"]]
                    + [p["label"] for p in r["presets"]]).lower()
    for jargon in ("governor", "dom ", "webgl", "micro-event", "stealth", "sop", "dwell"):
        assert jargon not in blob, f"plain words, not {jargon!r}"


def test_no_preset_hides_safety_events_and_old_stealth_becomes_minimal():
    safety = [k for k in ("log_governor", "log_ratelimit", "log_warmup", "log_errors", "log_session")]
    for name, values in LOGGING_PRESETS.items():
        assert all(values[k] for k in safety), f"{name} must keep DM limits, rate limits, warm-up, errors and sessions"
    from pigeon.logging_sop import normalize_logging_config
    assert normalize_logging_config({"preset": "stealth"})["preset"] == "minimal"


def test_counts_cover_the_whole_history_not_one_page(tmp_path):
    tc, h, tid = _owner(tmp_path)
    tc.put(f"/teams/{tid}/pigeon/logging", json={"config": {"preset": "full"}}, headers=h)
    for i in range(230):
        tc.post(f"/teams/{tid}/audit", json={"action": "action.browse", "detail": f"r/a{i}"}, headers=h)
    for i in range(3):
        tc.post(f"/teams/{tid}/audit", json={"action": "safety.ratelimit", "detail": "x"}, headers=h)
    c = tc.get(f"/teams/{tid}/audit/counts", headers=h).json()
    assert c["actions"] == 230 and c["safety"] == 3 and c["infra"] == 0
    assert c["all"] == c["actions"] + c["safety"] + c["team"] and c["team"] >= 1  # team.created etc.


def test_on_a_team_the_teams_setting_decides_not_the_agents_copy(tmp_path):
    sent = []

    class Central:
        def log_activity(self, action, detail=""):
            sent.append(action)
            return True  # the server logged it under the team's setting

    st = State(tmp_path / "pigeon.json")
    st.settings["logging_config"] = {"preset": "minimal"}  # this copy would drop browsing
    assert st.record_activity("action.browse", "r/x", central=Central()) is True
    assert sent == ["action.browse"], "the event reaches the server, which applies the team's setting"
    assert st.record_activity("action.browse", "r/x") is False, "with no team, the local setting still applies"
