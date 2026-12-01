// Step 1 of the scout: think. From the ICP, work out what goes wrong in these people's lives and how they would say it on Reddit.
// Everything downstream (queries, grading, messages) is driven by this map, so it is editable in the panel.
import { productBrief } from '../brain';
import type { Problem, ProblemMap, Product } from '../types';
import { clip, type Deps } from './deps';

const strs = (a: unknown, max: number, len = 140): string[] =>
  [...new Set((Array.isArray(a) ? a : []).map((x) => String(x ?? '').trim()).filter(Boolean).map((x) => clip(x, len)))].slice(0, max);

const sub = (s: string) => s.replace(/^\/?r\//i, '').replace(/[^\w]/g, '').trim();

/** Turn whatever the model returned into a valid ProblemMap. Never throws; unusable problems are dropped. */
export function normalizeMap(raw: unknown, icp: string, now = Date.now()): ProblemMap {
  const r = (raw ?? {}) as Record<string, unknown>;
  const list = Array.isArray(r.problems) ? (r.problems as Record<string, unknown>[]) : [];
  const problems: Problem[] = [];
  for (const p of list) {
    const statement = String(p?.statement ?? '').trim();
    const theirWords = strs(p?.theirWords, 8);
    const situations = strs(p?.situations, 6);
    if (!statement || (!theirWords.length && !situations.length)) continue; // nothing to search with
    const sev = Number(p.severity);
    problems.push({
      id: `p${problems.length + 1}`,
      statement: clip(statement, 200),
      who: clip(String(p.who ?? '').trim(), 160),
      severity: Number.isFinite(sev) ? Math.min(5, Math.max(1, Math.round(sev))) : 3,
      theirWords,
      situations,
      names: strs(p.names, 8, 60),
      subs: [...new Set(strs(p.subs, 8, 40).map(sub).filter(Boolean))].slice(0, 6),
      enabled: true,
    });
  }
  problems.sort((a, b) => b.severity - a.severity);
  problems.forEach((p, i) => (p.id = `p${i + 1}`));
  return {
    icp,
    reasoning: clip(String(r.reasoning ?? '').trim(), 1500),
    problems: problems.slice(0, 10),
    excludes: strs(r.excludes, 10, 120),
    builtAt: now,
  };
}

const SYSTEM =
  'You are a customer-discovery researcher. You are given an ideal customer profile (ICP). Work out WHY these people would ever write on Reddit and WHAT they would write. ' +
  'Think like the buyer, never like the seller: use the buyer\'s vocabulary, not the product\'s. Respond in json only. Schema: ' +
  '{"reasoning":str (write this FIRST, 5-8 sentences: who they are, what their week looks like, where it breaks, what they already tried, what words they use),' +
  '"problems":[{"statement":str (the problem, one plain sentence),"who":str,"severity":1-5,' +
  '"theirWords":[5-8 post TITLES exactly as a sufferer would type them: lowercase, informal, specific, no marketing words],' +
  '"situations":[3-6 posts people write while IN the situation without ever naming the pain, e.g. "planning X in December"],' +
  '"names":[competitors, tools, platforms, places they would mention],' +
  '"subs":[3-6 real subreddit names without r/, niche first]}],' +
  '"excludes":[6-10 patterns that LOOK like a fit but are not: vendors posing as askers, advice posts written as questions, already-solved updates, slang that matches a keyword, people in crisis]}. ' +
  '6-9 problems, most painful first. At least 2 of them must be reachable only through situations (people who have the problem and never post about it). ' +
  'Prefer problems with a visible trigger and a near-term need over vague wishes. Use only subreddits you are confident exist.';

/** The brain's "what are the problems these people face" step. One model call. */
export async function thinkProblems(deps: Deps, icp: string, product: Product | null): Promise<ProblemMap> {
  const text = icp.trim() || product?.icp || '';
  if (!text) throw new Error('Write the ICP first (who you sell to and the situation they are in), or describe your product in Setup.');
  const raw = await deps.llm<unknown>({
    system: SYSTEM,
    user:
      `ICP:\n${text}` +
      (product ? `\n\nWHAT THE PRODUCT DOES (so you know which problems matter; never write posts that mention it):\n${productBrief(product)}` : '') +
      (product?.painPhrases.length ? `\n\nPHRASES THE FOUNDER ALREADY KNOWS (go beyond these, do not repeat them):\n- ${product.painPhrases.join('\n- ')}` : ''),
    maxTokens: 5000,
    temperature: 0.6,
  });
  const map = normalizeMap(raw, text, deps.now());
  if (!map.problems.length) throw new Error('The model did not return any usable problems. Try again, or make the ICP more specific.');
  return map;
}

/** One compact text block of the map, for prompts. */
export function mapBrief(map: ProblemMap): string {
  return (
    `ICP: ${map.icp}\nPROBLEMS (id: statement):\n` +
    map.problems.filter((p) => p.enabled).map((p) => `${p.id}: ${p.statement} [${p.who}]`).join('\n') +
    (map.excludes.length ? `\nNOT A FIT: ${map.excludes.join(' | ')}` : '')
  );
}
