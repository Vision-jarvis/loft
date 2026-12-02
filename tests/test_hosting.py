"""`pigeon host-init`: first-boot setup on a server, against the real desktop app and server (no browser)."""
import json

import pytest
from fastapi.testclient import TestClient

import pigeon.client as lc
import pigeon.engine as le
from pigeon import hosting
from pigeon.desktop import make_app
from tests.conftest import FP


@pytest.fixture
def stack(tmp_path, monkeypatch, server):
    ext = tmp_path / "built"
    ext.mkdir()
    (ext / "manifest.json").write_text(json.dumps({"name": "Pigeon", "version": "9.9.9"}))
    monkeypatch.setattr(lc, "HOME", tmp_path / "home")
    monkeypatch.setattr(lc, "CONFIG", tmp_path / "home" / "config.json")
    monkeypatch.setattr(le, "PROFILES", tmp_path / "home" / "profiles")
    monkeypatch.setattr(le, "new_fingerprint", lambda os_name="windows": dict(FP, os=os_name))
    monkeypatch.setenv("PIGEON_EXTENSION_GATE", "on")
    monkeypatch.setenv("PIGEON_EXTENSION_HOME", str(tmp_path / "installed"))
    monkeypatch.setenv("PIGEON_EXTENSION_SRC", str(ext))
    monkeypatch.setenv("PIGEON_MAX_LIVE_PROFILES", "10")
    t = TestClient(make_app(), base_url="http://127.0.0.1")
    t.headers["X-Pigeon"] = "1"
    return t, server


def run(t, server, **kw):
    logs = []
    out = hosting.bootstrap(t, server_url=server, email="owner@x.io", password="password1", team_name="Agency", log=logs.append,
                            sleep=lambda s: None, wait=1, **kw)
    return out, logs


def test_first_boot_makes_the_owner_installs_the_extension_and_creates_the_team_with_its_starter_account(stack):
    t, server = stack
    out, logs = run(t, server)
    assert not out["already"] and len(out["did"]) == 3
    assert any("created the owner account" in l for l in logs) and any("installed the Pigeon extension v9.9.9" in l for l in logs)
    st = t.get("/api/state").json()
    assert st["signed_in"] and [x["name"] for x in st["me"]["teams"]] == ["Agency"]
    assert [p["name"] for p in st["profiles"]] == ["My Reddit account"]  # the extension went in before the team, so the starter account exists
    assert t.get("/api/extension").json()["installed"] is True


def test_running_it_again_changes_nothing(stack):
    t, server = stack
    run(t, server)
    out, logs = run(t, server)
    assert out == {"did": [], "already": True} and logs == ["host-init: already set up"]
    st = t.get("/api/state").json()
    assert len(st["me"]["teams"]) == 1 and len(st["profiles"]) == 1


def test_a_restart_that_lost_the_apps_login_signs_back_in_instead_of_signing_up_again(stack):
    t, server = stack
    run(t, server)
    t.post("/api/logout")  # the app's own login is gone, the server still has the account and team
    out, logs = run(t, server)
    assert out["did"] == ["signed in as owner@x.io"]
    assert len(t.get("/api/state").json()["me"]["teams"]) == 1


def test_a_wrong_password_says_so_and_creates_nothing(stack):
    t, server = stack
    run(t, server)
    t.post("/api/logout")
    with pytest.raises(hosting.SetupError, match="Is the password right"):
        hosting.bootstrap(t, server_url=server, email="owner@x.io", password="not-the-password", sleep=lambda s: None, wait=1)
    assert t.get("/api/state").json()["signed_in"] is False


def test_first_boot_without_credentials_explains_what_to_set(stack):
    t, server = stack
    with pytest.raises(hosting.SetupError, match="PIGEON_OWNER_EMAIL"):
        hosting.bootstrap(t, server_url=server, sleep=lambda s: None, wait=1)


def test_no_extension_build_is_a_plain_error(stack, monkeypatch, tmp_path):
    from pigeon import extension
    t, server = stack
    monkeypatch.setenv("PIGEON_EXTENSION_SRC", str(tmp_path / "nothing"))
    monkeypatch.setattr(extension, "REPO_EXT", tmp_path / "no-repo")
    monkeypatch.setattr(extension, "__file__", str(tmp_path / "pigeon" / "extension.py"))
    with pytest.raises(hosting.SetupError, match="Pigeon extension"):
        run(t, server)


def test_waiting_for_an_app_that_never_comes_up_gives_up_with_the_reason():
    import httpx
    http = httpx.Client(base_url="http://127.0.0.1:9", timeout=0.2)
    with pytest.raises(hosting.SetupError, match="didn't come up"):
        hosting.wait_until_up(http, timeout=0.3, sleep=lambda s: None)


def test_main_reads_its_settings_from_the_environment(monkeypatch, capsys):
    monkeypatch.setattr(hosting, "bootstrap", lambda http, **k: (_ for _ in ()).throw(hosting.SetupError("nope")))
    assert hosting.main({"PIGEON_OWNER_EMAIL": "a@b.c"}) == 1
    assert "host-init: nope" in capsys.readouterr().out
