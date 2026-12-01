// Anonymous Reddit reads. Finding people only needs public pages, so the scout never uses a login: no cookies are sent
// (credentials: 'omit'), no token, no account. Signed-out reads are limited harder than signed-in ones, so callers go slowly,
// back off on 429, and stop when Reddit keeps refusing (politeFetch). Nothing here hides what it is: on the backend the
// User-Agent names the app. It does not rotate IPs, spoof a browser, or retry around a block.
export interface AnonOpts {
  /** Backend only: browsers refuse to set a User-Agent, so the extension leaves it to the browser. */
  userAgent?: string;
  fetchImpl?: typeof fetch;
}

export function anonymousReddit(o: AnonOpts = {}) {
  const f = o.fetchImpl ?? fetch;
  return async (path: string): Promise<any> => {
    const sep = path.includes('?') ? '&' : '?';
    const res = await f(`https://www.reddit.com${path}${sep}raw_json=1`, {
      credentials: 'omit',
      cache: 'no-store',
      headers: { Accept: 'application/json', ...(o.userAgent ? { 'User-Agent': o.userAgent } : {}) },
    });
    if (!res.ok) throw new Error(String(res.status));
    return res.json();
  };
}
