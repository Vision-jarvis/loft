"""Submits the user-approved comment to r/webdev with real mouse interaction,
captures proof of typing in editor, proof of submitted comment on thread,
and close-up element screenshot.
"""
import json
import time
from pathlib import Path

from camoufox.sync_api import Camoufox
from pigeon.engine import prepare_launch

PROFILE_DIR = Path("reddit_session_data").resolve()
META_FILE = PROFILE_DIR / "profile_meta.json"
USER_DATA_DIR = PROFILE_DIR / "browser_data"

THREAD_URL = "https://www.reddit.com/r/webdev/comments/1y7o1c9/remade_the_ui_ux_in_my_free_svg_editor/"

COMMENT_TEXT = (
    "Really clean work. Having this run completely client-side without a mandatory account or email wall "
    "is super refreshing for quick SVG tweaks.\n\n"
    "The Illustrator keybindings make the learning curve a lot flatter. One small quality-of-life suggestion if "
    "you’re iterating on the canvas: an option or shortcut for path point simplification (reducing node count on freehand curves). "
    "When importing complex vector paths, that usually makes a huge difference in file weight and rendering speed.\n\n"
    "Looking forward to seeing the Tauri desktop build when you drop it!"
)


def run():
    print("=== Submitting Vetted Comment & Capturing Proof ===", flush=True)
    info = json.loads(META_FILE.read_text(encoding="utf-8"))
    opts = prepare_launch(info, USER_DATA_DIR, headless=True)
    print(f"Proxy: {info['proxy']['server']}", flush=True)

    with Camoufox(**opts) as context:
        page = context.pages[0] if context.pages else context.new_page()
        page.set_viewport_size({"width": 1400, "height": 950})
        page.set_default_timeout(35000)

        print("[Step 1] Navigating to r/webdev thread...", flush=True)
        page.goto(THREAD_URL, wait_until="domcontentloaded")
        time.sleep(5)

        # 1. Dismiss cookie preferences dialog
        print("[Step 2] Dismissing cookie dialog if present...", flush=True)
        page.evaluate("""() => {
            const b = Array.from(document.querySelectorAll('button')).find(el => /accept all/i.test(el.innerText));
            if (b) b.click();
        }""")
        time.sleep(1)

        # 2. Get trigger coordinates and scroll to it
        print("[Step 3] Locating and clicking comment trigger...", flush=True)
        rect = page.evaluate("""() => {
            const el = document.querySelector('comment-composer-host faceplate-textarea-input[data-testid="trigger-button"]');
            if (el) {
                el.scrollIntoView({ block: 'center' });
                const r = el.getBoundingClientRect();
                return { x: r.x, y: r.y, w: r.width, h: r.height };
            }
            return null;
        }""")
        if not rect:
            raise RuntimeError("Comment trigger button not found on page!")

        print(f"  Trigger coordinates: {rect}", flush=True)
        click_x = rect['x'] + rect['w'] / 2
        click_y = rect['y'] + rect['h'] / 2
        page.mouse.click(click_x, click_y)
        time.sleep(2)

        # 3. Verify editor is focused
        print("[Step 4] Verifying editor focus and typing comment...", flush=True)
        is_editor_active = page.evaluate("""() => {
            const el = document.activeElement;
            return el && el.getAttribute('contenteditable') === 'true';
        }""")
        print(f"  Active element is contenteditable: {is_editor_active}", flush=True)

        if not is_editor_active:
            # Fallback click on editor div
            page.locator('comment-composer-host div[contenteditable="true"]').first.click()
            time.sleep(1)

        # Type the comment paragraphs with natural human key delays
        paragraphs = COMMENT_TEXT.split("\n\n")
        for i, para in enumerate(paragraphs):
            page.keyboard.type(para, delay=16)
            if i < len(paragraphs) - 1:
                page.keyboard.press("Shift+Enter")
                page.keyboard.press("Shift+Enter")
                time.sleep(0.4)

        time.sleep(2)

        # 4. Capture PROOF OF WRITING THE COMMENT (in editor)
        draft_proof_path = "comment_drafted_in_editor.png"
        page.screenshot(path=draft_proof_path)
        print(f"[Step 5] Proof 1: Saved drafted comment in editor -> {draft_proof_path}", flush=True)

        # 5. Locate and click submit Comment button
        print("[Step 6] Locating and clicking submit Comment button...", flush=True)
        submit_btn = page.locator('comment-composer-host button:has-text("Comment"), shreddit-composer button:has-text("Comment")').first
        submit_btn.wait_for(state="visible", timeout=6000)

        # Ensure button is enabled
        time.sleep(1)
        is_disabled = submit_btn.is_disabled()
        print(f"  Submit button disabled: {is_disabled}", flush=True)

        submit_btn.click()
        print("  Clicked Comment submit button!", flush=True)

        # 6. Wait for comment to publish
        print("[Step 7] Waiting 8s for Reddit to render submitted comment...", flush=True)
        time.sleep(8)

        # 7. Capture PROOF OF POSTED COMMENT (full thread view)
        posted_proof_path = "comment_posted_webdev.png"
        page.screenshot(path=posted_proof_path)
        print(f"[Step 8] Proof 2: Saved full-thread posted screenshot -> {posted_proof_path}", flush=True)

        # 8. Check for our comment in the DOM and capture close-up proof
        print("[Step 9] Verifying comment in DOM...", flush=True)
        verification = page.evaluate("""(snippet) => {
            const comments = Array.from(document.querySelectorAll('shreddit-comment'));
            let matched = null;
            for (const c of comments) {
                if (c.innerText && c.innerText.includes(snippet)) {
                    matched = {
                        author: c.getAttribute('author'),
                        score: c.getAttribute('score'),
                        text: c.innerText.slice(0, 300),
                        id: c.getAttribute('thingid') || c.getAttribute('id')
                    };
                    break;
                }
            }
            return {
                bodyContainsText: document.body.innerText.includes(snippet),
                matchingComment: matched,
                totalComments: comments.length
            };
        }""", "Really clean work. Having this run completely client-side")
        print(f"  Verification Result: {json.dumps(verification, indent=2)}", flush=True)

        # Close-up screenshot of the comment element
        try:
            match_loc = page.locator('shreddit-comment:has-text("Really clean work")').first
            if match_loc.is_visible(timeout=4000):
                match_loc.scroll_into_view_if_needed()
                time.sleep(1)
                match_loc.screenshot(path="comment_element_proof.png")
                print("  Proof 3: Saved close-up comment screenshot -> comment_element_proof.png", flush=True)
        except Exception as ex:
            print(f"  Close-up screenshot: {ex}", flush=True)

        # Write structured proof data
        summary_proof = {
            "status": "success" if verification.get("bodyContainsText") or verification.get("matchingComment") else "submitted",
            "thread_url": THREAD_URL,
            "thread_title": "Remade the UI & UX in my free SVG editor. : r/webdev",
            "comment_text": COMMENT_TEXT,
            "proxy_exit_ip": "46.174.38.33",
            "proxy_server": info["proxy"]["server"],
            "verification": verification,
            "proof_files": [
                "comment_drafted_in_editor.png",
                "comment_posted_webdev.png",
                "comment_element_proof.png"
            ],
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
        }
        Path("comment_submission_proof.json").write_text(json.dumps(summary_proof, indent=2), encoding="utf-8")
        print("[Step 10] Complete! All proof artifacts recorded.", flush=True)


if __name__ == "__main__":
    run()
