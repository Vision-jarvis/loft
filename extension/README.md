# Pigeon — Reddit outreach agent (Chrome extension)

A cursor that browses Reddit like a person, finds people who fit your ICP, upvotes what's relevant, drafts comments, and sends DMs. The brain runs on the **DeepSeek API**.

## Install

```bash
npm install
npm run build          # outputs .output/chrome-mv3
```

Chrome → `chrome://extensions` → Developer mode → **Load unpacked** → select `.output/chrome-mv3`.
Log in to Reddit in that browser, click the Pigeon icon to open the side panel.

`npm run dev` gives you a hot-reloading dev build.

### Firefox

```bash
npm run build:firefox  # outputs .output/firefox-mv3  (npm run zip:firefox for an AMO upload)
```

Firefox → `about:debugging#/runtime/this-firefox` → **Load Temporary Add-on** → pick `.output/firefox-mv3/manifest.json` (temporary add-ons vanish on restart; a permanent install needs it signed through AMO). Needs Firefox 140+. The panel is a sidebar (toolbar button toggles it) instead of Chrome's side panel. `npm run dev:firefox` launches a dev Firefox via web-ext.

**Firefox is lint-clean but unverified at runtime.** `web-ext lint` reports 0 errors, and the Chrome build still passes `run.mjs` from `test:e2e`. But the e2e suite is Chromium-only (Playwright can't load Firefox extensions), so nothing has executed in a real Firefox. Things to check first: that the background event page survives a long session (Firefox suspends idle event pages; the keepalive ping is every 10s), that synthetic events and shadow-DOM reads work from Firefox's content-script sandbox, and the sidebar open/toggle.

## First run (5 minutes)

1. **Settings** → paste your DeepSeek key, set your Reddit username. Models: `deepseek-flash` (default), `deepseek-v4-pro`.
2. **Setup** → enter your website → *Analyze my product* → edit the ICP → *Find subreddits*. Each subreddit is checked live (members, posting rate, ICP density over 25 real titles, rules risk); subs that ban promotion/DMs are disabled by default.
3. **Messages** → pick *AI writes each DM* or *Use my template*. For templates, write `{Hey|Hi|Hello} {name}, …` or hit **✨ Add spintax with AI**.
4. **Run** → *Find leads* first. Review in **Leads**, approve drafts, then switch to *Autopilot*.

Pigeon works in its **own Reddit window** (using your session). Keep it open and visible; don't minimize it.

## What it does

| Feature | Where |
|---|---|
| Visible cursor with curved, eased movement, hover/dwell, ripple on click, on-page Stop button | `lib/page/cursor.ts` |
| Browse a subreddit, read posts, open threads, read comments | `entrypoints/reddit.content.ts` |
| ICP profile from your site, subreddit discovery + rules-risk | `lib/brain.ts` |
| Read threads before replying (gate, understand, grounded draft) | `lib/reader/thread.ts` |
| Problem map from the ICP, search, read, grade, write, prospect packs | `lib/scout/` |
| Two-stage lead scoring with a stored reason per lead | `lib/brain.ts` → `scoreItems` |
| Relevant-only upvotes (capped per session, never double-votes) | `lib/agent.ts` |
| Template DMs with `{name} {subreddit} {topic}` + `{a\|b\|c}` spintax | `renderTemplate` |
| **AI spintax writer** (validated: keeps variables, no nesting, no links, ≥8 variants, retries with feedback) | `addSpintax` |
| AI-written DMs per person, optional approval step | `writeDm` |
| Comment drafting, **approve → post**; post ideas (copy + open submit page) | Comments tab |
| Page DMer (right-click or button), List DMer (paste usernames), reply check, CSV export | Run / Leads tabs |
| Governor: daily cap, warm-up ramp, active hours, jittered gaps, auto-pause | `lib/governor.ts` |
| **SOP warm-up**: upload your own warm-up SOP, get a day-by-day plan, run it | Warm-up tab, `lib/sop/` |

## The reader brain and the scout

Two new parts, both in `lib/`. Neither posts or sends anything: everything they write waits in **Review**.

**Reader brain** (`lib/reader/thread.ts`, run mode *Read & reply*; Autopilot uses it too). It reads before it speaks:
1. Triage: from the feed it opens the threads you could actually help in (never one read in the last 14 days, never one with 80+ comments), and now and then one out of plain curiosity that it will never reply to.
2. Deep read in the real tab (`readPost` in the content script): reading time follows the amount of text on screen (~230 wpm for the post, comments skimmed), more scroll passes for bigger threads, the odd scroll back up to re-read, hover and dwell as before. It reports what was really read.
3. Gate (`gateThread`): no reply if the thread is locked, archived or removed, if you already commented, if it read fewer than 6 comments (or all of them, if fewer exist), skimmed too fast, or the post is over 72h old.
4. Understand (one model call): what the poster actually needs, what the comments already cover, what nobody has said, the thread's tone, and whether a reply is worth it at all (crisis posts, already-answered threads and promo-hostile rules say no).
5. Draft (one model call, validated): fills a gap, matches the tone, no product mention. The draft in Review shows "What it read".
Every draft passes `lib/copy.ts` (lowercase, no dashes or links or emojis, under 400 characters, no invented experience, no product name) or is thrown away.

**Scout** (`lib/scout/`, the Scout tab). Finding people needs no login, so the scout never uses one: it reads public Reddit pages anonymously (`lib/scout/anon.ts`: no cookies, no token, `credentials: 'omit'`) and asks the model. It never opens the Reddit window or moves the cursor. Signed-out reads are limited harder, so it goes slowly (6s between requests), backs off on 429, and stops when Reddit keeps refusing. It does not rotate IPs or spoof a browser.
1. **Think** (`problems.ts`): ICP in, problem map out: for each problem, who has it, how bad, how a sufferer would *title* a post, what people post while *in* the situation without naming it, tools/competitors/places they mention, where they post, plus patterns that look like a fit but aren't. Edit it: switch problems off.
2. **Search** (`search.ts`): up to 120 queries, interleaved across problems, sub-scoped first (short site-wide queries bring junk), pain and situation phrases alternating.
3. **Read** (`grade.ts`): a cheap filter (seen, old, bots, you, already messaged, sellers' boilerplate, cross-posts, one per author) then every survivor is *read* by the model. It labels stated / situation / comment, grades good / maybe / long shot, drops vendors, advice-posts-as-questions, solved problems, slang, crisis and minors, and keeps the concrete details they wrote.
4. **Mine and expand**: reads the best threads for commenters whose own words show the situation, and asks "how would other people in the same spot phrase this" to search again.
5. **Write** (`write.ts`): per good/maybe lead, a public comment (post leads only) and a DM that opens with their situation and asks one question; rotated openings; validated and retried once. Also *Write posts*: one value-first post per problem, shaped by the subreddit's rules.
6. **Where it runs.** Either on the **scout backend** (`backend/server.ts`, recommended) or, if no backend is set in Settings, inside the browser. The pipeline (`lib/scout/pipeline.ts`) is the same code in both. Leads and comment drafts come back to the extension and wait in Review; a lead you already approved or sent is never overwritten.
7. **Ready to reach out**: leads land as `draft` DMs plus comment drafts. **Export pack** writes one JSON per browser profile (split without overlap); **Import pack** loads one. Nothing arrives pre-approved and nobody already messaged comes back.

### Scout backend

```bash
SCOUT_TOKEN=<16+ random chars> DEEPSEEK_API_KEY=sk-... npm run scout:backend   # 127.0.0.1:8787
```

Env: `SCOUT_TOKEN` (required), `DEEPSEEK_API_KEY` (optional if the extension sends its own with each job), `PORT`, `HOST` (default `127.0.0.1`: put TLS and a reverse proxy in front to reach it from the extension), `DEEPSEEK_MODEL`, `SCOUT_USER_AGENT` (default `pigeon-scout/1.0 (+https://trypigeon.in)`), `SCOUT_GAP_MS` (default 6000). In the extension: Settings > Lead finder > address + token > *Test connection*.

API (bearer token on everything except `/healthz`): `POST /v1/scout` `{cfg, product, map, known[], seen[]}` returns `{id}` (409 while another job runs: signed-out reads are limited per IP, so jobs share the budget); `GET /v1/scout/:id` returns `{state, map, leads[], seen[], error?}`; `POST /v1/scout/:id/stop`. The server holds no accounts, posts nothing, keeps jobs for an hour, and logs no usernames or keys.

**Human-like behavior** (`lib/page/persona.ts`, `cursor.ts`, `dom.ts`, `human.ts`) — nothing runs on a fixed rhythm:
- **Persona per session:** typing speed, typo rate, scroll style (wheel ticks vs trackpad glide), mouse speed, patience. Persisted across page loads, re-rolled after ~45 min, drifts slightly slower over time. *Settings → On-page speed* scales all of it.
- **Cursor:** irregular multi-waypoint routes (different every move), surges/lags and slight creep-back, hand tremor, overshoot-and-correct on far targets, hesitation mid-move, drifting while "reading".
- **Clicks:** never dead centre (wide spread, sometimes anywhere inside the target, left-biased on wide elements), varied settle time and press duration, occasional re-aim, and the odd **stray click on empty background** (only on non-interactive spots; never links, buttons, votes or posts).
- **Typing:** continuously drifting speed plus fast bursts and slow patches, per-word rhythm, fast common letter pairs, pauses after punctuation and before long words, "thinking" stops mid-message. Typos of four kinds (neighbouring key, swapped letters, doubled letter, skipped letter), noticed immediately or a few characters later, then backspaced and retyped. The sent text is always exactly what was intended.
- **Scrolling:** variable flick sizes, easings and gaps, glances/pauses, occasional scroll-back.
- **DMs and comments:** gap before each DM is right-skewed (many shortish, a few long) with a ~7% chance of a multi-minute break; a pause to re-read before sending; comments get longer think-before-typing and proofread pauses.

**Governor behavior:** DMs stop automatically on a rate-limit banner (paused 6h), a captcha (24h), or 3 failed sends in a row (1h).

## SOP-driven warm-up (Warm-up tab)

Upload the document that describes how *you* warm up an account. Pigeon turns it into a plan and runs it.

1. **Upload** PDF, DOCX, XLSX, PPTX, TXT/MD/CSV/JSON/HTML/RTF, or a PNG/JPG screenshot or photo (several files at once, or paste text). Everything is read in the browser; only the extracted text goes to DeepSeek when you press *Build*. Photos and scanned PDFs use a bundled OCR engine (Tesseract, English, ~7 MB in the extension). Each document's extracted text can be viewed and corrected before building.
2. **Plan.** The model fills a fixed schema: phases by account day with per-day ceilings for reading minutes, upvotes, joins, comments, posts and DMs; per-subreddit rules (which actions, from which day); voice; hard rules; things to never do; sessions per day. It can only schedule what Pigeon can really do. Everything else in the SOP (set an avatar, reply to replies, use a proxy, ...) is listed as **manual steps**. Assumptions and contradictions are listed so you can check them. Numbers above Pigeon's own safety ceilings (80 upvotes, 20 comments, 4 posts, 10 joins, 180 min per day) are lowered and flagged. Edit any number, or change the plan in plain English.
3. **Run.** *Run a warm-up session now*, or enable the schedule. Each day gets a random 60-100% of the ceilings. A session joins/reads the SOP's subreddits, upvotes what the model picks as worth it, and drafts comments and posts in the SOP's voice, using the subreddit's rules. Drafts wait for your approval by default (or post automatically if you switch it). A karma gate in the SOP keeps the account in the earlier phase until the account has that karma. While a plan is running, its DM allowance replaces the built-in DM ramp.

Not covered: weekly limits (only per-day ceilings are enforced), replying to replies, following users, images or video, and handwriting in photos.

## Tests

```bash
npm run test:logic     # spintax, DM ramp, active hours, SOP plan validation, Office/zip readers, copy rules, scout (incl. a full run against a fake Reddit + model), reader gate
npm run test:e2e       # ~4 min: real Chromium + this extension against a MOCK of Reddit's DOM and a mock DeepSeek
```

The e2e suite (`run`, `human`, `ui`, `agent`, `warmup`) covers: browse/scroll, link click + navigation, reading posts/comments, shadow-DOM upvotes, typing + posting a comment, sending a DM, rate-limit detection, abort, spintax generate/validate/retry, subreddit discovery, a full autopilot session, Stop, and a rate-limit pause; plus `human.mjs`, which measures that typing rhythm, typos, click spread, press durations, scroll profiles, cursor paths and stray clicks actually vary.
(First time: `npx playwright install chromium`.)

## What is NOT verified — read this

- **Nothing here has run against real Reddit.** The mock encodes my assumptions about Reddit's markup (`shreddit-post`/`shreddit-comment` attributes, a "Chat" button on profiles, a composer + "Send" button). The tests prove the *mechanics* work; they can't prove Reddit's current DOM matches.
- **The riskiest piece is the DM flow** (`dm()` in `reddit.content.ts`): Reddit's chat UI may open in an overlay, a new tab, or an iframe. Selectors are text/aria based and fall back to the legacy `/message/compose` page, but expect to adjust them on first contact.
- Reply detection (`scanInbox`) is a heuristic; use *Mark replied* if it misses.
- AI prompts (scoring, DMs, comments) have only been tested with mocked responses. Read real output before trusting auto-send; keep *Approve AI drafts* on until you do.
- **SOP warm-up has never touched real Reddit.** Untested live: the subreddit Join button, the text-post submit page (`/r/x/submit/?type=TEXT`), and reading karma (`/user/<name>/about.json`; if it fails the karma gate is ignored and the log says so). The LLM steps (plan compile, pick, draft) have only run against mocks, so read the first real plan and drafts before turning on *Post automatically*. Firefox: the bundled OCR needs `'wasm-unsafe-eval'`, which is in the manifest, but it has not been run in Firefox.
- Synthetic events are `isTrusted: false`. If Reddit ignores them for the chat composer, the fallback is `chrome.debugger` input (not built).

## First real-Reddit smoke test

1. *Run → Find leads* with one subreddit. Expect log lines like `Read N posts in r/x`. If `No posts could be read`, the post selectors need updating.
2. In **Leads**, write a message for one lead and press **Send now** to a second account you own. Watch the Pigeon window. Failures say which step broke: `no-chat-button`, `no-composer`, or `send-failed`.
3. Only then try Autopilot with a low daily cap.

## Layout

```
entrypoints/background.ts      message router, context menu, scheduler alarm
entrypoints/reddit.content.ts  page commands (browse, readPost, clickLink, upvote, dm, postComment, scan)
entrypoints/sidepanel/         React UI (Run, Setup, Warm-up, Leads, Messages, Comments, Settings)
lib/sop/                       SOP warm-up: extract (files/OCR), office (zip/XML), plan (pure logic), compile (LLM), run (executor)
lib/agent.ts                   session loop (service worker)
lib/brain.ts  lib/llm.ts       DeepSeek-powered brain + client
lib/governor.ts                caps, warm-up, pacing
lib/page/                      cursor, human timing, DOM helpers, Reddit reader
```

The DeepSeek key is stored in `chrome.storage.local` in your browser. Moving the LLM calls behind your own backend (so users don't bring keys) is the next step for distribution.
