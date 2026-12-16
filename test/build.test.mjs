import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

await import('../scripts/build.mjs');

test('build emits the static entrypoint and versioned assets', async () => {
  const html = await readFile('dist/index.html', 'utf8');
  const css = await readFile('dist/assets/app.v2.css', 'utf8');
  const js = await readFile('dist/assets/app.v1.js', 'utf8');
  assert.match(html, /David’s share shelf/);
  assert.match(html, /assets\/app\.v2\.css/);
  assert.match(css, /--accent/);
  assert.match(css, /\.summary-card/);
  assert.match(css, /\.summary-stats/);
  assert.match(css, /\.masthead h1/);
  assert.match(css, /\.search::before/);
  assert.doesNotMatch(css, /↗/);
  assert.match(css, /cursor: pointer/);
  assert.match(js, /index\.json/);
  assert.match(js, /metaParts\.join\(' · '\)/);
  assert.match(js, /\.share-page article h2, \.masthead h1/);
  assert.match(js, /:scope > \.item > a/);
  assert.match(js, /MutationObserver/);
  assert.match(js, /li\.addEventListener\('click'/);
  assert.match(js, /link\.click\(\)/);
  assert.match(js, /\.share-page article h2, \.item > a/);
  assert.match(js, /\['red', 'green', 'blue'\]/);
});

const production = 'https://share.david.app';
const sdk = 'https://events.share.david.app/sdk.js';
const canonical = '/p/ai-computers';
const listed = JSON.stringify({ listed: true, url: production + canonical });
const render = 'dist/assets/app.v1.js';
const wasabi = 'dist-wasabi/assets/archwave-editorial-v1.js';

// Execute the published classic scripts without fetching analytics or touching the clipboard.
async function page({ origin = production, pathname = canonical, meta = listed,
  asset = render, denyCopy = false, failSDK = false } = {}) {
  const scripts = [];
  const events = [];
  const listeners = [];
  const button = { textContent: 'Copy link', addEventListener(_, fn) { this.click = fn; } };
  const document = {
    querySelector(selector) {
      if (selector === 'script#share-page-meta[type="application/json"]' && meta !== null) return { textContent: meta };
      if (selector === '[data-copy-url]') return button;
      if (selector === 'script[src="' + sdk + '"]') return scripts[0];
    },
    querySelectorAll() { return []; },
    createElement(tag) { return { tag }; },
    head: { append(script) { scripts.push(script); } },
    addEventListener(type, fn) { if (type === 'click') listeners.push(fn); },
  };
  const context = {
    document, location: { origin, pathname, href: origin + pathname + '?private=value#secret' },
    setTimeout() {},
    navigator: { clipboard: { async writeText() { if (denyCopy) throw Error('denied'); } } },
    window: { superstructAnalytics: { track(...args) {
      if (failSDK) throw Error('blocked');
      events.push(args);
    } } },
  };
  const load = async file => runInNewContext(await readFile(file, 'utf8'), context);
  await load(asset);
  const click = (selector, textContent = 'private title') => {
    const link = { matches: s => s === selector, textContent, href: 'https://private.example/' };
    for (const fn of listeners) fn({ target: { closest: s => s === 'a[href]' ? link : null } });
  };
  return { scripts, events, click, button, load };
}

test('both shelf URLs load one async SDK and send only share_open for a result', async () => {
  for (const pathname of ['/', '/index.html']) {
    const { scripts, events, click } = await page({ pathname, meta: null });
    assert.equal(scripts.length, 1);
    assert.equal(scripts[0].src, sdk);
    assert.equal(scripts[0].async, true);
    assert.equal(scripts[0].referrerPolicy, 'no-referrer');
    click('#items > .item > a');
    click('.share-actions > a', 'Visit original');
    assert.deepEqual(events, [['share_open']]);
  }
});

for (const asset of [render, wasabi]) {
  test(asset + ': only listed canonical pages can load the SDK or track', async () => {
    for (const options of [
      { origin: 'https://preview.example', pathname: '/' }, { origin: 'http://share.david.app' },
      { pathname: '/p/kBXHHa_WBZD06O96' }, { pathname: '/index.html/' },
      { meta: null }, { meta: '{' }, { meta: 'null' }, { meta: '{}' },
      { meta: listed.replace('true', 'false') }, { meta: listed.replace('true', '"true"') },
      { meta: listed.replace('https:', 'http:') }, { meta: listed.replace(canonical, canonical + '?secret') },
      ...['/other', '/p/', '/p/a/b', '/p/a%2Fb', '/p/a.html', '/p/a/'].map(pathname =>
        ({ pathname, meta: JSON.stringify({ listed: true, url: production + pathname }) })),
    ]) {
      const { scripts, events, click, button } = await page({ asset, ...options });
      click('.share-actions > a', 'Visit original');
      await button.click();
      assert.deepEqual(scripts, [], JSON.stringify(options));
      assert.deepEqual(events, [], JSON.stringify(options));
    }
  });

  test(asset + ': listed actions are name-only; the SDK owns pageview', async () => {
    const { scripts, events, click, button } = await page({ asset });
    assert.equal(scripts.length, 1);
    assert.equal(scripts[0].src, sdk);
    click('article a');
    click('.share-actions > a', 'Something else');
    click('.share-actions > a', 'Visit original');
    click('#related-articles .related-item > a');
    await button.click();
    assert.equal(button.textContent, 'Copied');
    assert.deepEqual(events, [['original_click'], ['related_click'], ['copy_link']]);
  });

  test(asset + ': denied copy sends nothing; SDK failure does not break copy', async () => {
    const denied = await page({ asset, denyCopy: true });
    await assert.rejects(denied.button.click(), /denied/);
    assert.deepEqual(denied.events, []);
    const blocked = await page({ asset, failSDK: true });
    await blocked.button.click();
    assert.equal(blocked.button.textContent, 'Copied');
  });
}

test('co-loaded scripts do not double load the SDK or double count actions', async () => {
  const { scripts, events, load, click } = await page();
  await load(wasabi);
  click('#related-articles .related-item > a');
  assert.equal(scripts.length, 1);
  assert.deepEqual(events, [['related_click']]);
});

test('Wasabi source is the verified public asset plus only a copy success hook', async () => {
  const source = await readFile('src/wasabi/archwave-editorial-v1.js', 'utf8');
  const baseline = source.replace("    trackShare?.('copy_link');\n", '');
  assert.equal(createHash('sha256').update(baseline).digest('hex'),
    '17c2f931daa131ea8b517439b94e9e2bf89432cc2a4a76ccb97135154c07d337');
});
