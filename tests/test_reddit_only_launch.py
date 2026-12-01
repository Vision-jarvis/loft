"""A real Loft launch (open_profile) enforces Reddit-only: the guard is installed on every browser it opens, for every tab.
The unit tests for the guard's rules are in test_reddit_extension.py; this is the whole thing in a real Camoufox."""
import http.server
import threading

import pytest

from pigeon import engine
from tests.test_pigeon import HAVE

pytestmark = pytest.mark.skipif(not HAVE, reason="needs the real Camoufox browser")


def test_a_real_launch_opens_reddit_and_refuses_everything_else(mk, tmp_path):
    from pigeon.engine import open_profile
    hits = []

    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html><body>NOT-REDDIT</body></html>")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    owner = mk()
    owner.register("o@x.io", "password1", "Owner")
    tid = owner.create_team("T")["id"]
    os_name = engine.host_os()
    pid = owner.create_profile(tid, name="a", os=os_name, fingerprint=engine.new_fingerprint(os_name), canvas=engine.default_canvas(os_name))["id"]
    logs = []
    try:
        with open_profile(owner, pid, headless=True, home=tmp_path, log=logs.append) as ctx:
            ctx.route("https://www.reddit.com/**", lambda r: r.fulfill(content_type="text/html", body="<html><body>FAKE-REDDIT</body></html>"))
            page = ctx.new_page()
            page.goto("https://www.reddit.com/r/saas/", wait_until="domcontentloaded")
            assert "FAKE-REDDIT" in page.content()                       # Reddit: allowed

            with pytest.raises(Exception):                                # anything else: refused, in this tab...
                page.goto(f"http://127.0.0.1:{srv.server_address[1]}/secret", wait_until="domcontentloaded", timeout=15000)
            second = ctx.new_page()                                       # ... and in every other tab
            with pytest.raises(Exception):
                second.goto(f"http://127.0.0.1:{srv.server_address[1]}/other", wait_until="domcontentloaded", timeout=15000)
            second.goto("about:blank")                                    # local pages are fine
    finally:
        srv.shutdown()
    assert hits == [], f"the non-Reddit server was reached: {hits}"
    assert any("Loft only opens Reddit" in m for m in logs), logs
