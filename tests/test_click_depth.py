"""The 2-click rule: from the Accounts home screen, every action is reachable in at most two clicks (typing, a confirm dialog and the
final submit don't count). Each path below lists the clicks; the test clicks exactly those and checks the target is on screen.

Run:  cd web && npm run build && cd .. && uv run pytest tests/test_click_depth.py
"""
import pytest

from pigeon.logging_sop import DEFAULT_LOGGING_CONFIG, logging_options
from tests.ux_harness import FakeApi, browser, needs_ui, open_ui, profile, state  # noqa: F401

pytestmark = [needs_ui]

ROW = "[data-account='Alpha']"
MORE = "button[aria-label='More for Alpha']"
# action -> (clicks, a selector that is visible once you've arrived)
PATHS = {
    "open a browser": ([f"{ROW} button:text-is('Open browser')"], None),
    "connect Reddit": ([f"{ROW} button[data-reddit]"], None),
    "add or edit a proxy": ([f"{ROW} button[data-proxy]"], "#px_host"),
    "rename an account": ([f"{ROW} button[aria-label='Rename Alpha']"], "#rename_1"),
    "edit an account": ([MORE, "[role=menuitem]:text-is('Edit')"], "#e_name"),
    "share an account": ([MORE, "[role=menuitem]:text-is('Share')"], "[role=dialog]"),
    "delete an account": ([MORE, "[role=menuitem]:text-is('Delete account')"], "[role=alertdialog]"),
    "review messages": (["nav[aria-label='Pages'] button:has-text('Review')"], "main h1:text-is('Review')"),
    "see the activity": (["nav[aria-label='Pages'] button:has-text('Activity')"], "main h1:text-is('Activity')"),
    "overview": (["nav[aria-label='Pages'] button:has-text('Overview')"], "main h1:text-is('Overview')"),
    "invite someone / members": (["nav[aria-label='Pages'] button:has-text('Team')"], "main >> text=Invite someone as"),
    "cloud runners": (["nav[aria-label='Pages'] button:has-text('Team')", "main [role=tab]:has-text('Cloud runners')"], "#r_name"),
    "activity log settings": (["nav[aria-label='Pages'] button:has-text('Team')", "main [role=tab]:has-text('Activity log')"], "#log_preset"),
    "switch, join or create a team": (["button[aria-label='Switch team']", "[role=menuitem]:has-text('Join a team')"], "#join_code"),
    "settings": (["button[aria-label='Account menu']", "[role=menuitem]:text-is('Settings')"], "[role=dialog] >> text=Personal"),
    "appearance (light / dark)": (["button[aria-label='Account menu']", "[role=menuitem]:text-is('Appearance')"], "[role=dialog] >> text=Dark"),
    "automation API key": (["button[aria-label='Account menu']", "[role=menuitem]:text-is('Automation API')"], "[role=dialog] >> text=X-API-Key"),
    "sign out": (["button[aria-label='Account menu']", "[role=menuitem]:text-is('Sign out')"], None),
}


def api():
    a = FakeApi(state(profiles=[profile(1, "Alpha", version=1, reddit={"signed_in": False, "user": None})], runners=[dict(id=3, name="Box", url="https://box:4420")]))
    a.routes[r"GET /apikey"] = {"key": "k" * 20, "base": "http://127.0.0.1:4472/v1"}
    a.routes[r"GET /review"] = {"drafts": [], "not_here": []}
    a.routes[r"GET /logging"] = {"config": dict(DEFAULT_LOGGING_CONFIG), **logging_options()}
    return a


@pytest.mark.parametrize("action", list(PATHS))
def test_every_action_is_within_two_clicks(browser, action):
    clicks, arrived = PATHS[action]
    assert len(clicks) <= 2, f"{action}: {len(clicks)} clicks"
    page = open_ui(browser, api(), width=1280)
    page.wait_for_selector(ROW)
    for sel in clicks:
        page.click(sel)
    if arrived:
        page.wait_for_selector(arrived, timeout=8000)


def test_nothing_important_is_hover_only(browser):
    page = open_ui(browser, api(), width=1280)
    page.wait_for_selector(ROW)
    op = page.eval_on_selector(f"{ROW} button[aria-label='Rename Alpha']", "e => getComputedStyle(e).opacity")
    assert float(op) > 0.5, "the rename pencil is visible without hovering"
    for sel in ("button:text-is('Open browser')", "button[data-reddit]", "button[data-proxy]"):
        assert page.locator(f"{ROW} {sel}").count() == 1, sel


def test_delete_asks_first_and_then_deletes(browser):
    a = api()
    page = open_ui(browser, a, width=1280)
    page.click(MORE)
    page.click("[role=menuitem]:text-is('Delete account')")
    assert "Delete Alpha" in page.inner_text("[role=alertdialog]")
    page.click("[role=alertdialog] button:text-is('Delete account')")
    page.wait_for_timeout(300)
    assert a.called("DELETE", "/profiles/1")
