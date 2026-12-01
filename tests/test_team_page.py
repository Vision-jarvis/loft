"""Team: members and invites, cloud runners and the activity log settings on one page. Sidebar Team (1 click), then a tab (2).

Run:  cd web && npm run build && cd .. && uv run pytest tests/test_team_page.py
"""
from tests.ux_harness import SETTINGS_WIN, FakeApi, browser, needs_ui, open_team, open_ui, state  # noqa: F401

pytestmark = [needs_ui]
TABS = ["Members", "Cloud runners", "Activity log"]
tabs = lambda page: [t.strip() for t in page.locator("main [role=tab]").all_inner_texts()]


def test_team_is_in_the_sidebar_and_has_every_team_tab(browser):
    page = open_ui(browser, FakeApi(state()), width=1280)
    nav = [t.strip() for t in page.locator("nav[aria-label='Pages'] button").all_inner_texts()]
    assert nav == ["Accounts", "Review", "Overview", "Activity", "Team"], nav
    open_team(page)
    assert tabs(page) == TABS
    assert "Invite someone as" in page.inner_text("main"), "Members is the first tab"
    open_team(page, "Activity log")
    assert page.evaluate("location.hash") == "#team/logging"


def test_members_see_the_team_page_but_not_owner_pages(browser):
    st = state()
    st["role"] = "member"
    st["me"]["teams"][0]["role"] = "member"
    page = open_ui(browser, FakeApi(st), width=1280)
    nav = [t.strip() for t in page.locator("nav[aria-label='Pages'] button").all_inner_texts()]
    assert nav == ["Accounts", "Review", "Team"], nav
    open_team(page)
    assert "Only owners and admins can invite people or change roles" in page.inner_text("main")


def test_old_links_land_on_the_team_page(browser):
    for h, tab in (("team", "Members"), ("settings/members", "Members"), ("settings/runners", "Cloud runners"),
                   ("settings/logging", "Activity log")):
        page = open_ui(browser, FakeApi(state()), hash=h, width=1280)
        page.wait_for_selector(f"main [role=tab][aria-selected=true]:has-text('{tab}')")
        assert page.locator(SETTINGS_WIN).count() == 0


def test_invite_hint_does_not_talk_about_the_encryption_key(browser):
    api = FakeApi(state())
    api.routes[r"POST /invite"] = lambda b, m: {"code": "abc123.KEY", "role": b["role"]}
    page = open_ui(browser, api, hash="team/members", width=1280)
    page.click("button:text-is('Create invite')")
    page.wait_for_selector("text=abc123.KEY")
    text = page.inner_text("main")
    assert "encryption key" not in text and "part after the dot" not in text and "Send it privately" in text


def test_narrow_screen_team_page_fits(browser):
    page = open_ui(browser, FakeApi(state()), width=390, height=844)
    open_team(page, "Cloud runners")
    assert page.evaluate("document.documentElement.scrollWidth - window.innerWidth") <= 0
