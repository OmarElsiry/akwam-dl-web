# Lazyus production checks

The public app is at [lazyus.vercel.app](https://lazyus.vercel.app/). Checks below reflect the test titles on 20 December 2026. An available catalogue does not guarantee that a third-party player has kept a particular file.

## Playback and provider results

| Source | Live production result | Remaining limitation |
| --- | --- | --- |
| Akwam | Dune Part Two and The Batman played at 1280 × 544 and continued after seeking. Dune resumed from 5:29 after switching to 480p. Breaking Bad returned five seasons, seven thumbnails for season one and two quality options for the first episode. | A large video can take over a minute to start and can rebuffer. The first 2 MiB took about 26 seconds through both the local and deployed players in one check. |
| FaselHD | The Boys S5 E8 played in the visible embedded player at 1728 × 720. After a seek to 5:26, playback advanced past 5:41. | Individual hosts may expire. |
| Royal Drama | Paper Tiger played on Uqload. After seeking to 1:20, playback advanced past 1:23 at 1280 × 532. Search and season navigation returned all 30 episodes of الطبعة. | The Uqload files for الطبعة episode 4 and سندس في عالم قندس had expired. The latter played locally on Voe at 1334 × 720, but Voe refused the production request. |
| Sahid4u | The production server received HTTP 403. | Batman Knightfall Part 2 played and sought locally at 1280 × 720 before the provider started refusing requests. |
| Wecima | First-party search requires browser verification. Ten manually checked publisher listings are linked from the curated catalogue. | In-app playback from this source remains unverified. |
| EgyDead | Public announcements and verified publisher links are available. A regular browser opened the provider’s search results. | Automated requests for title pages require verification. In-app playback from this source remains unverified. |

## Completed work

- [x] Reproduce missing artwork and playback failures on the old deployment.
- [x] Replace glow effects and decorative panels with film artwork, compact navigation and a responsive library.
- [x] Verify all 34 local posters, four backdrops and four title logos in a production browser.
- [x] Check mobile and desktop screenshots, search, sorting, filters, bookmarks and keyboard navigation.
- [x] Group equivalent editions and numbered episodes. Recover complete Royal Drama episode lists and verify previous, next and back.
- [x] Verify Akwam qualities for 22 curated movies and episode lists for 12 series in local live checks.
- [x] Use a controlled media fixture to test all six adapters from search through decoded video, seeking and complete downloads.
- [x] Check that an embedded player is clickable before its page finishes loading and that changing video quality retains the position.
- [x] Test switching servers, opening a provider page after an error, sharing a listing, choosing 480p on a slow connection, and navigating episodes with the keyboard.
- [x] Release to the production branch, verify the Vercel alias and inspect live browser playback.

## Outstanding live checks

- [ ] Verify Sahid4u playback in production when its server accepts requests.
- [ ] Verify live Wecima and EgyDead search, episode selection and playback when the providers allow the server to access them.

## Repeatable checks

With the Python environment active, Chromium installed for Playwright and FFmpeg on the path, run the following from the repository root.

```sh
python -m pytest -q *_api_regression_check.py
for check in wecima_api faselhd_api egydead_api sahid4u_api provider playback search_ui media_flow
do
    python "${check}_regression_check.py" || exit 1
done
for file in app.js catalog.js *-worker.js
do
    node --check "$file" || exit 1
done
git diff --check
```

The repeatable media checks use controlled files. For a live check, select a real title, confirm the visible video advances, seek, and confirm it continues playing. Do not count a successful HTTP response, a listing or a loaded frame as playback.
