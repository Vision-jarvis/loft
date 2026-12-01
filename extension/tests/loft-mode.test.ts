// In a Loft profile the extension must not fetch the product website itself: that browser is on the account's proxy.
import assert from 'node:assert/strict';

(globalThis as any).chrome = { runtime: { getURL: (p: string) => `chrome-extension://x/${p}` } };
const fetched: string[] = [];
let loft = true;
(globalThis as any).fetch = async (url: string) => {
  fetched.push(url);
  if (url.endsWith('/loft.json')) return { ok: loft, status: loft ? 200 : 404 };
  return { ok: false, status: 503, text: async () => '' };
};

const { scrapeSite } = await import('../lib/brain');
const { LOFT_SITE_MESSAGE } = await import('../lib/loft');

// inside Loft: refused with the explanation, and the product site is never contacted
await assert.rejects(() => scrapeSite('https://myproduct.example'), (e: Error) => e.message === LOFT_SITE_MESSAGE);
assert.deepEqual(fetched, ['chrome-extension://x/loft.json']);
assert.match(LOFT_SITE_MESSAGE, /agent_setup/);

// a store install (no loft.json) is unchanged: it goes on to fetch the site
loft = false;
(globalThis as any).fetch = async (url: string) => {
  fetched.push(url);
  return { ok: false, status: 503, text: async () => '' };
};
await assert.rejects(() => scrapeSite('https://myproduct.example'), /Could not fetch https:\/\/myproduct\.example \(503\)/);
console.log('loft mode OK');
