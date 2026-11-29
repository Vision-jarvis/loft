"""The team switcher in the sidebar: a real menu (not the browser's grey dropdown) listing your teams, plus joining another
team with an invite code and creating a new one.

Run:  cd web && npm run build && cd .. && uv run pytest tests/test_team_switcher.py
"""
from tests.ux_harness import FakeApi, browser, needs_ui, open_ui, state  # noqa: F401

pytestmark = [needs_ui]


def two_teams():
    st = state()
    st["me"]["teams"] = [dict(id=1, name="Agency", role="owner"), dict(id=2, name="Bea's shop", role="member")]
    return FakeApi(st)


def test_switcher_is_a_menu_with_every_team(browser):
    api = two_teams()
    page = open_ui(browser, api, width=1280)
    assert page.locator("aside select[aria-label='Team']").count() == 0, "no native select"
    btn = page.locator("button[aria-label='Switch team']")
    assert "Agency" in btn.inner_text() and "Owner" in btn.inner_text()
    btn.click()
    items = page.locator("[role=menuitemradio]").all_inner_texts()
    assert any("Agency" in t for t in items) and any("Bea's shop" in t for t in items)
    assert page.get_attribute("[role=menuitemradio]:has-text('Agency')", "aria-checked") == "true"
    page.click("[role=menuitemradio]:has-text(\"Bea's shop\")")
    page.wait_for_timeout(300)
    assert api.called("POST", "/team/2") == [None]


def test_join_another_team_with_an_invite_code(browser):
    api = two_teams()
    page = open_ui(browser, api, width=1280)
    page.click("button[aria-label='Switch team']")
    page.click("[role=menuitem]:has-text('Join a team')")
    page.wait_for_selector("[role=dialog] >> text=Join a team")
    assert page.is_disabled("[role=dialog] button[type=submit]")
    page.fill("#join_code", "  abc.def.key  ")
    page.click("[role=dialog] button[type=submit]")
    page.wait_for_selector("[role=dialog]", state="detached")
    assert api.called("POST", "/join") == [{"code": "abc.def.key"}]


def test_create_a_team(browser):
    api = two_teams()
    page = open_ui(browser, api, width=1280)
    page.click("button[aria-label='Switch team']")
    page.click("[role=menuitem]:has-text('Create a team')")
    page.fill("#new_team", "Second agency")
    page.click("[role=dialog] button[type=submit]")
    page.wait_for_selector("[role=dialog]", state="detached")
    assert api.called("POST", "/teams") == [{"name": "Second agency"}]


def test_a_bad_code_keeps_the_dialog_open(browser):
    api = two_teams()
    api.routes[r"POST /join"] = (400, {"detail": "That invite code isn't valid."})
    page = open_ui(browser, api, width=1280)
    page.click("button[aria-label='Switch team']")
    page.click("[role=menuitem]:has-text('Join a team')")
    page.fill("#join_code", "nope")
    page.click("[role=dialog] button[type=submit]")
    page.wait_for_selector("[role=dialog] >> text=That invite code isn't valid.")
