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

## Content system (December 2026)

`python3 scripts/share.py --help` is the canonical publisher. Python standard
library only; no database server or Python package installation is required.
The private source of truth is `data/share.sqlite3` (ignored by Git). Never put
this database, backups, import snapshots, or credentials in a public artifact.
The CLI uses the existing credential file documented in `sharelib/base.py`.

### Daily workflow

```sh
# Manifest requires kind: summary | non-summary, title, body_html.
# Optional: description, source_url, tags, listed (default false), path.
python3 scripts/share.py tags
python3 scripts/share.py create --manifest /tmp/article.json
python3 scripts/share.py show --id <stable-id-or-current-or-old-path>
python3 scripts/share.py preview --id <id>
python3 scripts/share.py publish
python3 scripts/share.py audit --live

# Mutations are saved drafts until publish succeeds.
python3 scripts/share.py edit --id <id> --manifest /tmp/changes.json
python3 scripts/share.py tag --id <id> 'AI' 'writing'
python3 scripts/share.py list --id <id>
python3 scripts/share.py unlist --id <id>
python3 scripts/share.py delete --id <id>
python3 scripts/share.py publish
```

Use the source title without an added Summary/Preview label. Generate tags with
agent judgment, consulting `tags` first; the CLI does not guess them. Exact tag
names are identities (AI and AI engineering are different). The source URL is
sanitized using the existing allowlist. Indexed summaries require tags; listing
a random-path page assigns a readable slug and preserves its old URL as a
redirect. Stable database IDs remain unchanged when paths change. Creation
dates are preserved on edits. Slug collisions fail rather than overwrite.
Deletion is a soft delete with a noindex removal page, including at old aliases.

### Publication and related articles

- Rendered article HTML and the existing homepage index remain in Wasabi.
- Summary pages load content-addressed related CSS/JS directly from Wasabi.
  No Render deployment is necessary for content updates.
- `tags/current.json` is a revalidated public catalog. It points to immutable
  per-tag indexes in `releases/<release>/tags/<tag-id>.json`.
- Only **listed summaries** enter tag indexes. Non-summary pages are excluded from the summary homepage and tag indexes.
  Their separate listing is `non-summaries/index.json`. The front page merges both indexes (summaries and non-summaries), newest first; tag indexes and related articles stay summary-only. Unlisted summaries can recommend public summaries,
  but never become candidates themselves.
- The browser fetches the catalog and all matching tag indexes, merges by stable
  ID, excludes itself, ranks by distinct shared tags then publication date then
  stable ID, and renders at most three. No semantic tag matching or aliases.
- Publishing builds a consistent snapshot of one kind only.
  `publish` (and `build`/`audit`) defaults to `--kind summary`; use
  `publish --kind non-summary` for non-summary pages. The pipelines have
  disjoint page/redirect sets, indexes and release fingerprints. Invalid drafts,
  live drift and pending edits of the other kind are never processed. Page kind
  is immutable to prevent silently crossing publication ownership.
  Shared path collision protection and the private database lock remain global. Changed objects are
  uploaded and read back, and page URLs are verified through share.david.app.
  The catalog switches only after all page/index artifacts are verified, then
  the homepage index is updated. These two public pointers are sequential, not
  a cross-object transaction; a failed release is recorded and retryable.
- A single-writer filesystem lock protects the local database. Drift detection
  checks only objects that would be written and refuses to overwrite external
  changes or unrecognized objects at those keys. Unchanged unrelated pages are
  left untouched and cannot block a new share; `audit --live` still reports
  drift across the complete snapshot. This is
  **one-host publishing**, not a distributed multi-writer database.
- Running publish again on unchanged data uploads nothing. A partial failure
  leaves a durable release record and verified-object ledger; retry `publish`.
- No-match/loading failure hides recommendations without blocking content.

### Migration, backup, recovery

The initial import inventoried 242 page-shaped objects, explicitly classified
226 metadata-bearing pages, mapped known same-site redirects, and retained
custom apps/binary resources separately without republishing them. All original
bytes and classification decisions are retained privately in `data/`.

Before each mutating command the CLI takes a consistent SQLite backup under
`data/backups/`. The database includes full templates, article bodies, tags,
redirects, and original opaque object bytes. These are **local backups**, not an
off-host disaster-recovery service. To make another private backup:

```sh
python3 scripts/share.py backup --out /private/backup/location/share.sqlite3
```

Restore a selected backup to an alternate private path first and inspect it
with `--db <path> audit` / `build`. Do not blindly overwrite a newer database or
publish an old snapshot: live drift will need explicit reconciliation. Do not
use the Workshop legacy `publish.py` or manually upload page/index HTML; those
bypass the database. An audit failure or external drift is a blocker, not a
reason to automatically re-import/overwrite.

```sh
python3 scripts/share.py migrate --source <snapshot-dir> \
  --classification <agent-reviewed-json> --index <original-index-json>
python3 scripts/share.py audit --live
npm run check
```

`migrate` requires an empty database and a reviewed kind for every metadata page.
It never classifies by heuristic. `build --out <private-dir>` writes a full
preview snapshot (including unlisted pages), so do not host that directory as a
public shelf. Preview files use production shared assets and current live tag
indexes; newly staged related candidates are validated in the built JSON/tests,
not represented as live recommendations before publication.
