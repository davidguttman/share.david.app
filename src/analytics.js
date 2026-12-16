// Built into both deferred assets. The SDK owns the one automatic pageview.
const trackShare = (() => {
  try {
    const { origin, pathname } = location;
    if (origin !== 'https://share.david.app') return;
    const shelf = pathname === '/' || pathname === '/index.html';
    if (!shelf) {
      if (!/^\/p\/[a-z0-9]+(?:-[a-z0-9]+)*$/.test(pathname)) return;
      const node = document.querySelector('script#share-page-meta[type="application/json"]');
      if (!node) return;
      const meta = JSON.parse(node.textContent);
      if (meta?.listed !== true || meta.url !== origin + pathname) return;
    }

    const src = 'https://events.share.david.app/sdk.js';
    if (document.querySelector(`script[src="${src}"]`)) return;
    const script = document.createElement('script');
    script.src = src;
    script.async = true;
    script.referrerPolicy = 'no-referrer';
    document.head.append(script);

    const track = (name) => {
      try {
        if (location.pathname !== pathname) return;
        window.superstructAnalytics?.track(name)?.catch(() => {});
      } catch { /* Analytics must never interrupt the page. */ }
    };
    // Delegate because filtering and the related-articles script replace links.
    document.addEventListener('click', (event) => {
      const link = event.target.closest?.('a[href]');
      if (!link) return;
      if (shelf) {
        if (link.matches('#items > .item > a')) track('share_open');
      } else if (link.matches('.share-actions > a') && link.textContent.trim() === 'Visit original') {
        track('original_click');
      } else if (link.matches('#related-articles .related-item > a')) {
        track('related_click');
      }
    });
    return track;
  } catch { /* Missing or malformed metadata, or blocked SDK: fail closed. */ }
})();
