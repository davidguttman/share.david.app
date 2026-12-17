# share.david.app

A low-maintenance sharing shelf. The app and shared CSS/JS are deployed as a Render Static Site. Published HTML pages and the public index live in Wasabi, so publishing content does not trigger a deploy.

## Content layout

- `pages/<random-id>.html` — complete HTML documents, unlisted by default
- `assets/<random-id>/...` — page-specific files
- `index.json` — metadata for pages intentionally listed on the front page

Published documents can use the shared assets:

```html
<link rel="stylesheet" href="https://share.david.app/assets/app.v2.css">
<script defer src="https://share.david.app/assets/app.v1.js"></script>
```

### Summary components

Long-form summaries can compose the shared classes below rather than embedding page-specific CSS:

- `summary-document` — article wrapper
- `summary-lead`, `summary-callout`, `summary-takeaway` — emphasized text blocks
- `summary-stats` + `summary-stat` — quantitative highlights
- `summary-section`, `summary-kicker`, `summary-section-intro` — section hierarchy
- `summary-cards` + `summary-card` — one focused idea per card
- `summary-cards--compact` — optional two-column card layout
- `summary-quotes` + `summary-quote` — quote grid
- `summary-source` — source/footer treatment

These primitives are mobile-first and use the shared color variables, including dark mode.

## Render

- Build command: `npm run build`
- Publish directory: `dist`
- Rewrite: `/p/*` → Wasabi `pages/*.html`

## Development

```sh
npm run check
python -m http.server -d dist 8080
```

## Aggregate analytics rollout

Both deferred assets include `src/analytics.js` at build time. Only the production
shelf (`/`, `/index.html`) and canonical lowercase slug pages with matching
`script#share-page-meta[type="application/json"]` (`listed: true`, exact absolute
`url` without query or fragment) load the asynchronous Superstruct Marketing SDK.
The SDK sends its own pageview. Application calls pass only an event name:
`share_open` for a shelf result, `copy_link` after clipboard success,
`original_click` for Visit original, or `related_click` for a related article.
No search strings, link targets, titles, URL parameters, or identifiers are passed.
Actions before SDK availability are dropped; navigation never waits.

1. Provision the dedicated https://events.share.david.app/sdk.js and collector
   for https://share.david.app before deployment. Configure that origin separately;
   `registry.example.json` is the Marketing definition, not an origin configuration.
   Refresh it from the public Wasabi index as listings change:

   ```sh
   node scripts/registry-example.mjs > registry.example.json.tmp &&
     mv registry.example.json.tmp registry.example.json
   ```

   Stop on failure: paths must be canonical and at most 120 characters, with
   at most 96 unique paths including both shelf routes. Never truncate the list,
   omit `paths`, use `"any"`, or add ID aliases. Review the diff before an authorized
   operator runs Marketing's `analytics-configure --tenant <tenant> --definition
   /absolute/path/to/registry.example.json`. This replaces the whole registry;
   verify it with `analytics-show --tenant <tenant>`. The build never applies it.
2. Run `npm run check`. Render publishes only `dist/`, including
   `assets/app.v1.js`. This does **not** update existing Wasabi articles.
3. For the separate authorized Wasabi rollout, back up the current
   `haku-share-pages/assets/archwave-editorial-v1.js` and its object headers.
   Before first replacement verify SHA-256
   `17c2f931daa131ea8b517439b94e9e2bf89432cc2a4a76ccb97135154c07d337`;
   stop and reconcile upstream changes on mismatch. Replace **only** that key
   with `dist-wasabi/assets/archwave-editorial-v1.js`, preserving JS MIME type,
   cache policy and public access. Do not sync directories or republish HTML,
   index, tags or CSS. Restore the saved object for rollback.
4. After caches refresh, verify one SDK request/pageview per eligible document
   and none on aliases, previews or unlisted pages. Check copy feedback and
   navigation with the SDK blocked as well.
