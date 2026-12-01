// Rules every first-touch comment/DM/post must pass, as pure functions. Source: the founder's own message notes
// (reddit-leads/reference/messages.md): lowercase, plain, short, no dashes, no links, no product pitch, no invented experience.
// The writers call checkCopy and retry once with the complaint, so a model can't ship something that breaks a rule.

export interface CopyRules {
  max: number; // characters
  min?: number;
  /** Names that must not appear (the product, the company): first touch is a conversation, not a pitch. */
  forbid?: string[];
  /** Posts may keep capitals and a few sentences; comments and DMs are typed like a person on a phone. */
  lowercase?: boolean;
}

const LINK = /https?:\/\/|www\.|\b[a-z0-9-]+\.(com|in|io|ai|co|app|dev|org|net)\b/i;
// "when I did X", "I had the same issue", "I've been there": claims of experience the sender never had
const INVENTED = /\b(i (also |too )?(had|have had|went through|did|tried|used|was in|am in|faced)\b.{0,30}\b(same|similar|this|that|exact)\b|i'?ve been (there|through)|same (boat|here)|happened to me|my (own )?experience (with|was))\b/i;
const FILLER = /\b(great question|hope this finds you|just wanted to reach out|i came across your|quick question for you|touch base|circle back)\b/i;
const EMOJI = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u;

/** Mechanical clean-up that never changes meaning: dashes, spacing, wrapping quotes, markdown. */
export function sanitizeCopy(s: string): string {
  return s
    .replace(/\s*[—–]\s*/g, ', ') // no em/en dashes anywhere
    .replace(/\*\*|__|`/g, '')
    .replace(/^["'“”‘’]+|["'“”‘’]+$/g, '')
    .replace(/[ \t]+/g, ' ')
    .replace(/ ?\n ?/g, '\n')
    .replace(/,\s*,/g, ',')
    .trim();
}

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** null = fine, otherwise the single most important thing to fix (it is fed back to the model). */
export function checkCopy(text: string, r: CopyRules): string | null {
  const t = text.trim();
  if (!t) return 'empty';
  if (r.min && t.length < r.min) return `too short (${t.length} chars, at least ${r.min})`;
  if (t.length > r.max) return `too long (${t.length} chars, at most ${r.max})`;
  if (/[—–]/.test(t)) return 'contains an em or en dash';
  if (LINK.test(t)) return 'contains a link or domain';
  if (/#\w/.test(t)) return 'contains a hashtag';
  if (EMOJI.test(t)) return 'contains an emoji';
  if (/!/.test(t)) return 'contains an exclamation mark';
  if (FILLER.test(t)) return 'sounds like a template (filler phrase)';
  if (INVENTED.test(t)) return 'claims a personal experience that is not real';
  for (const f of r.forbid ?? []) {
    const name = f.trim();
    if (name.length >= 3 && new RegExp(`\\b${escapeRe(name)}\\b`, 'i').test(t)) return `mentions "${name}" (no product mention in a first message)`;
  }
  if (r.lowercase) {
    // "lowercase" means no Title Case / sentence-case polish. Allow I, acronyms and names, but not a message that starts every sentence with a capital.
    const sentences = t.split(/(?<=[.?])\s+/).filter((x) => x.length > 3);
    const capped = sentences.filter((x) => /^[A-Z][a-z]/.test(x)).length;
    if (sentences.length >= 2 && capped === sentences.length) return 'too polished: every sentence is capitalised';
  }
  return null;
}

/** Word count, for dwell-time maths. */
export const words = (s: string) => (s.trim() ? s.trim().split(/\s+/).length : 0);

export const COPY_STYLE =
  'STYLE: write the way a real person types on their phone. lowercase is fine, loose grammar is fine (a missing capital, "u" now and then, a trailing "?"), ' +
  'but stay readable and do not overdo typos. Short. No em dashes or en dashes anywhere (use commas or full stops). No links, no hashtags, no emojis, no exclamation marks. ' +
  'No marketing words, no "great question", no "hope this finds you well". Use words people actually say; do not use hyphenated compounds people do not type ' +
  '("ready to eat", not "ready-to-eat"). Never mention a product, company or what the sender builds. Never claim an experience the sender did not have ' +
  '("I had the same issue"); if you are not sure of a fact, hedge it ("I think", "I would guess", "have not tested this"). Use their specifics (the number, the tool, the city). ' +
  'No neatly balanced option lists; ask ONE plain question.';
