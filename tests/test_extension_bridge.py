"""Every Loft profile loads the Pigeon extension, and the agent drives pages through the Bridge's own injected copy of the same script.
Both in one page used to put TWO cursors on it. The Bridge now marks the page and the extension's copy stands down: one cursor, the Bridge's.

Real Camoufox with the real Firefox build of the extension installed, against the mock Reddit."""
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from pigeon.agent.bridge import Bridge
from tests.test_pigeon import HAVE, mock_reddit

ROOT = Path(__file__).parent.parent / "extension"
pytestmark = pytest.mark.skipif(not (HAVE and (ROOT / "package.json").exists() and shutil.which("npm")),
                                reason="needs Camoufox, extension/ installed, and npm")

CURSORS = "() => document.querySelectorAll('pigeon-cursor').length"


@pytest.fixture(scope="module")
def ext_dir():
    subprocess.run(["npm", "run", "build:firefox"], cwd=ROOT, check=True, capture_output=True, timeout=180)
    return ROOT / ".output" / "firefox-mv3"


@pytest.fixture
def page(ext_dir):
    from camoufox.sync_api import Camoufox
    prof = tempfile.mkdtemp()
    try:
        with Camoufox(headless=True, addons=[str(ext_dir)], persistent_context=True, user_data_dir=prof, main_world_eval=True) as ctx:
            seen = {"users": []}
            ctx.route("https://www.reddit.com/**", lambda r: mock_reddit(r, seen))
            p = ctx.new_page()
            p.errors = []
            p.on("pageerror", lambda e: p.errors.append(str(e)))
            yield p
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def wait_for_extension(p):
    for _ in range(60):
        if p.evaluate(CURSORS):
            return
        p.wait_for_timeout(500)
    raise AssertionError("the installed extension never put its cursor on the page")


def test_one_cursor_and_it_is_the_bridges_not_the_extensions(page):
    page.goto("https://www.reddit.com/r/saas/comments/p1/t1/")
    wait_for_extension(page)
    assert page.evaluate(CURSORS) == 1
    page.evaluate("() => document.querySelector('pigeon-cursor').setAttribute('data-from', 'extension')")  # tag the extension's own

    b = Bridge(page, pace=2)
    b.ready()
    assert page.evaluate(CURSORS) == 1, "two cursors on the page: the extension and the bridge both drew one"
    assert page.evaluate("() => document.querySelector('pigeon-cursor').getAttribute('data-from')") is None, "the extension's cursor is still there"


def test_the_bridge_drives_and_nothing_is_done_twice(page):
    page.goto("https://www.reddit.com/r/saas/comments/p1/t1/")
    wait_for_extension(page)
    b = Bridge(page, pace=2)
    b.ready()
    rp = b.cmd({"cmd": "readPost"})
    assert rp["post"]["author"] == "founder_amy" and len(rp["comments"]) == 2
    text = "Helpful comment, posted once."
    assert b.cmd({"cmd": "postComment", "text": text})["ok"]
    assert page.evaluate("mw:window.__log.comments") == [text]  # one comment, not two
    assert page.evaluate(CURSORS) == 1 and not page.errors


def test_a_page_load_brings_the_extension_back_until_the_bridge_takes_it_again(page):
    """A full load starts a fresh extension copy (its cursor returns); the bridge's next ready() takes the page again. Never two at rest."""
    page.goto("https://www.reddit.com/r/saas/comments/p1/t1/")
    wait_for_extension(page)
    b = Bridge(page, pace=2)
    b.ready()
    page.goto("https://www.reddit.com/r/saas/")
    wait_for_extension(page)
    b.ready()
    assert page.evaluate(CURSORS) == 1
