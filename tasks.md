# Lazyus production checks

## Episode player tasks · 30 December 2026

The report came from the [Series page](https://lazyus.pages.dev/?view=series) with *Dexter: Resurrection*, season 1, episode 1. The checks below cover the local Pages build. Publishing is separate.

- [x] Trace why only FaselHD appears. Compare the season picker, the episode lists and the matching title from each catalogue.
- [x] Test every player found for this episode. Record confirmed playback separately from a loaded page, an error and an inconclusive result.
- [x] Keep matching sources together when the first catalogue responds early, including a first season identified by its URL. Keep other seasons, remakes and language editions distinct.
- [x] Show matching players together and let the viewer choose one directly. Offer an automatic choice that prioritizes direct video and recovers from failure.
- [x] Show the provider, host or file type, quality and published file size at selection time. Leave unavailable information unclaimed.
- [x] Make failures recoverable in place. Keep navigation, sharing, saving, downloads and Back attached to the right episode.
- [x] Check narrow phones, desktop, Arabic, English and keyboard navigation. Test delayed responses, broken players, changes of episode and cancellation.

Opening the original player stopped unfinished provider searches. Akwam's first-season name omitted the season number, and a colon hid matching results on two other catalogues. The original FaselHD chooser also stopped after three players.

### Live sample for season 1, episode 1

| Source | Player or quality | Browser observation |
| --- | --- | --- |
| Shahid4u | 720p, size unpublished | Played and continued after seeking to 1:32. The automatic choice selected this stream. |
| Akwam | 720p · 420.3 MB | Played. Switching from Shahid4u while paused at 1:34 preserved the position and pause state. Playback continued on resume. |
| Akwam | 1080p · 793.1 MB | Decoded video and started playing, with substantial buffering. |
| Shahid4u | Embedded player | Redirected to the host's home page. The picker uses the direct stream when both are listed. |
| FaselHD | vidara.to | Returned 404. The new picker omitted this link after checking the page. |
| FaselHD | uqload.is | Stayed on the Play prompt. Playback unconfirmed. |
| FaselHD | lulustream.com | Blank frame. Playback unconfirmed. |
| FaselHD | mxdrop.sx | An overlay obscured the player. Playback unconfirmed. |
| FaselHD | dood.yt | Blank frame. Playback unconfirmed. |

Royal Drama returned no usable player. Wecima returned a different season and EgyDead search was unavailable during this check. These are short playback and seek checks of one episode. Availability can change by host, browser and location.

The [offline tests](workers/lazyus/test/episodes.py) use generated media and delayed catalogue responses. They cover 320, 375, 540, 768 and 1440 px widths in Chromium and Firefox. The 540 px case uses the reported 781 px height.

## Sharing and release

Share the [Cloudflare Pages site](https://lazyus.pages.dev/) directly. The [Vercel homepage](https://lazyus.vercel.app/) redirects through the previous Worker. Use [Move library](https://lazyus.vercel.app/?transfer=1) in the browser where titles were saved to import them into Pages. See [Cloudflare checks and deployment](workers/lazyus/README.md) for the release process.

## Vercel redirect and usage checks

Run `python -m scripts.check_vercel_redirect` in the repository to check the upload list and configuration. Add `--live` to test the redirects, blocked paths and Cloudflare homepage without streaming media. A successful check covers search, shared titles and library links. Old API and download URLs are retired. Reload older tabs and open downloads from the current site.

- The `akwam-dl-web` project firewall rule **Lazyus redirect only** denies every path except `/` and `/index.html` and every method except GET and HEAD. A denied request returns 403 before a function can run.
- The project CDN rules **Lazyus redirect to Cloudflare** and **Retire legacy Lazyus API** apply across deployments. The first redirects the two entry paths with HTTP 307 and preserves queries. The second returns 410 for the old API if the firewall is disabled. Neither rule expires with a temporary usage increase.
- The Vercel package contains only `vercel.json` and `vercel-static/index.html`. Automatic Git deployment is disabled in the configuration. The project's Ignored Build Step also runs `exit 0` so a push from an older branch cannot republish Python automatically. Cloudflare releases are independent.

If the destination changes, update the project CDN rule, `vercel.json`, the fallback link and the check together. If the redirect fails, share the direct Cloudflare URL while restoring the last working redirect and static deployment. Keep the firewall in place. Old Python deployments can consume the whole team's function and origin allowances.

The checks below describe the original Python application. Run them locally. Third-party files and speeds can change.

## Direct playback on all six providers · 27 December 2026

The player opens a published HTTPS file or playlist on the viewer’s device. Some players still require the app to look up a temporary URL. During automatic startup the player can try another published file of the same quality. A manual selection stays on that server. A failed connection or nine seconds without playback progress can trigger recovery.

| Player status | What passes through the app |
| --- | --- |
| Direct stream | Page and player metadata. The browser fetches the video from its source. |
| Direct video · Server playlist | HLS playlists and any required supporting requests. The browser fetches video fragments from the CDN. |
| Server fallback | Video requests that the source cannot serve directly to this browser. |

Downloads and explicit file checks still use the app. Opening **Quality & download options** on Shahid4u checks the other editions on demand.

Run `python direct_playback_regression_check.py` with FFmpeg and Playwright Chromium installed. Pass `firefox` or `webkit` for the other browser engines. The check uses generated files, verifies which requests reach the app, and exercises playback, seeks, disconnections, quality selection and cancellation without streaming from a live deployment.

## Live homepage and browse pages · 30 December 2026

Home, Movies, Series, Arabic cinema and Today's picks use the public listings of Akwam, EgyDead, Sahid4u, Wecima, FaselHD and Royal Drama. The homepage alternates providers and takes up to three movies and three shows from each for the recommendation rows. The featured films and [Today's picks](https://lazyus.pages.dev/?view=today) rotate at midnight in Cairo. An open dialog or a focused title keeps its place until the visitor moves on. The Arabic cinema section uses the Arabic film lists from Akwam, Sahid4u and Wecima. Its existing `?view=egypt` bookmark still works.

The app checks each feed every 15 minutes while browsing and checks for expired feeds on return. It retries unavailable listings after two minutes. Successful sections can remain visible for up to 24 hours during an outage. The original titles and artwork in `catalog.js` provide a fallback when a section has no usable data. Search and shared titles can open without fetching the homepage.

Run the offline checks and the optional live browser check from the project root with Chromium installed.

```sh
python -m pytest -q discovery_api_regression_check.py
node --test workers/egydead.test.mjs
python discovery_ui_regression_check.py
python -m scripts.check_discovery http://127.0.0.1:8000/
```

## Playback checks and Vercel usage

Use `python media_flow_regression_check.py` for routine playback, seeking and download tests. It runs all six providers with generated files on a local server. It requires FFmpeg, ffprobe and Playwright Chromium.

For live provider checks, start `python -m uvicorn api.index:app --host 127.0.0.1 --port 8000` and run the playback examples below in a second terminal. The local app still contacts the providers. Keep bulk checks local. The scripts' `--allow-vercel` option cannot enable the retired API.

## FaselHD movie sources · 26 December 2026

- [x] On production, play 71 distinct films, count displayed frames after seeking to 1:32 and again 44 seconds before the end, and start each player download. All 71 passed. The sample covers 39 movies on the first two foreign-movie pages, 28 additional releases from search and trending, two Asian movies and two anime films.
- [x] For each movie, open a download option tied to its FaselHD page and decode a video frame from the attachment with FFmpeg. All 71 samples passed, including the ten films whose original players failed the initial checks. These were short samples of one available quality per title.
- [x] Recheck the 11 previously affected episodes of *The Boys* after the movie changes. All 11 played, resumed after both seeks, started a 720p download and provided a decodable sample with audio. None of the 82 sessions requested EgyDead or the former backup route.

Movie playback and downloads stay on players listed by FaselHD. The app matches subtitled releases by title and year and checks movie IDs separately from series IDs. A verified alternate title on the movie's own page can identify an anime film. If the original listing is locked, it stays locked. A separate public FaselHD archive listing can open under its own address when the title, release year and edition match.

To check a movie through the local app, install Chromium with `python -m playwright install chromium` and run the following command. The check searches for each title, requires a single matching release, counts displayed frames after two seeks and cancels the attachment once it starts. Any request to EgyDead or the old backup route fails the check.

```sh
python -m scripts.check_faselhd_movies http://127.0.0.1:8000/ \
  --movie "My Christmas Cowboy" 2026 --movie "The Unthinkable Daughter" 2026 \
  --movie "Whiplash" 2014 --movie "Forgotten Holiday" 2026
```

Refresh individual public listings with `python -m scripts.refresh_faselhd_movies --movie "Whiplash" 2014` or `python -m scripts.refresh_faselhd_archive --movie "Forgotten Holiday" 2026`. Omit the movie arguments to recheck an entire index. The indexes store catalogue and player references. The app opens fresh media sessions when needed.

## FaselHD episode sources · 26 December 2026

- [x] Play and seek all 40 episodes of *The Boys* on production with no requests to the EgyDead backup. Open all five season exports and check that each of the 40 links returns at least 64 KiB of video with an attachment filename.
- [x] Seek to 1:32, play past 2:02 and seek again near the end of S1E8, S2E6, S3E2, S3E7, S3E8, S4E4, S5E1, S5E2, S5E4, S5E5 and S5E6. Verify the first 2 MiB of each 720p attachment contains H.264 video and AAC audio and that FFmpeg decodes a frame.
- [x] Check VidCore's 720p option and the player download on S3E2, S3E7, S4E7, S5E4 and S5E5. StreamWish needed repeated segment requests on S3E2 and S3E7. The player now tries VidCore before StreamWish and Vidara when FaselHD lists a matching episode.

Episodes use players listed by FaselHD. When the original players expire, the app checks the matching subtitled series on FaselHD by title and year, then verifies the series ID, season and episode before opening VidCore. StreamWish playback uses the listed file's own watch page.

For local development use `python -m playwright install chromium` after installing the Python dependencies. The episode check fails if FaselHD requests the backup. Add `--play-for 30` to verify playback across multiple fragments after seeking.

Refresh the public player index with `python -m scripts.refresh_faselhd 'The Boys' 2019 --count 40`. It reads the series and season pages and checks each episode before writing the file. Only stable catalogue and player references are saved. The player supplies a fresh media playlist at playback time.

## Shahid4u and FaselHD · 23 December 2026

- [x] Play all 40 episodes of *The Boys* from each catalogue in Chromium. For each of the 80 plays, seek to 1:32 and confirm the video keeps presenting frames past 1:33.
- [x] Check the first 64 KiB of each of the 80 episode attachments. Shahid4u supplied 40 MP4s labeled 720p. The FaselHD selection yielded 40 MPEG transport streams. FaselHD hosts served 29 and the labeled EgyDead backup served 11.
- [x] Export season five using **Save TXT** on both providers. Open all 16 links and check for video attachments. Select 360p for FaselHD episode eight before export and check that the saved link keeps that choice.
- [x] Confirm native playback and seeking on *Desire* and *Mutiny* through FaselHD, *Onslaught* and *Fire Investigator* episodes 11, 13 and 15 through Shahid4u, *Paper Tiger* through Royal Drama, *Batman: Knightfall – Part 1* through Wecima and *Dune: Part Two* through EgyDead.

When the main Shahid4u site is unavailable, search can use the public shahid4u.fans catalogue. Its selection differs. The *Fire Investigator* page listed episodes 11–15. Some listings advertise editions whose hosts now return an error page. The player checks extra file choices before offering them.

To rerun a season check, use the exact series name in search results. Repeat `--season` to test several seasons. Omit `--count` when the season length is unknown. The check opens a real player, uses **Next**, counts presented frames after each seek and returns to the episode list. It exits with a failure if an episode does not play. This uses live video data.

```sh
python -m scripts.check_season http://127.0.0.1:8000 sahid4u 'The Boys' --season 5 --count 8
python -m scripts.check_season http://127.0.0.1:8000 faselhd 'The Boys' --season 5 --count 8
```

## Akwam release checks · 23 December 2026

- [x] Play every edition of all 22 featured movies through Akwam. The 22 files marked 480p, 22 marked 720p and 17 marked 1080p all advanced after seeking to 1:25. File sizes matched between playback and downloads. Each attachment returned a valid MP4 header in the first 64 KiB and its final 8 KiB at the expected offset.
- [x] Simulate a failed quality lookup. The browser recovered the same 61 editions from the provider listings, including the matching download buttons.
- [x] Resolve older titles beyond the first results page. The Dark Knight, Fight Club and The Matrix played from live search and advanced after a seek to 1:32. Pasting the Akwam links for Joker and Severance episode 1 opened the right titles and both played past 1:52.
- [x] Check all 12 featured episode lists. The nine links exported from the first season of Severance each returned a 720p video attachment.
- [x] Confirm that a temporary failure triggers one retry of the same file at the saved position, and closing the player cancels the retry. Inception initially returned HTTP 502. Avatar at 1080p exceeded 45 seconds on two seek attempts before a successful retry took 34 seconds. A slow upstream connection can still cause buffering.

The check below opens Chromium and uses real video data. Omit both filters to test every edition of every featured film. Each output line records a result without signed media links. A failed check returns a nonzero exit code.

```sh
python -m scripts.check_akwam http://127.0.0.1:8000/ --movie 'The Batman' --quality 720p --width 390 --seek 185
```

Production file samples also passed for EgyDead, Wecima, Royal Drama and FaselHD. The later provider checks above cover the restored Shahid4u search and the three available editions of *The Boys* S5 E8 on FaselHD.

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
