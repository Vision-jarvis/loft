// Is this extension running inside a Loft profile? Loft puts a loft.json beside the extension it installs; a store install has none.
// Inside Loft the browser's traffic goes out through the account's proxy, so anything that isn't Reddit has to be done by Pigeon's agent
// (on the person's own connection), not by this browser.
export const inLoft = (): Promise<boolean> =>
  fetch(chrome.runtime.getURL('loft.json'))
    .then((r) => r.ok)
    .catch(() => false); // a local file in the extension's own package: cheap, so not cached

export const LOFT_SITE_MESSAGE =
  "In Loft, Pigeon's agent reads your website, not this browser: the browser is on the account's proxy, and your site would see that proxy. " +
  'Ask Claude to run agent_setup, or run `pigeon agent setup` in a terminal.';
