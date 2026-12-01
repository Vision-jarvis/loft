// Step 2 of the scout: turn the problem map into Reddit searches, run them politely, and drop the obvious junk before any model sees it.
import type { ProblemMap } from '../types';
import { clip, type Deps } from './deps';

export interface SearchLine {
  sub: string | null; // null = site-wide
  q: string;
  problemId: string;
  kind: 'pain' | 'situation' | 'name' | 'echo';
}

/** A post or a comment, as the scout sees it. */
export interface Cand {
  id: string; // t3_xxx / t1_xxx
  kind: 'post' | 'comment';
  author: string;
  sub: string;
  title: string; // the thread's title (for comments too)
  text: string; // body, or the comment text
  url: string; // path: /r/x/comments/abc/slug/ (comments: .../slug/commentid/)
  created: number; // ms, 0 if unknown
  score: number;
  comments: number;
  problemId?: string; // which search line found it (a hint, not a verdict)
}

const cleanQ = (q: string) => q.replace(/["()':]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 100);
const wordsIn = (q: string) => q.split(/\s+/).filter(Boolean).length;

/**
 * Searches for a map, best first, capped at `max`. Method (from the founder's lead-finding notes): sub-scoped queries beat site-wide ones
 * (short generic site-wide queries bring junk from random subs), so site-wide is only used for long specific phrases. Problems are
 * interleaved so one problem can't eat the whole budget; pain phrases and situation phrases alternate.
 */
export function buildSearchPlan(map: ProblemMap, max: number): SearchLine[] {
  const perProblem = map.problems
    .filter((p) => p.enabled)
    .map((p) => {
      const L: SearchLine[] = [];
      const at = (i: number) => (p.subs.length ? p.subs[i % p.subs.length]! : null);
      const add = (sub: string | null, q: string, kind: SearchLine['kind']) => {
        const c = cleanQ(q);
        if (c.length >= 4) L.push({ sub, q: c, problemId: p.id, kind });
      };
      const pw = p.theirWords;
      const sit = p.situations;
      add(at(0), pw[0] ?? '', 'pain');
      add(at(0), sit[0] ?? '', 'situation');
      add(at(1), pw[1] ?? '', 'pain');
      if (pw[0] && wordsIn(cleanQ(pw[0])) >= 4) add(null, pw[0], 'pain');
      add(at(1), sit[1] ?? '', 'situation');
      if (p.names[0] && p.subs.length) add(at(0), p.names[0], 'name');
      add(at(2), pw[2] ?? '', 'pain');
      add(at(2), sit[2] ?? '', 'situation');
      if (pw[1] && wordsIn(cleanQ(pw[1])) >= 4) add(null, pw[1], 'pain');
      if (p.names[1] && p.subs.length) add(at(1), p.names[1], 'name');
      add(at(3), pw[3] ?? '', 'pain');
      add(at(3), sit[3] ?? '', 'situation');
      for (let i = 4; i < pw.length; i++) add(at(i), pw[i] ?? '', 'pain');
      return L;
    });
  const out: SearchLine[] = [];
  const seen = new Set<string>();
  for (let i = 0; out.length < max; i++) {
    let any = false;
    for (const L of perProblem) {
      const l = L[i];
      if (!l) continue;
      any = true;
      const key = `${(l.sub ?? '-').toLowerCase()}|${l.q.toLowerCase()}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(l);
      if (out.length >= max) break;
    }
    if (!any) break;
  }
  return out;
}

// ---------------------------------------------------------------- Reddit JSON -> Cand
const BOT = /^(automoderator|\[deleted\]|reddit)$|bot$/i;
export const isRealUser = (u: string) => !!u && !BOT.test(u);

export function parseListing(j: any): { cands: Cand[]; raw: number } {
  const kids: any[] = j?.data?.children ?? [];
  const cands: Cand[] = [];
  for (const k of kids) {
    const d = k?.data;
    if (k?.kind !== 't3' || !d || d.over_18 || d.removed_by_category || !isRealUser(d.author)) continue;
    cands.push({
      id: `t3_${d.id}`,
      kind: 'post',
      author: d.author,
      sub: d.subreddit,
      title: String(d.title ?? ''),
      text: clip(String(d.selftext ?? ''), 1500),
      url: String(d.permalink ?? ''),
      created: (d.created_utc ?? 0) * 1000,
      score: d.score ?? 0,
      comments: d.num_comments ?? 0,
    });
  }
  return { cands, raw: kids.length };
}

/** A thread's comments (top two levels), as candidates. */
export function parseThread(j: any): Cand[] {
  const post = j?.[0]?.data?.children?.[0]?.data;
  if (!post) return [];
  const out: Cand[] = [];
  const walk = (kids: any[], depth: number) => {
    for (const k of kids ?? []) {
      const d = k?.data;
      if (k?.kind !== 't1' || !d) continue;
      if (isRealUser(d.author) && String(d.body ?? '').trim() && d.body !== '[removed]') {
        out.push({
          id: `t1_${d.id}`,
          kind: 'comment',
          author: d.author,
          sub: post.subreddit,
          title: String(post.title ?? ''),
          text: clip(String(d.body), 900),
          url: String(d.permalink ?? ''),
          created: (d.created_utc ?? 0) * 1000,
          score: d.score ?? 0,
          comments: 0,
        });
      }
      if (depth < 2 && d.replies?.data?.children) walk(d.replies.data.children, depth + 1);
    }
  };
  walk(j?.[1]?.data?.children ?? [], 1);
  return out;
}

// ---------------------------------------------------------------- fetching, politely
export class Blocked extends Error {}

/** GET with spacing and backoff. Three 429s/403s in a row mean Reddit wants us to stop: throws Blocked. */
export function politeFetch(deps: Deps, gapMs = 1100) {
  let last = 0;
  let strikes = 0; // rate limits / server errors in a row
  let forbidden = 0; // 403s in a row: one is a private sub, six in a row is Reddit blocking us
  return async (path: string): Promise<any | null> => {
    for (let attempt = 0; attempt < 3; attempt++) {
      const wait = last + gapMs * (0.8 + Math.random() * 0.8) - deps.now();
      if (wait > 0) await deps.sleep(wait);
      last = deps.now();
      try {
        const j = await deps.rj(path);
        strikes = forbidden = 0;
        return j;
      } catch (e) {
        const st = String((e as Error).message);
        if (st === '404') return null; // no such sub
        if (st === '403') {
          if (++forbidden >= 6) throw new Blocked('Reddit keeps refusing requests (403). Make sure you are logged in to Reddit in this browser, then run the scout again.');
          return null; // private or banned sub: skip it
        }
        if (st === '429' || /^5\d\d$/.test(st)) {
          if (++strikes >= 3) throw new Blocked(`Reddit is rate limiting (${st}). Wait a few minutes and run the scout again.`);
          await deps.sleep(4000 * 2 ** attempt);
          continue;
        }
        return null;
      }
    }
    return null;
  };
}

const tOf = (days: number) => (days <= 7 ? 'week' : days <= 31 ? 'month' : 'year');

export const searchPath = (l: SearchLine, days: number) =>
  `${l.sub ? `/r/${encodeURIComponent(l.sub)}` : ''}/search.json?q=${encodeURIComponent(l.q)}${l.sub ? '&restrict_sr=1' : ''}&sort=new&t=${tOf(days)}&limit=100`;

// ---------------------------------------------------------------- the cheap filter
export interface FilterCtx {
  now: number;
  days: number;
  me: string;
  seen: Set<string>; // ids already graded
  known: Set<string>; // lowercase usernames already a lead or already messaged
}

const SELLER = /\[(hiring|for hire|promo|ad)\]|promo code|discount code|use my (referral|code)|link in (bio|comments)|dm me for/i;
const normTitle = (t: string) => t.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();

/**
 * Drops what no model needs to read: seen, too old, bots, the user themselves, people already known, adult, sellers' boilerplate,
 * near-empty text, cross-posts. One candidate per author (the newest), newest first.
 */
export function prefilter(cands: Cand[], x: FilterCtx): Cand[] {
  const cutoff = x.now - x.days * 86_400_000;
  const me = x.me.toLowerCase();
  const byAuthor = new Map<string, Cand>();
  for (const c of cands) {
    const a = c.author.toLowerCase();
    if (x.seen.has(c.id) || a === me || x.known.has(a) || !isRealUser(c.author)) continue;
    if (c.created && c.created < cutoff) continue;
    if ((c.kind === 'post' ? c.title + c.text : c.text).trim().length < (c.kind === 'post' ? 30 : 40)) continue;
    if (SELLER.test(c.title + ' ' + c.text)) continue;
    const cur = byAuthor.get(a);
    if (!cur || c.created > cur.created) byAuthor.set(a, c);
  }
  const titles = new Set<string>();
  const out: Cand[] = [];
  for (const c of [...byAuthor.values()].sort((a, b) => b.created - a.created)) {
    if (c.kind === 'post') {
      const t = normTitle(c.title);
      if (t && titles.has(t)) continue;
      titles.add(t);
    }
    out.push(c);
  }
  return out;
}

/** Round-robin across groups so the first N graded come from every search, not just the first search. */
export function interleave<T>(groups: T[][]): T[] {
  const out: T[] = [];
  for (let i = 0; groups.some((g) => i < g.length); i++) for (const g of groups) if (i < g.length) out.push(g[i]!);
  return out;
}

/** Drop repeats while keeping the order (interleaving is the point): one per id, per author, and per cross-posted title. */
export function dedupeOrdered(cands: Cand[]): Cand[] {
  const ids = new Set<string>();
  const authors = new Set<string>();
  const titles = new Set<string>();
  const out: Cand[] = [];
  for (const c of cands) {
    const a = c.author.toLowerCase();
    const t = c.kind === 'post' ? normTitle(c.title) : '';
    if (ids.has(c.id) || authors.has(a) || (t && titles.has(t))) continue;
    ids.add(c.id);
    authors.add(a);
    if (t) titles.add(t);
    out.push(c);
  }
  return out;
}
