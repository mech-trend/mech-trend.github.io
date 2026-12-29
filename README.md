# Mech Trends

A clean, static daily board of real mechanical-engineering, aerospace and
deep-tech headlines and arXiv papers — built for a mechanical & aerospace
engineering student who wants to absorb real engineering English every day.

- **Live data only**: every card comes straight from a public RSS / Atom feed or
  the official arXiv API, fetched by `scripts/update_trends.py`. Nothing is
  written or invented by hand.
- **Six tracks + All**: `Aerospace`, `Semiconductors`, `Robotics`,
  `Thermal & Energy`, `Materials & Mfg`, `Simulation & CAD`.
- **Source type toggle**: `All` / `News` / `Papers` (arXiv preprints).
- **Search** across titles, summaries, sources and tracks.
- **Saved**: bookmark any story; bookmarks stay in your browser (`localStorage`)
  and appear under the `Saved` chip.
- **Auto-refresh**: GitHub Actions rebuilds `data.js` every day at 08:00 KST
  (`0 23 * * *` UTC) and whenever you trigger it manually.

## Files

| File | Purpose |
| --- | --- |
| `index.html` | Page shell, header, toolbar, chips, feed, footer |
| `styles.css` | Crisp light theme: cool grays + one steel-blue accent (`#2F5597`), 0 `!important` |
| `app.js` | Rendering, track/type/search filters, localStorage bookmarks |
| `data.js` | **Generated** daily by `scripts/update_trends.py` (`window.ME_TRENDS_DATA`) |
| `scripts/update_trends.py` | Stdlib-only updater (no pip packages): fetch → clean → classify → dedupe → write `data.js` |
| `.github/workflows/update-trends.yml` | Daily cron (`0 23 * * *`) + `workflow_dispatch`; commits `data.js` when it changes |
| `.nojekyll` | Tells GitHub Pages to serve the files as-is |

## Verified live sources

All feeds below returned HTTP 200 with valid, fresh XML during the 2026-12-29
build. arXiv's daily RSS lists are empty during arXiv's annual holiday pause, so
the updater falls back automatically to the official arXiv API
(`export.arxiv.org/api/query`) whenever an arXiv RSS list has 0 entries — and
returns to the lightweight RSS path on normal days.

| Track | Sources |
| --- | --- |
| Aerospace | NASA News, NASA Technology, SpaceNews, IEEE Spectrum (Aerospace), arXiv `physics.flu-dyn` |
| Semiconductors | Semiconductor Engineering, IEEE Spectrum (Semiconductors), EE Times, Semiconductor Digest, arXiv semiconductor query |
| Robotics | IEEE Spectrum (Robotics), The Robot Report, arXiv `cs.RO` |
| Thermal & Energy | IEEE Spectrum (Energy), MIT News (Energy), Utility Dive |
| Materials & Mfg | MIT News (Manufacturing), 3D Printing Industry, arXiv `cond-mat.mtrl-sci` |
| Simulation & CAD | SimScale Blog, COMSOL Blog, arXiv `physics.comp-ph` |

Track caps keep the board balanced and under ~80 fresh items: Aerospace 15,
Semiconductors 15, Robotics 12, Thermal & Energy 12, Materials & Mfg 12,
Simulation & CAD 12.

## How classification works

- Topic-dedicated feeds use their natural track (`mode="fixed"`).
- Broad feeds (MIT News, EE Times, arXiv `cond-mat.mtrl-sci`, COMSOL, SimScale)
  use weighted keyword rules: a title keyword scores 3, a summary keyword 1,
  threshold 3. `Semiconductors` is evaluated before `Materials & Mfg`, so chip,
  wafer, lithography, HBM, packaging and foundry papers land in Semiconductors
  instead of being swallowed by Materials.
- Items older than 45 days are dropped; duplicates are removed by canonical URL
  and normalised title.

## Local preview

```bash
cd me-trends-site
python3 -m http.server 8000
# open http://localhost:8000
```

## Refresh the data by hand

```bash
python3 scripts/update_trends.py            # fetch live feeds and rewrite data.js
python3 scripts/update_trends.py --dry-run  # fetch and print stats without writing
```

The script uses only the Python standard library (`urllib`, `xml.etree`,
`json`, `re`, `html`, `email.utils`, `datetime`).

## Deploying to GitHub Pages

1. Create a public repository (for example under a `me-trends` organisation) and
   push the contents of this folder to `main`.
2. In **Settings → Pages**, choose **Deploy from a branch → `main` / `/ (root)`**.
3. In **Settings → Actions → General → Workflow permissions**, select
   **Read and write permissions** so the daily job can push `data.js`.
4. Run **Actions → Update Mech Trends → Run workflow** once to confirm the
   pipeline works, then the daily 08:00 KST schedule takes over.

## Notes

- No runtime CORS calls: the page loads `data.js` as a plain script, so it works
  offline from `file://` as well as on GitHub Pages.
- The design is original: 680px white editorial column on a cool `#F5F7FA` canvas,
  one steel-blue accent, 11 / 12 / 13 / 15 / 18 / 22px type scale, zero yellow.
