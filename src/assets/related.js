/* Related summaries: exact tag identity, immutable per-release indexes. */
(() => {
  const rank = (indexes, current) => {
    const candidates = new Map();
    const tags = new Set(current.tags);
    for (const index of indexes) for (const page of index.pages) {
      if (page.id === current.id || page.kind !== 'summary') continue;
      const url = new URL(page.url);
      if (url.origin !== 'https://share.david.app' || !url.pathname.startsWith('/p/')) continue;
      const shared = new Set(page.tags.filter(tag => tags.has(tag))).size;
      if (shared) candidates.set(page.id, { ...page, shared });
    }
    return [...candidates.values()].sort((a,b) => b.shared-a.shared || Date.parse(b.created)-Date.parse(a.created) || a.id.localeCompare(b.id)).slice(0,5);
  };
  // Export the pure selection function for dependency-free regression tests.
  if (typeof module !== 'undefined') module.exports = { rank };
  if (typeof document === 'undefined') return;
  const origin = 'https://haku-share-pages.s3.us-west-2.wasabisys.com';
  const metaNode = document.querySelector('#share-page-meta');
  if (!metaNode) return;
  const meta = JSON.parse(metaNode.textContent);
  if (meta.kind !== 'summary' || !meta.tag_ids?.length) return;
  const json = async (url, cache = 'default') => {
    const response = await fetch(url, { cache, signal: AbortSignal.timeout(10000) });
    if (!response.ok) throw new Error(`Related index: HTTP ${response.status}`);
    return response.json();
  };
  (async () => {
    const catalog = await json(`${origin}/tags/current.json`, 'no-cache');
    const ids = [...new Set(meta.tag_ids)].filter(id => catalog.tags[id]);
    const indexes = await Promise.all(ids.map(id => json(`${origin}/${catalog.tags[id].key}`)));
    const related = rank(indexes, meta);
    if (!related.length) return;
    const box = document.createElement('details'); box.id = 'related-articles'; box.open = true;
    const summary = document.createElement('summary'); summary.textContent = 'Related articles';
    const toggle = document.createElement('span'); toggle.className = 'related-toggle'; toggle.setAttribute('aria-hidden','true'); summary.append(toggle); box.append(summary);
    const list = document.createElement('ol'); list.className = 'related-items';
    for (const page of related) {
      const item = document.createElement('li'); item.className = 'related-item';
      const link = document.createElement('a'); link.href = page.url; link.textContent = page.title; item.append(link);
      const desc = document.createElement('p'); desc.textContent = page.description; item.append(desc);
      const info = document.createElement('div'); info.className = 'related-meta';
      info.textContent = [new Date(page.created).toLocaleDateString(), ...page.tags].join(' · '); item.append(info);
      list.append(item);
    }
    box.append(list); document.querySelector('.share-page article').after(box);
    document.dispatchEvent(new CustomEvent('share:related-loaded', {detail: {ids:related.map(p=>p.id),release:catalog.release}}));
  })().catch(error => { console.warn('Related articles unavailable:', error.message); });
})();
