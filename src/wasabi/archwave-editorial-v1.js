(() => {
  // Read the semantic title before chroma rendering duplicates its text.
  const title = document.querySelector('.share-page > header h1');
  if (title) {
    const length = Array.from(title.textContent.trim()).length;
    if (length > 140) title.classList.add('share-title--long');
    else if (length > 80) title.classList.add('share-title--medium');
  }

  // Replace the decorative CSS masthead with keyboard-accessible navigation.
  const header = document.querySelector('.share-page > header');
  if (header && !header.querySelector('.share-brand')) {
    const style = document.createElement('style');
    style.textContent = `
      .share-page > header.share-header-linked::before { display: none; }
      .share-page .share-brand {
        display: block;
        margin: 0 0 1.4rem;
        color: var(--pink);
        font: 600 .65rem/1.2 var(--mono-font);
        letter-spacing: .14em;
      }
      .share-page .share-brand a { color: inherit; text-decoration: none; }
      .share-page .share-brand a:hover { text-decoration: underline; }
      .share-page .share-brand a:focus-visible { outline: 2px solid currentColor; outline-offset: 4px; }
      @media (max-width: 640px) {
        .share-page .share-brand { margin-bottom: 1.05rem; }
      }
    `;
    document.head.append(style);
    const brand = document.createElement('div');
    brand.className = 'share-brand';
    const home = document.createElement('a');
    home.href = 'https://share.david.app/';
    home.textContent = 'SHARE.DAVID.APP';
    brand.append(home, document.createTextNode('  /  PUBLIC NOTE'));
    header.prepend(brand);
    header.classList.add('share-header-linked');
  }

  const indexUrl = 'https://haku-share-pages.s3.us-west-2.wasabisys.com/index.json';
  const items = document.querySelector('#items');
  const status = document.querySelector('#status');
  const search = document.querySelector('#search');

  if (items && status && search) {
    let pages = [];
    const render = () => {
      const query = search.value.trim().toLowerCase();
      const shown = pages.filter((page) => [page.title, page.description, ...(page.tags || [])].join(' ').toLowerCase().includes(query));
      items.replaceChildren(...shown.map((page) => {
        const li = document.createElement('li');
        li.className = 'item';
        const link = document.createElement('a');
        link.href = page.url || `/p/${page.id}`;
        link.textContent = page.title;
        li.append(link);
        if (page.description) {
          const description = document.createElement('p');
          description.textContent = page.description;
          li.append(description);
        }
        const meta = document.createElement('div');
        meta.className = 'meta';
        const metaParts = [
          ...(page.created ? [new Date(page.created).toLocaleDateString()] : []),
          ...(page.tags || []),
        ];
        meta.textContent = metaParts.join(' · ');
        if (metaParts.length) li.append(meta);
        return li;
      }));
      items.hidden = false;
      status.textContent = shown.length ? `${shown.length} shared ${shown.length === 1 ? 'thing' : 'things'}` : (query ? 'No matches.' : 'Nothing listed yet.');
    };

    fetch(indexUrl, { cache: 'no-cache' })
      .then((response) => response.ok ? response.json() : Promise.reject(new Error(`HTTP ${response.status}`)))
      .then((data) => { pages = Array.isArray(data) ? data : (data.pages || []); render(); })
      .catch(() => { status.textContent = 'Nothing listed yet.'; items.hidden = true; });
    search.addEventListener('input', render);
  }

  const copyButton = document.querySelector('[data-copy-url]');
  if (copyButton) copyButton.addEventListener('click', async () => {
    await navigator.clipboard.writeText(location.href);
    trackShare?.('copy_link');
    const original = copyButton.textContent;
    copyButton.textContent = 'Copied';
    setTimeout(() => { copyButton.textContent = original; }, 1200);
  });
})();

(() => {
  const headings = [...document.querySelectorAll('.share-page h1, .share-page article h2')];
  if (!headings.length) return;

  headings.forEach((heading) => {
    if (heading.querySelector(':scope > .chroma-stack')) return;

    const original = document.createElement('span');
    original.className = 'chroma-original';

    if (heading.matches('h2')) {
      const prompt = document.createElement('span');
      prompt.className = 'chroma-prompt';
      prompt.textContent = '>';
      original.append(prompt);
    }

    while (heading.firstChild) original.append(heading.firstChild);

    const stack = document.createElement('span');
    stack.className = 'chroma-stack';

    ['red', 'green', 'blue'].forEach((channel) => {
      const copy = original.cloneNode(true);
      copy.className = `chroma-channel chroma-channel--${channel}`;
      copy.setAttribute('aria-hidden', 'true');
      stack.append(copy);
    });

    stack.append(original);
    heading.append(stack);
    heading.classList.add('chroma-heading');
  });

  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  let timer;
  let resetTimer;

  const reset = (heading) => {
    heading.style.removeProperty('--ca-red-x');
    heading.style.removeProperty('--ca-red-y');
    heading.style.removeProperty('--ca-blue-x');
    heading.style.removeProperty('--ca-blue-y');
  };

  const schedule = () => {
    window.clearTimeout(timer);
    if (reducedMotion.matches || document.hidden) return;
    timer = window.setTimeout(pulse, 2600 + Math.random() * 4200);
  };

  const pulse = () => {
    const heading = headings[Math.floor(Math.random() * headings.length)];
    const spread = 2.4 + Math.random() * 1.8;
    const y = -0.6 + Math.random() * 1.2;

    heading.style.setProperty('--ca-red-x', `${(-spread).toFixed(2)}px`);
    heading.style.setProperty('--ca-red-y', `${y.toFixed(2)}px`);
    heading.style.setProperty('--ca-blue-x', `${spread.toFixed(2)}px`);
    heading.style.setProperty('--ca-blue-y', `${(-y).toFixed(2)}px`);

    window.clearTimeout(resetTimer);
    resetTimer = window.setTimeout(() => reset(heading), 90 + Math.random() * 80);
    schedule();
  };

  document.addEventListener('visibilitychange', schedule);
  reducedMotion.addEventListener?.('change', () => {
    headings.forEach(reset);
    schedule();
  });
  schedule();
})();
