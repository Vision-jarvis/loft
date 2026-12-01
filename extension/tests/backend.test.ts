// Scout backend: anonymous reads, auth and limits, and the extension talking to a real in-process backend.
import assert from 'node:assert/strict';
import type { AddressInfo } from 'node:net';

const mem = new Map<string, unknown>();
(globalThis as any).chrome = {
  storage: { local: {
    get: async (k?: string | string[] | null) => k == null ? Object.fromEntries(mem) : Object.fromEntries((Array.isArray(k) ? k : [k]).filter((x) => mem.has(x)).map((x) => [x, structuredClone(mem.get(x))])),
    set: async (o: Record<string, unknown>) => { for (const [k, v] of Object.entries(o)) mem.set(k, structuredClone(v)); },
    remove: async (k: string | string[]) => { for (const x of Array.isArray(k) ? k : [k]) mem.delete(x); },
  } },
  runtime: { getPlatformInfo: async () => ({}) },
};

const { anonymousReddit } = await import('../lib/scout/anon');
const { createScoutServer, cleanCfg } = await import('../backend/server');
const store = await import('../lib/storage');
const { startScout, scoutRunning, pollConfig } = await import('../lib/scout/run');
type Deps = import('../lib/scout/deps').Deps;

// ---------------------------------------------------------------- anonymous reads: no cookies, no login, honest UA
{
  const seen: { url: string; init: RequestInit }[] = [];
  const fetchImpl = (async (url: string, init: RequestInit) => { seen.push({ url, init }); return { ok: true, status: 200, json: async () => ({ ok: 1 }) }; }) as unknown as typeof fetch;
  await anonymousReddit({ fetchImpl, userAgent: 'pigeon-scout/1.0 (+https://trypigeon.in)' })('/r/x/search.json?q=a');
  assert.equal(seen[0]!.url, 'https://www.reddit.com/r/x/search.json?q=a&raw_json=1');
  assert.equal(seen[0]!.init.credentials, 'omit', 'never sends cookies');
  const h = seen[0]!.init.headers as Record<string, string>;
  assert.equal(h['User-Agent'], 'pigeon-scout/1.0 (+https://trypigeon.in)');
  assert.ok(!Object.keys(h).some((k) => /^(cookie|authorization)$/i.test(k)), 'no login material');
  await anonymousReddit({ fetchImpl })('/about.json');
  assert.ok(!('User-Agent' in (seen[1]!.init.headers as object)), 'the extension leaves the User-Agent to the browser');
  const bad = (async () => ({ ok: false, status: 429, json: async () => ({}) })) as unknown as typeof fetch;
  await assert.rejects(anonymousReddit({ fetchImpl: bad })('/x'), /429/);
}

// ---------------------------------------------------------------- config clamping
assert.deepEqual(cleanCfg({ maxSearches: 99999, maxProspects: -4, days: 'x', icp: 'a'.repeat(9000), expand: false }), { icp: 'a'.repeat(4000), days: 30, maxSearches: 120, maxProspects: 5, mineComments: true, expand: false, writeMessages: true });
assert.throws(() => createScoutServer({ token: 'short' }), /at least 16/);

// ---------------------------------------------------------------- a fake Reddit + model
const NOW = Date.UTC(2026, 10, 30);
const post = (id: string, author: string) => ({ kind: 't3', data: { id, author, title: `${author} payout stuck in nigeria`, selftext: `body from ${author}: my payout failed to my access bank account`, subreddit: 'Nigeria', permalink: `/r/Nigeria/comments/${id}/x/`, created_utc: (NOW - 86_400_000) / 1000, score: 3, num_comments: 2 } });
let gate: Promise<void> | null = null;
const keysSeen: string[] = [];
const fakeDeps = (key: string): Deps => {
  keysSeen.push(key);
  return {
    sleep: async () => {}, now: () => NOW,
    rj: async (path: string) => { if (gate) await gate; return { data: { children: path.includes('echo') ? [] : ['u_good1', 'u_good2', 'u_vendor', 'already_msgd'].map((u, i) => post('m' + i, u)) } }; },
    llm: async (o: any) => {
      if (/customer-discovery researcher/.test(o.system)) return { reasoning: 'r', problems: [{ statement: 'dollar payouts fail', who: 'freelancers', severity: 5, theirWords: ['payout failed to my bank account'], situations: ['got a mercor offer'], names: [], subs: ['Nigeria'] }], excludes: [] } as any;
      if (/qualify Reddit authors/.test(o.system)) return { results: [...o.user.matchAll(/\[id=([^\]]+)\] (?:post|comment) by u\/(\S+)/g)].map(([, id, name]) => ({ id, signal: 'stated', problem: 'p1', specifics: ['access bank'], dm_ok: true, fit: name === 'u_good1' ? 90 : name === 'u_good2' ? 62 : 20, drop: name === 'u_vendor' ? 'vendor' : '', reason: `${name} wrote about a failed payout` })) } as any;
      if (/MORE people/.test(o.system)) return { queries: [] } as any;
      if (/first public reply/.test(o.system)) return { comment: 'that wait is brutal, i would ask the bank whether the transfer was flagged. did they say anything yet?', dm: 'hey, saw your post about the payout failing to access bank. did it get sorted or still waiting?', why: 'asks outcome' } as any;
      throw new Error('unexpected call');
    },
  };
};

const logs: string[] = [];
const srv = createScoutServer({ token: 'a'.repeat(20), llmKey: 'server-key', makeDeps: fakeDeps, log: (l) => logs.push(l) });
await new Promise<void>((r) => srv.listen(0, '127.0.0.1', r));
const url = `http://127.0.0.1:${(srv.address() as AddressInfo).port}`;
const H = { Authorization: 'Bearer ' + 'a'.repeat(20), 'Content-Type': 'application/json' };
const wait = async (id: string) => { for (let i = 0; i < 300; i++) { const j: any = await (await fetch(`${url}/v1/scout/${id}`, { headers: H })).json(); if (!j.state.running) return j; await new Promise((x) => setTimeout(x, 10)); } throw new Error('job did not finish'); };

// ---------------------------------------------------------------- auth + limits
assert.deepEqual(await (await fetch(url + '/healthz')).json(), { ok: true, llm: true });
assert.equal((await fetch(url + '/v1/scout', { method: 'POST', body: '{}' })).status, 401);
assert.equal((await fetch(url + '/v1/scout', { method: 'POST', headers: { Authorization: 'Bearer wrong' }, body: '{}' })).status, 401);
assert.equal((await fetch(url + '/v1/scout/abc', { headers: { Authorization: 'Bearer ' + 'b'.repeat(20) } })).status, 401);
assert.equal((await fetch(url + '/v1/scout/nope', { headers: H })).status, 404);
assert.equal((await fetch(url + '/v1/scout', { method: 'POST', headers: H, body: '{not json' })).status, 400);
assert.equal((await fetch(url + '/v1/scout', { method: 'POST', headers: H, body: JSON.stringify({ x: 'y'.repeat(2_100_000) }) }).catch(() => ({ status: 413 }))).status, 413);

// one job at a time; stop works
{
  let release!: () => void;
  gate = new Promise<void>((r) => (release = r));
  const a: any = await (await fetch(url + '/v1/scout', { method: 'POST', headers: H, body: JSON.stringify({ cfg: { icp: 'freelancers paid in dollars' } }) })).json();
  assert.ok(a.id);
  assert.equal((await fetch(url + '/v1/scout', { method: 'POST', headers: H, body: '{}' })).status, 409, 'a second job is refused while one runs');
  await fetch(`${url}/v1/scout/${a.id}/stop`, { method: 'POST', headers: H, body: '{}' });
  release(); gate = null;
  const j = await wait(a.id);
  assert.equal(j.state.running, false, 'stopped');
}

// ---------------------------------------------------------------- full job over HTTP
{
  const r: any = await (await fetch(url + '/v1/scout', { method: 'POST', headers: { ...H, 'X-Llm-Key': 'client-key' }, body: JSON.stringify({ cfg: { icp: 'freelancers paid in dollars', maxSearches: 8 }, known: ['ALREADY_MSGD'], seen: [] }) })).json();
  const j = await wait(r.id);
  assert.equal(j.error, undefined, j.error);
  assert.ok(keysSeen.includes('client-key'), 'a key sent with the job is used');
  const names = j.leads.map((l: any) => l.username).sort();
  assert.deepEqual(names, ['u_good1', 'u_good2'], 'real fits only: vendor, low fit and the known user are out');
  const g = j.leads.find((l: any) => l.username === 'u_good1');
  assert.equal(g.status, 'draft'); assert.match(g.message, /^hey, saw your post/); assert.ok(g.comment);
  assert.equal(j.leads.find((l: any) => l.username === 'u_good2').comment, undefined, 'only good leads get a public reply');
  assert.ok(j.seen.length > 0 && j.map.problems.length === 1);
  assert.ok(!logs.some((l) => /u_good1|client-key|server-key/.test(l)), 'logs carry no usernames or keys');
}

// ---------------------------------------------------------------- the extension against the backend
{
  mem.clear();
  pollConfig.ms = 20;
  await store.set('settings', { ...store.DEFAULT_SETTINGS, deepseekKey: 'ext-key', scoutUrl: url + '/', scoutToken: 'a'.repeat(20) });
  await store.set('product', { url: '', name: 'Acme', summary: 'payout tooling', offer: '', icp: 'freelancers paid in dollars', personas: [], painPhrases: [], buyingSignals: [], competitors: [], subredditIdeas: [], searchQueries: [] });
  await store.set('contacted', ['already_msgd']);
  await store.set('scoutCfg', { ...store.DEFAULT_SCOUT_CFG, maxSearches: 8 });
  // a lead the user already approved must never be overwritten by a re-import
  await store.putLead({ username: 'u_good2', subreddit: 'x', postUrl: '/p', postTitle: 't', snippet: 's', fit: 62, intent: 'stated', reason: 'mine', status: 'ready', message: 'my own words', source: 'scout', createdAt: 1 });

  assert.equal((await startScout()).ok, true);
  for (let i = 0; i < 400 && scoutRunning(); i++) await new Promise((x) => setTimeout(x, 10));
  assert.equal(scoutRunning(), false);
  const st = await store.get('scout');
  assert.equal(st.error, undefined, st.error);
  assert.equal(st.where, 'backend');
  assert.ok(keysSeen.includes('ext-key'));
  const leads = await store.listLeads();
  const g = leads.find((l) => l.username === 'u_good1')!;
  assert.equal(g.status, 'draft'); assert.equal(g.source, 'scout'); assert.ok(!('comment' in g), 'the public reply is stored as a comment draft, not on the lead');
  assert.equal(leads.find((l) => l.username === 'u_good2')!.message, 'my own words', 'an approved lead is never overwritten');
  assert.equal(leads.find((l) => l.username === 'u_good2')!.status, 'ready');
  assert.ok(!leads.some((l) => l.username === 'already_msgd' || l.username === 'u_vendor'));
  const opps = await store.get('opportunities');
  assert.equal(opps.length, 1); assert.equal(opps[0]!.author, 'u_good1'); assert.equal(opps[0]!.status, 'pending');
  assert.ok((await store.get('problemMap'))!.problems.length === 1 && (await store.get('scoutSeen')).length > 0);

  // wrong token => a clear error, nothing imported
  mem.set('scout', undefined as any);
  await store.set('settings', { ...(await store.get('settings')), scoutToken: 'z'.repeat(20) });
  await startScout();
  for (let i = 0; i < 100 && scoutRunning(); i++) await new Promise((x) => setTimeout(x, 10));
  assert.match((await store.get('scout')).error ?? '', /rejected the token/);
}

srv.close();
console.log('backend OK');
