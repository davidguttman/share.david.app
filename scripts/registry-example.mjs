// Operator review only; not part of the static build or a registry write.
const response = await fetch('https://haku-share-pages.s3.us-west-2.wasabisys.com/index.json');
if (!response.ok) throw Error(`Public index returned HTTP ${response.status}`);
const { pages } = await response.json();
const origin = 'https://share.david.app';
const articles = pages.map(({ url }) => {
  const { pathname } = new URL(url);
  if (!/^\/p\/[a-z0-9]+(?:-[a-z0-9]+)*$/.test(pathname) || url !== origin + pathname) {
    throw Error('Unexpected URL in public index; review before updating the registry');
  }
  if (pathname.length > 120) throw Error('Registry path exceeds 120 characters; review the public index');
  return pathname;
});
const paths = ['/', '/index.html', ...new Set(articles.sort())];
if (paths.length > 96) throw Error('Registry exceeds 96 paths including shelf routes; review listings');
console.log(JSON.stringify({
  events: ['pageview', 'share_open', 'copy_link', 'original_click', 'related_click'],
  paths,
  campaigns: [],
  referrers: [],
}, null, 2));
