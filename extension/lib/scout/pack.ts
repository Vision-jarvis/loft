// A prospect pack: the scout's output as one JSON file, so a different browser profile (its own Reddit account, its own Pigeon install)
// can import the people and drafts that are ready and start reaching out without re-running the search.
// Safety: nothing arrives pre-approved and nobody already contacted comes back. The importing profile approves its own messages.
import type { Lead } from '../types';

export const PACK_FORMAT = 'pigeon-prospects/1';

export interface Pack {
  format: typeof PACK_FORMAT;
  exportedAt: number;
  leads: Lead[];
}

const unsent = (l: Lead) => l.status === 'queued' || l.status === 'draft' || l.status === 'ready';

/** Scout leads that are still to be reached: not sent, not skipped. `slice` splits a pool between profiles ("2/3" = every 3rd, offset 1). */
export function packProspects(leads: Lead[], now = Date.now(), slice?: { index: number; of: number }): Pack {
  let ready = leads.filter((l) => l.source === 'scout' && unsent(l)).sort((a, b) => b.fit - a.fit);
  if (slice && slice.of > 1) ready = ready.filter((_, i) => i % slice.of === slice.index);
  return { format: PACK_FORMAT, exportedAt: now, leads: ready.map((l) => ({ ...l, status: l.message ? 'draft' : 'queued', error: undefined })) };
}

const str = (v: unknown, max = 2000) => (typeof v === 'string' ? v.slice(0, max) : '');

/** Parse and clean a pack. Returns the leads that may be imported, with the reasons the rest were left out. */
export function unpackProspects(text: string, known: Set<string>, me = ''): { leads: Lead[]; skipped: { username: string; why: string }[] } {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    throw new Error('That file is not valid JSON.');
  }
  const p = raw as Partial<Pack>;
  if (p?.format !== PACK_FORMAT || !Array.isArray(p.leads)) throw new Error('That is not a Pigeon prospect pack.');
  const leads: Lead[] = [];
  const skipped: { username: string; why: string }[] = [];
  const seen = new Set<string>();
  for (const x of p.leads as Partial<Lead>[]) {
    const username = str(x?.username, 40).replace(/^u\//i, '');
    if (!/^[\w-]{3,40}$/.test(username)) {
      skipped.push({ username: username || '(blank)', why: 'invalid username' });
      continue;
    }
    const k = username.toLowerCase();
    if (k === me.toLowerCase()) skipped.push({ username, why: 'that is you' });
    else if (known.has(k)) skipped.push({ username, why: 'already a lead or already messaged here' });
    else if (seen.has(k)) skipped.push({ username, why: 'listed twice' });
    else {
      seen.add(k);
      const message = str(x.message, 1200) || undefined;
      leads.push({
        username,
        subreddit: str(x.subreddit, 60),
        postUrl: str(x.postUrl, 300),
        postTitle: str(x.postTitle, 300),
        snippet: str(x.snippet, 700),
        fit: Math.min(100, Math.max(0, Number(x.fit) || 0)),
        intent: str(x.intent, 40),
        reason: str(x.reason, 300),
        status: message ? 'draft' : 'queued', // never pre-approved
        message,
        source: 'scout',
        createdAt: Date.now(),
        signal: x.signal === 'stated' || x.signal === 'situation' || x.signal === 'comment' ? x.signal : undefined,
        grade: x.grade === 'good' || x.grade === 'maybe' || x.grade === 'long' ? x.grade : undefined,
        problem: str(x.problem, 240) || undefined,
        specifics: Array.isArray(x.specifics) ? x.specifics.map((s) => str(s, 60)).filter(Boolean).slice(0, 3) : undefined,
        postedAt: typeof x.postedAt === 'number' ? x.postedAt : undefined,
      });
    }
  }
  return { leads, skipped };
}
