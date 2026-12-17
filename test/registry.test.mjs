import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import test from 'node:test';

function generate(paths) {
  const pages = paths.map(path => ({ url: 'https://share.david.app' + path }));
  return spawnSync(process.execPath, ['--input-type=module', '-e', `
    globalThis.fetch = async () => ({ ok: true, json: async () => JSON.parse(process.argv[1]) });
    await import('./scripts/registry-example.mjs');
  `, JSON.stringify({ pages })], { encoding: 'utf8' });
}

const articles = Array.from({ length: 93 }, (_, i) => '/p/article-' + i);
const longest = '/p/' + 'a'.repeat(117);
const full = [...articles, longest];

test('registry example and generated definition fit analytics-configure', async () => {
  const example = JSON.parse(await readFile('registry.example.json', 'utf8'));
  const result = generate([...full, longest]);
  assert.equal(result.status, 0, result.stderr);
  const generated = JSON.parse(result.stdout);
  assert.deepEqual(generated.paths, ['/', '/index.html', ...full.toSorted()]);
  for (const definition of [example, generated]) {
    const { paths } = definition;
    assert.deepEqual(definition, {
      events: ['pageview', 'share_open', 'copy_link', 'original_click', 'related_click'],
      paths, campaigns: [], referrers: [],
    });
    assert.deepEqual(paths.slice(0, 2), ['/', '/index.html']);
    assert.ok(paths.length <= 96 && new Set(paths).size === paths.length);
    for (const path of paths.slice(2)) {
      assert.ok(path.length <= 120);
      assert.match(path, /^\/p\/[a-z0-9]+(?:-[a-z0-9]+)*$/);
    }
  }
});

for (const [reason, paths] of [
  ['97 paths', [...full, '/p/extra']],
  ['121 characters', [longest + 'a']],
  ['noncanonical URL', ['/p/example?query=ignored']],
]) {
  test(`registry fails without output for ${reason}`, () => {
    const result = generate(paths);
    assert.notEqual(result.status, 0);
    assert.equal(result.stdout, '');
  });
}
