const test = require('node:test');
const assert = require('node:assert/strict');
const C = require('../media/compose.js');

test('the @ token is the word being typed before the caret, at the start or after a space', () => {
  assert.deepEqual(C.atToken('@', 1), { start: 0, end: 1, q: '' });
  assert.deepEqual(C.atToken('fix @back', 9), { start: 4, end: 9, q: 'back' });
  assert.deepEqual(C.atToken('fix @back now', 9), { start: 4, end: 9, q: 'back' }, 'only the text before the caret counts');
  assert.equal(C.atToken('me@example.com', 14), null, 'an email address is not a mention');
  assert.equal(C.atToken('@a b', 4), null, 'a space ends it');
});

test('@browser: turns web browsing on, and is stripped before sending', () => {
  assert.equal(C.hasWeb('@browser: what is hot'), true);
  assert.equal(C.hasWeb('look at @browser: this'), true);
  assert.equal(C.hasWeb('no browsing here'), false);
  assert.equal(C.hasWeb('@browser'), false, 'the colon completes it');
  assert.deepEqual(C.takeWeb('@browser: what is hot in r/saas'), { web: true, text: 'what is hot in r/saas' });
  assert.deepEqual(C.takeWeb('  plain  '), { web: false, text: 'plain' });
});

test('the toggle writes and removes the token', () => {
  assert.equal(C.withWeb('hello', true), '@browser: hello');
  assert.equal(C.withWeb('@browser: hello', true), '@browser: hello');
  assert.equal(C.withWeb('@browser: hello', false), 'hello');
  assert.equal(C.withWeb('hello', false), 'hello');
});

const RELS = ['.gitignore', 'backend/server.ts', 'docs/ux-tickets.md', 'entrypoints/background.ts', 'entrypoints/sidepanel/App.tsx', 'entrypoints/sidepanel/index.html'];

test('with nothing typed the picker shows the tree in order: a folder, then what is in it', () => {
  const rows = C.rankContext(RELS, '').map(i => `${i.kind}:${i.rel}`);
  assert.deepEqual(rows.slice(0, 5), ['file:.gitignore', 'folder:backend', 'file:backend/server.ts', 'folder:docs', 'file:docs/ux-tickets.md']);
  assert.ok(rows.indexOf('folder:entrypoints/sidepanel') < rows.indexOf('file:entrypoints/sidepanel/App.tsx'));
});

test('a query ranks names that start with it first, folders before files', () => {
  assert.deepEqual(C.rankContext(RELS, 'app').map(i => i.rel), ['entrypoints/sidepanel/App.tsx']);
  assert.deepEqual(C.rankContext(RELS, 'entry').map(i => i.kind), ['folder', 'folder', 'file', 'file', 'file']);
  assert.deepEqual(C.rankContext(RELS, 'zzz'), []);
  assert.equal(C.rankContext(RELS, 'ts', 2).length, 2, 'the limit holds');
  const r = C.rankContext(RELS, 'sidepanel')[0];
  assert.deepEqual([r.kind, r.name, r.dir], ['folder', 'sidepanel', 'entrypoints']);
});

test('picking an item removes the @query and leaves the caret where it was', () => {
  assert.deepEqual(C.removeToken('fix @back now', C.atToken('fix @back', 9)), { text: 'fix now', caret: 4 });
  assert.deepEqual(C.removeToken('@back', C.atToken('@back', 5)), { text: '', caret: 0 });
  assert.deepEqual(C.removeToken('see @x', C.atToken('see @x', 6)), { text: 'see', caret: 3 });
});
