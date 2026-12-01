"""Settings: a floating window opened from the account menu at the bottom of the sidebar (Settings / Sign out). Sections on the
left, one pane at a time: just the personal and this-computer settings. The team (members, runners, activity log) is the
Team page in the sidebar.

Run:  cd web && npm run build && cd .. && uv run pytest tests/test_settings_ui.py
"""
from tests.ux_harness import SETTINGS_WIN, FakeApi, browser, close_settings, needs_ui, open_settings, open_ui, state  # noqa: F401

pytestmark = [needs_ui]

ALL = ["Personal", "Appearance", "Automation API"]  # the team sections moved to the Team page; AI key and Security and backups removed on request
pane = lambda page: page.inner_text(f"{SETTINGS_WIN} [data-settings-section]:visible")
names = lambda page: [t.strip() for t in page.locator(f"{SETTINGS_WIN} [role=tab]").all_inner_texts()]


def test_user_menu_opens_each_settings_section_directly_and_signs_out(browser):
    api = FakeApi(state())
    page = open_ui(browser, api)
    page.click("button[aria-label='Account menu']")
    assert [t.strip() for t in page.locator("[role=menuitem]").all_inner_texts()] == ["Settings", "Appearance", "Automation API", "Sign out"]
    page.click("[role=menuitem]:has-text('Appearance')")
    page.wait_for_selector(f"{SETTINGS_WIN} [data-settings-section]:visible h2:text-is('Appearance')")
    close_settings(page)
    page.click("button[aria-label='Account menu']")
    page.click("[role=menuitem]:has-text('Sign out')")
    page.wait_for_timeout(300)
    assert api.called("POST", "/logout")


def test_settings_is_a_floating_window_over_the_page(browser):
    page = open_ui(browser, FakeApi(state()))
    open_settings(page)
    assert page.is_visible("main h1:text-is('Accounts')"), "the page stays underneath"
    box = page.locator(SETTINGS_WIN).bounding_box()
    assert box["width"] < 1280 and box["height"] < 900, "a window, not a page"
    close_settings(page)
    assert page.evaluate("location.hash") == "#accounts" or page.evaluate("location.hash") == ""


def test_sections_one_at_a_time(browser):
    api = FakeApi(state())
    api.routes["GET /apikey"] = {"key": "k" * 20, "base": "http://127.0.0.1:4472/v1"}
    page = open_ui(browser, api)
    open_settings(page)
    assert names(page) == ALL
    open_settings(page, "Appearance")
    assert "Dark" in pane(page) and "X-API-Key" not in pane(page)
    open_settings(page, "Automation API")
    page.wait_for_selector(f"{SETTINGS_WIN} [data-settings-section] >> text=X-API-Key")
    assert page.evaluate("location.hash") == "#settings/automation"


def test_theme_choice_applies_and_persists(browser):
    page = open_ui(browser, FakeApi(state()), hash="settings/appearance")
    page.wait_for_selector(f"{SETTINGS_WIN} [data-settings-section] h2:text-is('Appearance')")
    page.click(f"{SETTINGS_WIN} label:has-text('Dark')")
    assert page.evaluate("document.documentElement.dataset.theme") == "dark"
    bg = page.evaluate("getComputedStyle(document.body).backgroundColor")
    page.reload()
    page.wait_for_selector(SETTINGS_WIN)
    assert page.evaluate("document.documentElement.dataset.theme") == "dark", "remembered after reload"
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == bg
    page.click(f"{SETTINGS_WIN} label:has-text('Light')")
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(255, 255, 255)"


def test_removed_sections_stay_gone(browser):
    page = open_ui(browser, FakeApi(state()), hash="settings/security")  # an old link falls back to the first section
    page.wait_for_selector(f"{SETTINGS_WIN} [data-settings-section]:visible h2:text-is('Personal')")
    assert "AI key" not in names(page) and "Security and backups" not in names(page)


# ---------------------------------------------------------------- Personal: edit your name; the team row shows just the team
def test_personal_name_is_editable_and_team_shows_only_its_name(browser):
    api = FakeApi(state())
    api.routes["PATCH /me"] = lambda b, m: {"ok": True, "name": b["name"]}
    page = open_ui(browser, api, hash="settings/profile")
    page.wait_for_selector(f"{SETTINGS_WIN} [data-settings-section]:visible h2:text-is('Personal')")
    text = pane(page)
    assert "Agency" in text and "Owner" not in text.split("Team", 1)[1].split("This computer")[0], "team row: name only, no role"
    page.click(f"{SETTINGS_WIN} button[aria-label='Edit name']")
    page.fill("#settings_name", "  Aman P  ")
    page.press("#settings_name", "Enter")
    page.wait_for_timeout(300)
    assert api.called("PATCH", "/me") == [{"name": "Aman P"}]
    # empty names aren't sent; Escape cancels
    page.click(f"{SETTINGS_WIN} button[aria-label='Edit name']")
    page.fill("#settings_name", "   ")
    page.press("#settings_name", "Enter")
    assert "Enter a name" in pane(page)
    page.press("#settings_name", "Escape")
    assert page.locator("#settings_name").count() == 0 and page.is_visible(SETTINGS_WIN), "Escape cancels the edit, not the window"
    assert len(api.called("PATCH", "/me")) == 1
