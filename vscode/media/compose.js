// The composer's text rules, shared by the webview (window.PigeonCompose), the extension host and the node tests:
// the inline `@browser:` token that turns web browsing on, the `@` context picker's token and ranking.
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.PigeonCompose = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  const WEB_G = /(^|\s)@browser:[ \t]?/g;
  const WEB = /(^|\s)@browser:/;

  // The `@word` being typed right before the caret ("fix @back" -> {start, end, q: 'back'}), else null.
  function atToken(text, caret) {
    const upto = String(text).slice(0, caret == null ? text.length : caret);
    const m = /(^|\s)@([^\s@]*)$/.exec(upto);
    return m ? { start: upto.length - m[2].length - 1, end: upto.length, q: m[2] } : null;
  }

  const hasWeb = text => WEB.test(String(text));

  // Turn web browsing on or off by writing or removing the token at the start of the text.
  function withWeb(text, on) {
    text = String(text);
    if (on && !hasWeb(text)) return '@browser: ' + text;
    if (!on && hasWeb(text)) return text.replace(WEB_G, '$1');
    return text;
  }

  // What to send: the text without the token, and whether browsing was on.
  function takeWeb(text) {
    text = String(text);
    return hasWeb(text) ? { web: true, text: text.replace(WEB_G, '$1').trim() } : { web: false, text: text.trim() };
  }

  const baseName = p => p.split('/').pop();
  const dirName = p => (p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : '');

  // Files and folders for the picker. `rels` are workspace-relative file paths. Empty query: the tree in order (folder row, then its
  // files); otherwise names that start with the query first, then names that contain it, then paths that contain it.
  function rankContext(rels, q, limit) {
    limit = limit || 60;
    const files = [...new Set(rels)].sort((a, b) => a.localeCompare(b));
    const item = (kind, rel) => ({ kind, rel, name: baseName(rel), dir: dirName(rel) });
    if (!q) {
      const out = [], seen = new Set();
      for (const rel of files) {
        const parts = rel.split('/');
        for (let i = 1; i < parts.length; i++) {
          const d = parts.slice(0, i).join('/');
          if (!seen.has(d)) { seen.add(d); out.push(item('folder', d)); }
        }
        out.push(item('file', rel));
        if (out.length >= limit) break;
      }
      return out.slice(0, limit);
    }
    const needle = q.toLowerCase();
    const folders = new Set();
    for (const rel of files) { const parts = rel.split('/'); for (let i = 1; i < parts.length; i++) folders.add(parts.slice(0, i).join('/')); }
    const score = it => {
      const n = it.name.toLowerCase();
      if (n === needle) return 0;
      if (n.startsWith(needle)) return 1;
      if (n.includes(needle)) return 2;
      return it.rel.toLowerCase().includes(needle) ? 3 : -1;
    };
    return [...[...folders].map(d => item('folder', d)), ...files.map(f => item('file', f))]
      .map(it => [score(it), it]).filter(([s]) => s >= 0)
      .sort((a, b) => a[0] - b[0] || (a[1].kind === b[1].kind ? 0 : a[1].kind === 'folder' ? -1 : 1) || a[1].rel.length - b[1].rel.length || a[1].rel.localeCompare(b[1].rel))
      .slice(0, limit).map(([, it]) => it);
  }

  // After choosing an item: the text with the `@query` removed (and the space it leaves), and where the caret goes.
  function removeToken(text, tok) {
    let end = tok.end;
    if (text[end] === ' ') end++;
    const before = text.slice(0, tok.start).replace(/[ \t]$/, tok.start > 0 && text[end] ? ' ' : '');
    return { text: before + text.slice(end), caret: before.length };
  }

  return { atToken, hasWeb, withWeb, takeWeb, rankContext, removeToken };
});
