"""The team's activity log settings (Settings > Activity log) and the Activity history filters.

The settings page shows what the server sends (pigeon/logging_sop.py), so the wording and presets live in one place.
The history's filter counts cover the whole history, and each filter asks the server rather than filtering one loaded page.

Run:  cd web && npm run build && cd .. && uv run pytest tests/test_activity_log_ui.py
"""
import re

from pigeon.logging_sop import DEFAULT_LOGGING_CONFIG, LOGGING_PRESETS, logging_options
from tests.ux_harness import SETTINGS_WIN, FakeApi, browser, needs_ui, open_settings, open_ui, state  # noqa: F401

pytestmark = [needs_ui]


def api_with_logging():
    api = FakeApi(state())
    api.routes[r"GET /logging"] = {"config": dict(DEFAULT_LOGGING_CONFIG), **logging_options()}
    api.routes[r"PUT /logging"] = lambda body, m: {"ok": True, "config": body["config"]}
    return api


def pane(page):
    return page.inner_text(f"{SETTINGS_WIN} [data-settings-section]:visible")


def test_settings_page_is_plain_and_comes_from_the_server(browser):
    page = open_ui(browser, api_with_logging())
    open_settings(page, "Activity log")
    page.wait_for_selector(f"{SETTINGS_WIN} #log_preset")
    text = pane(page)
    for label in [o["label"] for g in logging_options()["groups"] for o in g["options"]]:
        assert label in text, f"{label!r} comes from the server"
    for jargon in ("SOP", "Governor", "DOM", "WebGL", "Micro", "Stealth", "Loading"):
        assert jargon not in text, f"no {jargon!r}"
    opts = page.eval_on_selector_all(f"{SETTINGS_WIN} #log_preset option", "els => els.map(e => e.textContent)")
    assert opts == [p["label"] for p in logging_options()["presets"]]
    assert page.is_disabled(f"{SETTINGS_WIN} button:text-is('Save')"), "nothing to save until something changes"


def test_preset_then_save_sends_the_preset_values(browser):
    api = api_with_logging()
    page = open_ui(browser, api)
    open_settings(page, "Activity log")
    page.select_option(f"{SETTINGS_WIN} #log_preset", "full")
    page.click(f"{SETTINGS_WIN} button:text-is('Save')")
    page.wait_for_selector("text=Activity log settings saved for the team")
    assert api.called("PUT", "/logging") == [{"config": LOGGING_PRESETS["full"]}]
    assert page.is_disabled(f"{SETTINGS_WIN} button:text-is('Save')")


def test_one_switch_makes_it_custom_and_discard_undoes_it(browser):
    page = open_ui(browser, api_with_logging())
    open_settings(page, "Activity log")
    page.click(f"{SETTINGS_WIN} [role=switch][aria-label='Upvotes']")
    assert page.input_value(f"{SETTINGS_WIN} #log_preset") == "custom"
    page.click(f"{SETTINGS_WIN} button:text-is('Discard')")
    assert page.input_value(f"{SETTINGS_WIN} #log_preset") == "standard"


def test_a_failed_save_says_so_once(browser):
    api = api_with_logging()
    api.routes[r"PUT /logging"] = (500, {"detail": "database is locked"})
    page = open_ui(browser, api)
    open_settings(page, "Activity log")
    page.select_option(f"{SETTINGS_WIN} #log_preset", "full")
    page.click(f"{SETTINGS_WIN} button:text-is('Save')")
    page.wait_for_selector("text=Couldn't save")
    page.wait_for_timeout(300)
    assert page.locator("text=database is locked").count() == 1, "one error, in the toast, not a box as well"


def test_history_counts_are_for_everything_and_filters_ask_the_server(browser):
    api = FakeApi(state())
    api.routes[r"GET /overview"] = dict(profiles=1, members=1, members_without_key=[], running=[], bytes=0, versions=0, open_invites=0,
                                        key_epoch=1, rotating=False, last_rotation=None, recent=[])
    api.routes[r"GET /audit/counts"] = {"all": 5432, "actions": 5000, "infra": 12, "safety": 420, "team": 0}
    api.routes[r"GET /audit\?category=safety"] = [dict(at=1_700_000_000, email="owner@x.io", action="safety.ratelimit", detail="paused for 6 hours")]
    api.routes[r"GET /audit"] = [dict(at=1_700_000_000, email="owner@x.io", action="action.browse", detail="r/saas")]
    page = open_ui(browser, api, hash="activity")
    page.wait_for_selector("main >> text=browsed r/saas")
    page.wait_for_selector("main button[aria-pressed]:has-text('5,432')")
    page.click("main button[aria-pressed]:has-text('Limits and safety')")
    page.wait_for_selector("main >> text=was slowed down by Reddit: paused for 6 hours")
    assert "GET /audit?category=safety" in api.urls
    assert "browsed r/saas" not in page.inner_text("main")
    dialog = page.inner_html("main")
    assert not re.search(r"(emerald|purple|blue)-\d|text-\[\d+px\]|bg-surface", dialog), "colour tokens and the type scale only"


def test_one_entry_per_open_and_no_proxy_address(browser):
    api = FakeApi(state())
    api.routes[r"GET /audit/counts"] = {"all": 2, "actions": 0, "infra": 2, "safety": 0, "team": 0}
    api.routes[r"GET /audit"] = [dict(at=1_700_000_000, email="o@x.io", action="infra.proxy", detail="proxy http://9.9.9.9:3128"),
                                 dict(at=1_700_000_000, email="o@x.io", action="infra.proxy", detail="US home")]
    page = open_ui(browser, api, hash="activity")
    page.wait_for_selector("main >> text=checked the proxy US home")
    assert "9.9.9.9" not in page.inner_text("main"), "an older entry that held the address doesn't show it"


def test_the_engine_records_opening_once():
    import inspect
    import pigeon.engine as le
    src = inspect.getsource(le)
    assert '"infra.session"' not in src, "the server already records opened/closed; the engine doesn't add a second entry"
    assert "info['proxy'].get('server'" not in src and 'info["proxy"].get("server"' not in src.split("infra.proxy")[1][:120]
