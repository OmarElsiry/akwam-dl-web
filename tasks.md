# Lazyus production checks

The public app is at [lazyus.vercel.app](https://lazyus.vercel.app/). Third-party files and speeds can change. The latest production checks are listed first.

## Akwam release checks · 23 December 2026

- [x] Play every edition of all 22 featured movies through Akwam. The 22 files marked 480p, 22 marked 720p and 17 marked 1080p all advanced after seeking to 1:25. File sizes matched between playback and downloads. Each attachment returned a valid MP4 header in the first 64 KiB and its final 8 KiB at the expected offset.
- [x] Simulate a failed quality lookup. The browser recovered the same 61 editions from the provider listings, including the matching download buttons.
- [x] Resolve older titles beyond the first results page. The Dark Knight, Fight Club and The Matrix played from live search and advanced after a seek to 1:32. Pasting the Akwam links for Joker and Severance episode 1 opened the right titles and both played past 1:52.
- [x] Check all 12 featured episode lists. The nine links exported from the first season of Severance each returned a 720p video attachment.
- [x] Confirm that a temporary failure triggers one retry of the same file at the saved position, and closing the player cancels the retry. Inception initially returned HTTP 502. Avatar at 1080p exceeded 45 seconds on two seek attempts before a successful retry took 34 seconds. A slow upstream connection can still cause buffering.

The check below opens Chromium and uses real video data. Omit both filters to test every edition of every featured film. Each output line records a result without signed media links. A failed check returns a nonzero exit code.

```sh
python -m scripts.check_akwam https://lazyus.vercel.app/ --movie 'The Batman' --quality 720p --width 390 --seek 185
```

Production file samples also passed for EgyDead, Wecima, Royal Drama and FaselHD. Some mirrors had no direct file, including The Boys S5 E8 on FaselHD. Sahid4u returned a verification page during the latest search check.

## Homepage playback · 23 December 2026

Dune Part Two's original 720p file required a 5.1 MB MP4 index before the first frame. Reading it through the app or directly from the video host took most of a minute.

- **Watch now** looks up a segmented stream for the featured movie. A unique movie title and release year must match, and the player page must confirm the title. Data Saver keeps the smaller Akwam file.
- A lookup has 7.5 seconds to finish. A failed stream or twelve seconds without playable video returns the viewer to Akwam automatically. A manual choice stays selected.
- Movie posters and **Change quality** offer **Stream on EgyDead** when available. Akwam file sizes and downloads remain accessible. Switching preserves the playback position.
- Akwam skips torrent links and uses the matching watch rendition if the file server fails. The player reads adjacent byte ranges ahead of time and preserves the order of the video data. On a slow or failed high-resolution file, **Switch to 480p** appears when a smaller file is available.

For a release check, open the homepage with a fresh browser session. Use **Watch now**, confirm the video clock and decoded frame count increase, seek several minutes forward and confirm both continue. Repeat at a phone width. Use **Change quality** to check the resume time and close the player to check that media requests stop.

## Quality and downloads · 23 December 2026

- Each card identifies its catalogue. Grouped search results show how many additional providers offer the title. The selected player can use a different source when a viewer chooses **Stream on EgyDead**.
- On an Akwam quality row, press the play icon or resolution to watch. The separate download icon saves that edition. Other players expose **Download options** and a quality selector where the server or adaptive playlist supplies multiple resolutions.
- On supported browsers the Akwam download starts with 64 KiB and continues in blocks of up to 4 MiB. Each block can retry once. A changed total size or a changed strong file identifier stops the transfer. The browser still saves a single video. Browsers without service workers and external download managers can use the ordinary file URL and byte ranges.
- **Download season** checks episodes in order with three checks in flight. Select a preferred quality or **Best available**. A missing resolution is marked in the episode row. The nearest lower quality is suggested first, then the nearest higher one. **Original** means no resolution was provided.
- Review individual selections and the range before downloading. **Copy links** and **Save TXT** include one selected file per line. **Stop queue** cancels the remaining requests. A browser can require permission to save several files.
- File availability depends on each provider. Protected streams, live playlists and separate audio tracks are excluded from direct saving. Playback and file downloads use the same quality where a specific rendition has been selected.

## Earlier playback and provider results · 20 December 2026

| Source | Live production result | Remaining limitation |
| --- | --- | --- |
| Akwam | Dune Part Two and The Batman played at 1280 × 544 and continued after seeking. Dune resumed from 5:29 after switching to 480p. Breaking Bad returned five seasons, seven thumbnails for season one and two quality options for the first episode. | A large video can take over a minute to start and can rebuffer. The first 2 MiB took about 26 seconds through both the local and deployed players in one check. |
| FaselHD | The Boys S5 E8 played in the visible embedded player at 1728 × 720. After a seek to 5:26, playback advanced past 5:41. | Individual hosts may expire. |
| Royal Drama | Paper Tiger played on Uqload. After seeking to 1:20, playback advanced past 1:23 at 1280 × 532. Search and season navigation returned all 30 episodes of الطبعة. | The Uqload files for الطبعة episode 4 and سندس في عالم قندس had expired. The latter played locally on Voe at 1334 × 720, but Voe refused the production request. |
| Sahid4u | Onslaught and Sunshine Girls S1 E1 played and continued after seeking. Next opened episode 2 and Back returned to ten episodes. Onslaught offered 57 download links grouped by quality. | Live search uses shfu.cam. Host availability and playback resolution vary. |
| Wecima | Batman Knightfall Part 2 and Batman Caped Crusader S2 E1 played and continued after seeking. The season appeared once with ten episodes. | Live search uses myweecima.boats and wemycimaa.lifestyle. The TV Shows category was empty at the source. |
| EgyDead | Live search found players for 13 test titles, including five missing from the saved index. Fight Club, Prison Break S1 E1 and E22, The Walking Dead S1 E1, La Casa de Papel S1 E13 and هذا البحر سوف يفيض S1 E31 played past 1:22 after seeking to 1:20. Next and Back worked. | Availability depends on the public catalogue and the video host. Dated results indicate a catalogue outage. |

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

## Additional production checks

- [x] Play a movie and an episode through each of Wecima, Sahid4u and EgyDead. Confirm the player decodes more frames after seeking.
- [x] Check Wecima landscape thumbnails and the mobile season list. Check Sahid4u quality labels and server options.
- [x] Verify EgyDead search during a catalogue outage, episode navigation and the start of a video download.

These three integrations use alternate public catalogues. Their domains appear in the app. The original addresses still returned verification pages or access errors during testing. The alternate sites may have different owners and selections.

### Live EgyDead catalogue

- [x] With no saved catalogue installed, check live search and matching players for Fight Club, Prison Break, La Casa de Papel, هذا البحر سوف يفيض and حلم أشرف on a Vercel preview.
- [x] Check all 11 seasons of The Walking Dead and episodes beyond the first 30 for two longer seasons. Include only verified extra pages and let the viewer retry incomplete lookups.
- [x] Accept direct egydead.ca title, season and episode links in the search field. Preserve merged results when navigating back from a player.
- [x] Resolve numbered seasons and episodes in Arabic and English. Check that Next can cross a page boundary and Back restores the full list.
- [x] Play Prison Break S1 E2 and حلم أشرف S2 E35 directly from search. On narrow screens, show the episode number separately from the title and preserve its full accessible name.

Search by title in English or Arabic. You can include a season and episode, as in `Prison Break S01E02` or `حلم أشرف الموسم الثاني الحلقة ٣٥`. For a title outside the first page of matches, paste its public EgyDead link. The app strips query strings and fragments and selects EgyDead automatically. Lists with more entries offer a button to continue.

Production reads live public metadata through the private Cloudflare Worker in `workers/egydead.mjs`. The Worker accepts only catalogue paths. It filters the returned data, checks title and episode IDs and caches successful results for two minutes. It never sends the app token to the provider. Keep the Worker secret `CATALOGUE_TOKEN` and the server-only Vercel variable `EGYDEAD_CATALOGUE_TOKEN` in sync. Set `EGYDEAD_CATALOGUE_URL` to the deployed Worker origin. Without these settings the app reads the public pages directly.

### Updating the outage fallback

The 20 December 2026 release includes 169 movies and 43 series with 84 seasons and 753 episodes. Live search takes precedence. The saved index covers selected titles and stores public metadata and player identifiers. Playback still needs a working host. Other titles may be absent during an outage.

New titles appear through live search without a release. To refresh the optional outage fallback, run `python -m scripts.refresh_egydead` from the repository root. It uses ordinary public pages, spaces requests a second apart and resumes from its partial file after an interruption. If verification is required, keep the last complete index. Review the generated changes and run the checks below before deploying.

## Repeatable checks

With the Python environment active, Chromium installed for Playwright and FFmpeg on the path, run the following from the repository root.

```sh
python -m pytest -q *_api_regression_check.py
node --test workers/egydead.test.mjs
for check in wecima_api faselhd_api egydead_api sahid4u_api provider playback search_ui downloads_ui media_flow
do
    python "${check}_regression_check.py" || exit 1
done
for file in app.js downloads.js catalog.js *-worker.js
do
    node --check "$file" || exit 1
done
git diff --check
```

The repeatable media checks use controlled files. For a live check, select a real title, confirm the visible video advances, seek, and confirm it continues playing. Do not count a successful HTTP response, a listing or a loaded frame as playback.
