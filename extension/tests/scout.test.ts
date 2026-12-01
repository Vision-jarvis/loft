// Scout + reader brain: pure rules, plus one full scout run against a fake Reddit and a fake model with in-memory storage.
import assert from 'node:assert/strict';

// ---- minimal chrome stub (storage + the one runtime call the keepalive makes)
const mem = new Map<string, unknown>();
(globalThis as any).chrome = {
  storage: {
    local: {
      get: async (k?: string | string[] | null) => {
        if (k == null) return Object.fromEntries(mem);
        const keys = Array.isArray(k) ? k : [k];
        return Object.fromEntries(keys.filter((x) => mem.has(x)).map((x) => [x, structuredClone(mem.get(x))]));
      },
      set: async (o: Record<string, unknown>) => { for (const [k, v] of Object.entries(o)) mem.set(k, structuredClone(v)); },
      remove: async (k: string | string[]) => { for (const x of Array.isArray(k) ? k : [k]) mem.delete(x); },
    },
  },
  runtime: { getPlatformInfo: async () => ({}) },
};

const { checkCopy, sanitizeCopy } = await import('../lib/copy');
const { normalizeMap } = await import('../lib/scout/problems');
const { buildSearchPlan, dedupeOrdered, interleave, parseListing, parseThread, prefilter, searchPath, politeFetch, Blocked } = await import('../lib/scout/search');
const { gradeOf, gradeBatch } = await import('../lib/scout/grade');
const { writeOutreach } = await import('../lib/scout/write');
const { packProspects, unpackProspects } = await import('../lib/scout/pack');
const { gateThread, normalizeRead, rankForComment, wanderPick, engage } = await import('../lib/reader/thread');
const store = await import('../lib/storage');
const { startScout, scoutRunning } = await import('../lib/scout/run');
type Deps = import('../lib/scout/deps').Deps;

// ---------------------------------------------------------------- copy rules
assert.equal(sanitizeCopy('that is rough — did it work?'), 'that is rough, did it work?');
assert.equal(sanitizeCopy('"hey there"'), 'hey there');
const R = { max: 400, min: 20, lowercase: true, forbid: ['Pigeon'] };
assert.equal(checkCopy('hey, saw your post about the payout failing. did it get sorted?', R), null);
assert.match(checkCopy('check trypigeon.in for more', R)!, /link/);
assert.match(checkCopy('we built Pigeon for this, want to try it?', R)!, /Pigeon/);
assert.match(checkCopy('I had the same issue last year, did you fix it?', R)!, /experience/);
assert.match(checkCopy('Hey. Saw your post. Did it get resolved? Let me know.', R)!, /polished/);
assert.match(checkCopy('great question, hope this finds you well and thriving', R)!, /template|filler/);
assert.match(checkCopy('x'.repeat(401), R)!, /too long/);
assert.match(checkCopy('hey, that sounds rough!', R)!, /exclamation/);
assert.match(checkCopy('hey, that is rough — sorry to hear it', R)!, /dash/);

// ---------------------------------------------------------------- problem map
{
  const m = normalizeMap({
    reasoning: 'x',
    problems: [
      { statement: 'low', severity: 1, theirWords: ['a b c d'], subs: ['r/foo'] },
      { statement: 'high', severity: 9, theirWords: ['payout failed to my bank', 'payout failed to my bank'], situations: ['got an offer'], names: ['Grey'], subs: ['r/Nigeria', '/r/mercor_ai', 'bad name!'] },
      { statement: '', theirWords: ['ignored'] },
      { statement: 'no words' },
    ],
    excludes: ['vendors', 'vendors'],
  }, 'icp', 5);
  assert.equal(m.problems.length, 2, 'unusable problems dropped');
  assert.equal(m.problems[0]!.statement, 'high', 'sorted by severity');
  assert.equal(m.problems[0]!.id, 'p1');
  assert.equal(m.problems[0]!.severity, 5, 'clamped');
  assert.deepEqual(m.problems[0]!.theirWords, ['payout failed to my bank'], 'deduped');
  assert.deepEqual(m.problems[0]!.subs, ['Nigeria', 'mercor_ai', 'badname'], 'sub names cleaned');
  assert.deepEqual(m.excludes, ['vendors']);
  assert.equal(normalizeMap(null, 'i').problems.length, 0);
}

// ---------------------------------------------------------------- search plan
const bigMap = normalizeMap({
  problems: Array.from({ length: 4 }, (_, i) => ({
    statement: `problem ${i}`, severity: 5 - i,
    theirWords: [`pain phrase number one for p${i}`, `second pain phrase for p${i}`, `third one p${i}`],
    situations: [`situation a for p${i}`, `situation b for p${i}`], names: [`Tool${i}`], subs: ['subA', 'subB', 'subC'],
  })),
}, 'icp');
{
  const plan = buildSearchPlan(bigMap, 12);
  assert.equal(plan.length, 12);
  assert.equal(new Set(plan.map((l) => l.problemId)).size, 4, 'every problem gets budget (interleaved)');
  assert.deepEqual(plan.slice(0, 4).map((l) => l.problemId), ['p1', 'p2', 'p3', 'p4']);
  assert.ok(plan.every((l) => !/["():']/.test(l.q)));
  const all = buildSearchPlan(bigMap, 500);
  assert.equal(new Set(all.map((l) => `${l.sub}|${l.q}`)).size, all.length, 'no duplicate searches');
  assert.ok(all.filter((l) => l.sub === null).every((l) => l.q.split(' ').length >= 4), 'site-wide only for long phrases');
  assert.equal(buildSearchPlan({ ...bigMap, problems: bigMap.problems.map((p) => ({ ...p, enabled: false })) }, 10).length, 0);
  assert.equal(searchPath({ sub: 'subA', q: 'a b', problemId: 'p1', kind: 'pain' }, 30), '/r/subA/search.json?q=a%20b&restrict_sr=1&sort=new&t=month&limit=100');
  assert.match(searchPath({ sub: null, q: 'a b', problemId: 'p1', kind: 'pain' }, 5), /^\/search\.json\?q=a%20b&sort=new&t=week/);
}

// ---------------------------------------------------------------- listing / thread parsing and the cheap filter
const NOW = Date.UTC(2026, 10, 30);
const post = (id: string, author: string, title: string, body = '', ageDays = 2, extra: Record<string, unknown> = {}) => ({
  kind: 't3', data: { id, author, title, selftext: body, subreddit: 'subA', permalink: `/r/subA/comments/${id}/x/`, created_utc: (NOW - ageDays * 86_400_000) / 1000, score: 3, num_comments: 9, ...extra },
});
{
  const j = { data: { children: [
    post('a1', 'alice', 'my payout failed to my bank', 'been waiting since october'),
    post('a2', 'AutoModerator', 'weekly thread', 'x'.repeat(50)),
    post('a3', 'nsfw', 'adult thing here please', 'x'.repeat(50), 1, { over_18: true }),
    post('a4', 'bob', 'My Payout failed to my bank!!', 'cross post of alice (dup title)'),
    post('a5', 'carol', 'old post about payouts', 'x'.repeat(50), 90),
    post('a6', 'dave', 'ok', ''),
    post('a7', 'erin', '[hiring] help wanted with payouts', 'promo code SAVE'),
    post('a8', 'me_user', 'my own post about payouts failing', 'x'.repeat(50)),
    post('a9', 'known_user', 'another payout failure post here', 'x'.repeat(50)),
    post('b1', 'alice', 'second post by alice about payout', 'x'.repeat(50), 1),
    post('b2', 'frank', 'Second post by ALICE about payout!', 'cross-posted copy of alice b1', 1),
    { kind: 't1', data: {} },
  ] } };
  const { cands, raw } = parseListing(j);
  assert.equal(raw, 12);
  assert.ok(!cands.some((c) => c.author === 'AutoModerator' || c.author === 'nsfw'), 'bots and adult dropped at parse');
  const f = prefilter(cands, { now: NOW, days: 30, me: 'ME_USER', seen: new Set(), known: new Set(['known_user']) });
  assert.deepEqual(f.map((c) => c.author).sort(), ['alice', 'bob'], 'old, tiny, seller, me, known, cross-posts (frank) all gone; one per author');
  assert.equal(f[0]!.id, 't3_b1', 'newest post kept for an author with two');
  assert.equal(prefilter(cands, { now: NOW, days: 30, me: '', seen: new Set(['t3_a1', 't3_b1']), known: new Set() }).some((c) => c.author === 'alice'), false, 'seen ids skipped');
  assert.deepEqual(dedupeOrdered([...f, ...f]).map((c) => c.id), f.map((c) => c.id));
  assert.deepEqual(interleave([[1, 2, 3], [4], [5, 6]]), [1, 4, 5, 2, 6, 3]);

  const th = [
    { data: { children: [{ data: { title: 'T', subreddit: 'subA' } }] } },
    { data: { children: [
      { kind: 't1', data: { id: 'c1', author: 'u1', body: 'i live in a PG and cannot cook at all really', permalink: '/r/subA/comments/a1/x/c1/', created_utc: 1, score: 4,
        replies: { data: { children: [{ kind: 't1', data: { id: 'c2', author: 'u2', body: 'same here, ordering every day now', permalink: '/r/subA/comments/a1/x/c2/', created_utc: 1, score: 1, replies: '' } }] } } } },
      { kind: 't1', data: { id: 'c3', author: 'AutoModerator', body: 'reminder', permalink: '/x' } },
      { kind: 'more', data: {} },
    ] } },
  ];
  const cs = parseThread(th);
  assert.deepEqual(cs.map((c) => c.id), ['t1_c1', 't1_c2']);
  assert.equal(cs[0]!.title, 'T');
}

// ---------------------------------------------------------------- polite fetch
{
  const sleeps: number[] = [];
  const mk = (errs: string[]): Deps => ({ llm: async () => ({}) as any, sleep: async (ms) => { sleeps.push(ms); }, now: () => Date.now(), rj: async () => { const e = errs.shift(); if (e) throw new Error(e); return { ok: 1 }; } });
  assert.deepEqual(await politeFetch(mk(['429']), 0)('/x'), { ok: 1 }, 'one 429 is retried');
  await assert.rejects(politeFetch(mk(['429', '429', '429', '429']), 0)('/x'), Blocked);
  assert.equal(await politeFetch(mk(['404']), 0)('/x'), null, '404 skipped');
  const f403 = politeFetch(mk(['403', '403', '403']), 0);
  assert.equal(await f403('/a'), null);
  assert.equal(await f403('/b'), null);
  assert.equal(await f403('/c'), null, 'a few private subs in a row are not a block');
  await assert.rejects((async () => { const f = politeFetch(mk(Array(6).fill('403')), 0); for (let i = 0; i < 6; i++) await f('/p' + i); })(), Blocked, 'six 403s in a row is a block');
}

// ---------------------------------------------------------------- grading
assert.deepEqual([90, 70, 69, 50, 49, 30, 29].map(gradeOf), ['good', 'good', 'maybe', 'maybe', 'long', 'long', null]);
const cand = (id: string, text: string, kind: 'post' | 'comment' = 'post') => ({ id, kind, author: 'a' + id, sub: 'subA', title: 't', text, url: '/u/' + id, created: NOW, score: 1, comments: 5 });
{
  const deps: Deps = {
    sleep: async () => {}, now: () => NOW, rj: async () => ({}),
    llm: async () => ({ results: [
      { id: 't3_1', fit: 88, signal: 'stated', problem: 'p1', reason: 'says payout failed', specifics: ['Access Bank', 'since 8 Oct'], dm_ok: true, drop: '' },
      { id: 't3_2', fit: 80, signal: 'stated', problem: 'p9', reason: 'vendor', specifics: [], dm_ok: true, drop: 'vendor' },
      { id: 't1_3', fit: 60, signal: 'stated', problem: 'p1', reason: 'own words', specifics: [], dm_ok: true },
      { id: 't3_4', fit: 55, signal: 'none', problem: '', reason: 'meh', specifics: [], dm_ok: true },
      { id: 'zzz', fit: 99, signal: 'stated' },
      { id: 't3_5', fit: 'NaN' },
    ] }) as any,
  };
  const g = await gradeBatch(deps, null, bigMap.problems.length ? { ...bigMap, problems: [{ ...bigMap.problems[0]!, id: 'p1' }] } : bigMap, [cand('t3_1', 'x'), cand('t3_2', 'x'), cand('t1_3', 'x', 'comment'), cand('t3_4', 'x'), cand('t3_5', 'x')]);
  const by = Object.fromEntries(g.map((x) => [x.id, x]));
  assert.equal(by['t3_1']!.fit, 88);
  assert.equal(by['t3_1']!.problemId, 'p1');
  assert.ok(by['t3_2']!.fit <= 29 && !by['t3_2']!.dmOk, 'a drop reason forces a non-lead');
  assert.equal(by['t3_2']!.problemId, '', 'unknown problem id ignored');
  assert.equal(by['t1_3']!.signal, 'comment', 'a graded comment is a comment lead');
  assert.ok(by['t3_4']!.fit <= 29, 'signal none is never a lead');
  assert.ok(!by['zzz'] && !by['t3_5'], 'unknown ids and garbage dropped');
}

// ---------------------------------------------------------------- writer: validates and retries
{
  let n = 0;
  const seen: string[] = [];
  const deps: Deps = {
    sleep: async () => {}, now: () => NOW, rj: async () => ({}),
    llm: async (o) => { seen.push(o.system); n++; return (n === 1
      ? { comment: 'try Pigeon for that, it fixes it!', dm: 'hey, saw your post. check https://trypigeon.in', why: 'x' }
      : { comment: 'that wait since october is brutal. i would check whether the bank flagged the transfer, did they say why?', dm: 'hey, saw your post about the payout stuck since 8 oct. did it get resolved or are you still waiting?', why: 'asks outcome' }) as any; },
  };
  const lead = { username: 'alice', subreddit: 'subA', postUrl: '/r/subA/comments/a1/x/', postTitle: 'payout failed', snippet: 'been waiting since october', fit: 88, intent: 'stated', reason: 'r', status: 'queued' as const, source: 'scout' as const, createdAt: 1, signal: 'stated' as const, grade: 'good' as const, specifics: ['Access Bank'] };
  const o = await writeOutreach({ deps, product: { name: 'Pigeon', summary: 's', offer: '', icp: '', url: '', personas: [], painPhrases: [], buyingSignals: [], competitors: [], subredditIdeas: [], searchQueries: [] }, map: bigMap, lead, variant: 0, wantComment: true });
  assert.equal(n, 2, 'retried once after the validator complained');
  assert.match(seen[1]!, /rejected/);
  assert.ok(o.dm.startsWith('hey, saw your post') && o.comment.length > 40);
  n = 0;
  const o2 = await writeOutreach({ deps: { ...deps, llm: async () => ({ comment: 'Pigeon!!!', dm: 'visit www.x.com now', why: '' }) as any }, product: null, map: null, lead, variant: 1, wantComment: true });
  assert.deepEqual([o2.comment, o2.dm], ['', ''], 'broken copy is returned empty, never shipped');
}

// ---------------------------------------------------------------- packs
{
  const L = (u: string, status: any, extra: any = {}) => ({ username: u, subreddit: 's', postUrl: '/p', postTitle: 't', snippet: 'x', fit: 70, intent: 'stated', reason: 'r', status, source: 'scout', createdAt: 1, ...extra });
  const leads = [L('sent_one', 'sent'), L('ready_one', 'ready', { message: 'hi', fit: 90 }), L('draft_one', 'draft', { message: 'hey', fit: 80 }), L('queued_one', 'queued'), L('browse_one', 'queued', { source: 'browse' }), L('skipped_one', 'skipped')] as any[];
  const p = packProspects(leads, 5);
  assert.deepEqual(p.leads.map((l) => l.username), ['ready_one', 'draft_one', 'queued_one']);
  assert.ok(p.leads.every((l) => l.status !== 'ready'), 'nothing is exported pre-approved');
  const halves = [packProspects(leads, 5, { index: 0, of: 2 }), packProspects(leads, 5, { index: 1, of: 2 })];
  assert.equal(halves[0]!.leads.length + halves[1]!.leads.length, 3);
  assert.ok(!halves[0]!.leads.some((l) => halves[1]!.leads.some((m) => m.username === l.username)), 'split packs do not overlap');
  const r = unpackProspects(JSON.stringify(p), new Set(['draft_one']), 'me');
  assert.deepEqual(r.leads.map((l) => l.username), ['ready_one', 'queued_one']);
  assert.equal(r.skipped[0]!.username, 'draft_one');
  assert.equal(r.leads[0]!.status, 'draft', 'imported with a message => waits for approval, not ready');
  const evil = JSON.stringify({ format: 'pigeon-prospects/1', leads: [{ username: 'x y!', status: 'ready' }, { username: 'good_one', status: 'sent', message: 'm', fit: 999 }] });
  const e = unpackProspects(evil, new Set());
  assert.equal(e.leads.length, 1);
  assert.equal(e.leads[0]!.status, 'draft'); assert.equal(e.leads[0]!.fit, 100);
  assert.throws(() => unpackProspects('nope', new Set()), /JSON/);
  assert.throws(() => unpackProspects('{"a":1}', new Set()), /prospect pack/);
}

// ---------------------------------------------------------------- reader brain
{
  const ok = { seconds: 40, commentsSeen: 12, commentsTotal: 20, words: 900, locked: false, archived: false, removed: false, mine: false, ageHours: 5 };
  assert.equal(gateThread(ok), null);
  assert.match(gateThread({ ...ok, locked: true })!, /locked/);
  assert.match(gateThread({ ...ok, mine: true })!, /already commented/);
  assert.match(gateThread({ ...ok, commentsSeen: 2 })!, /only read 2 of 20/);
  assert.equal(gateThread({ ...ok, commentsSeen: 2, commentsTotal: 2 }), null, 'a thread with 2 comments only needs those 2');
  assert.match(gateThread({ ...ok, seconds: 1 })!, /too fast/);
  assert.match(gateThread({ ...ok, ageHours: 200 })!, /days old/);
  assert.equal(gateThread({ ...ok, ageHours: undefined }), null);

  assert.equal(normalizeRead({ worthReplying: true, angle: 'a', risk: '' }).worthReplying, true);
  assert.equal(normalizeRead({ worthReplying: true, angle: '', risk: '' }).worthReplying, false, 'no angle => no reply');
  assert.equal(normalizeRead({ worthReplying: true, angle: 'a', risk: 'mods hate promo' }).worthReplying, false, 'a standing risk blocks it');
  assert.equal(normalizeRead('junk').worthReplying, false);

  const P = (id: string, comments = 5, title = 'a long enough title here') => ({ id, title, author: 'x', subreddit: 's', permalink: id, score: 1, comments, body: '' });
  const posts = [P('a'), P('b'), P('c'), P('d', 200), P('e'), P('f')];
  const scored = new Map([['a', { id: 'a', fit: 60, comment_fit: false }], ['b', { id: 'b', fit: 55, comment_fit: true }], ['c', { id: 'c', fit: 30, comment_fit: false }], ['d', { id: 'd', fit: 95, comment_fit: true }], ['e', { id: 'e', fit: 90, comment_fit: true }]]);
  const recent = [{ id: 'e', at: NOW - 86_400_000, subreddit: 's', title: '', seconds: 1, commentsSeen: 1, outcome: 'skipped' as const, why: '' }];
  assert.deepEqual(rankForComment(posts, scored, recent, NOW).map((p) => p.id), ['b', 'a'], 'drops: low fit, 80+ comments, read in the last 14 days, unscored');
  assert.deepEqual(rankForComment(posts, scored, [], NOW, 1).map((p) => p.id), ['e']);
  assert.equal(wanderPick(posts, [], [], () => 0.9), null);
  const w = wanderPick(posts, [P('a')], [], () => 0.1)!;
  assert.ok(w && w.id !== 'a');

  const deps = (r: any, d: any): Deps => ({ sleep: async () => {}, now: () => NOW, rj: async () => ({}), llm: async (o) => (/just READ/.test(o.system) ? r : d) as any });
  const pp = P('a');
  const skipped = await engage(deps({ worthReplying: false, risk: 'already answered well' }, {}), null, { aiGuidance: '' }, pp, [], ok, '');
  assert.equal(skipped.outcome, 'skipped'); assert.equal(skipped.why, 'already answered well');
  const gated = await engage(deps({}, {}), null, { aiGuidance: '' }, pp, [], { ...ok, locked: true }, '');
  assert.equal(gated.why, 'thread is locked');
  const good = await engage(deps({ gist: 'g', need: 'n', worthReplying: true, angle: 'point out the gap' }, { comment: 'one thing nobody said here is that the bank may have flagged it. did they tell you why?', why: 'fills a gap' }), null, { aiGuidance: '' }, pp, [], ok, '');
  assert.equal(good.outcome, 'drafted'); assert.match(good.comment!, /flagged/);
}

// ---------------------------------------------------------------- full scout run, fake Reddit + fake model
{
  mem.clear();
  await store.set('settings', { ...store.DEFAULT_SETTINGS, deepseekKey: 'k', myUsername: 'me_user' });
  await store.set('product', { url: '', name: 'Acme', summary: 'payout tooling', offer: '', icp: 'freelancers paid in dollars whose payouts fail', personas: [], painPhrases: [], buyingSignals: [], competitors: [], subredditIdeas: [], searchQueries: [] });
  await store.set('contacted', ['already_msgd']);
  await store.set('scoutCfg', { ...store.DEFAULT_SCOUT_CFG, maxSearches: 8, maxProspects: 20 });
  await store.set('subreddits', []);

  const reqs: string[] = [];
  const users = ['u_good1', 'u_good2', 'u_vendor', 'u_maybe', 'already_msgd', 'me_user', 'u_slang'];
  const rj = async (path: string) => {
    reqs.push(path);
    if (/\/comments\//.test(path)) {
      return [{ data: { children: [{ data: { title: 'thread', subreddit: 'Nigeria' } }] } }, { data: { children: [
        { kind: 't1', data: { id: 'cm1', author: 'u_commenter', body: 'my grey payout has been stuck for two weeks now, anyone know what to do', permalink: '/r/Nigeria/comments/p1/x/cm1/', created_utc: NOW / 1000, score: 3, replies: '' } },
        { kind: 't1', data: { id: 'cm2', author: 'u_advice', body: 'just use payoneer, works fine for me every time honestly', permalink: '/r/Nigeria/comments/p1/x/cm2/', created_utc: NOW / 1000, score: 1, replies: '' } },
      ] } }];
    }
    const q = decodeURIComponent((path.match(/q=([^&]*)/) ?? [])[1] ?? '');
    const tag = /echo/.test(q) ? 'echo' : 'main';
    return { data: { children: users.map((u, i) => post(`${tag}${i}`, u, `${u} payout stuck in nigeria`, `body from ${u}: my payout failed to my access bank account`, 1 + (i % 3), { subreddit: 'Nigeria', num_comments: 12 })) } };
  };
  let llmCalls: string[] = [];
  const llm = async (o: any) => {
    const u: string = o.user;
    if (/customer-discovery researcher/.test(o.system)) {
      llmCalls.push('think');
      return { reasoning: 'they get paid in USD and cannot cash out', problems: [
        { statement: 'dollar payouts fail to local banks', who: 'freelancers', severity: 5, theirWords: ['payout failed to my bank account', 'cannot withdraw dollars to naira'], situations: ['got a mercor offer'], names: ['Grey'], subs: ['Nigeria', 'mercor_ai'] },
        { statement: 'fees eat the payout', who: 'freelancers', severity: 3, theirWords: ['payoneer fees are too high'], situations: [], names: [], subs: ['freelance'] },
      ], excludes: ['vendors'] };
    }
    if (/qualify Reddit authors/.test(o.system)) {
      llmCalls.push('grade');
      const ids = [...u.matchAll(/\[id=([^\]]+)\] (post|comment) by u\/(\S+)/g)];
      return { results: ids.map(([, id, , name]) => ({
        id, signal: 'stated', problem: 'p1', specifics: ['access bank'], dm_ok: true,
        fit: name === 'u_good1' ? 90 : name === 'u_good2' ? 82 : name === 'u_maybe' ? 60 : name === 'u_commenter' ? 75 : name === 'u_advice' ? 10 : 20,
        drop: name === 'u_vendor' ? 'vendor' : '', reason: `${name} wrote about a failed payout`,
      })) };
    }
    if (/MORE people/.test(o.system)) { llmCalls.push('echo'); return { queries: [{ q: 'echo how do i get my dollars out of grey', sub: 'Nigeria' }] }; }
    if (/first public reply/.test(o.system)) {
      llmCalls.push('write');
      const name = (u.match(/u\/(\S+)\)/) ?? [])[1];
      return { comment: `that wait is brutal, i would ask the bank whether the transfer was flagged. did they say anything yet?`, dm: `hey, saw your post about the payout failing to access bank. did it get sorted or still waiting? (${name})`, why: 'asks outcome' };
    }
    throw new Error('unexpected llm call: ' + o.system.slice(0, 60));
  };
  const deps: Deps = { llm, rj, sleep: async () => {}, now: () => NOW };

  const r = await startScout(deps);
  assert.equal(r.ok, true);
  assert.equal((await startScout(deps)).ok, false, 'second start while running is refused');
  for (let i = 0; i < 400 && scoutRunning(); i++) await new Promise((x) => setTimeout(x, 10));
  assert.equal(scoutRunning(), false, 'finished');

  const st = await store.get('scout');
  assert.equal(st.error, undefined, st.error);
  const map = (await store.get('problemMap'))!;
  assert.equal(map.problems.length, 2);
  assert.ok(reqs.some((p) => /\/r\/Nigeria\/search\.json/.test(p)), 'searched inside the sub');
  assert.ok(reqs.some((p) => /\/comments\//.test(p)), 'read a thread for commenters');
  assert.ok(reqs.some((p) => /echo/.test(decodeURIComponent(p))), 'ran a "people like this" search');
  assert.deepEqual(['think', 'grade', 'write'].map((k) => llmCalls.includes(k)), [true, true, true]);

  const leads = await store.listLeads();
  const names = leads.map((l) => l.username).sort();
  assert.ok(names.includes('u_good1') && names.includes('u_good2') && names.includes('u_maybe') && names.includes('u_commenter'), 'real fits saved: ' + names);
  for (const bad of ['u_vendor', 'already_msgd', 'me_user', 'u_slang', 'u_advice']) assert.ok(!names.includes(bad), `${bad} must not be a lead`);
  const good = leads.find((l) => l.username === 'u_good1')!;
  assert.equal(good.source, 'scout'); assert.equal(good.grade, 'good'); assert.equal(good.signal, 'stated');
  assert.equal(good.problem, 'dollar payouts fail to local banks');
  assert.equal(good.status, 'draft', 'message written => waiting for approval, never ready/sent');
  assert.match(good.message!, /^hey, saw your post/);
  assert.equal(leads.find((l) => l.username === 'u_commenter')!.signal, 'comment');
  assert.ok(leads.every((l) => l.status !== 'ready' && l.status !== 'sent'));
  const opps = await store.get('opportunities');
  assert.ok(opps.length >= 1 && opps.every((o) => o.status === 'pending'), 'comment drafts wait for approval');
  assert.ok(opps.every((o) => !leads.find((l) => l.username === o.author && l.signal === 'comment')), 'commenters get no public reply');
  assert.ok((await store.get('scoutSeen')).length > 0);
  assert.ok(st.found.good >= 2 && st.found.maybe >= 1, JSON.stringify(st.found));

  // a second run must not read or save anyone twice
  const before = leads.length;
  llmCalls = [];
  await startScout(deps);
  for (let i = 0; i < 400 && scoutRunning(); i++) await new Promise((x) => setTimeout(x, 10));
  assert.equal((await store.listLeads()).length, before, 'no duplicate leads on re-run');
  assert.equal(llmCalls.filter((c) => c === 'write').length, 0, 'nothing new to write for');
}

console.log('scout OK');
