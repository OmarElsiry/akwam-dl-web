# Lazyus on Cloudflare

Share [lazyus.pages.dev](https://lazyus.pages.dev/). Cloudflare Pages runs the site independently of the Python deployment and Vercel.

## Browsing and saved titles

- Home, Movies, Series, Arabic cinema, [Today's picks](https://lazyus.pages.dev/?view=today) and [My library](https://lazyus.pages.dev/?view=library) can each be bookmarked. The language button remembers Arabic or English on this device.
- The feature lineup rotates at midnight in Cairo. Each provider contributes a different film when possible. Publisher listings refresh independently every 15 minutes, so new listings can also change the selection during the day. The site waits to replace a focused card or an open dialog.
- Search, collections, the full library and the saved titles drawer filter and sort the complete set before showing a page of 24 titles. Data Saver, up to two reported logical processors or up to 2 GiB of reported device memory select a lighter layout with 12 titles, smaller artwork and two concurrent listing requests. A late search response keeps the focused title on screen.
- The browser keeps saved titles on each origin. To bring over an existing library, use the same browser and profile that saved it. Open [Move library](https://lazyus.vercel.app/?transfer=1), choose **Move library**, then **Import & merge**. Duplicate URLs are skipped and the old list remains intact. The transfer uses a URL fragment to keep the list out of HTTP requests. Treat shared library links as private.
- Saved Wecima links keep their video ID on the current catalogue. The library combines duplicate bookmarks for the same video. Each row of `api/wecima_hosts.json` starts with the verified active host followed by older names. Move a new verified host to the front when a publisher changes address. The Worker only contacts the first host in each row, without following arbitrary redirects.

The build reuses the main site's layout, navigation, search filters and library. It packages a list of public assets from the repository root. The build never pulls an environment file, a server session or a third-party credential. The two public support images in the existing donation dialog are included.

### Search and series

Search groups matching titles across catalogues before filtering and pagination. A movie and a series remain separate. Conflicting release years keep remakes separate. Dubbed and subtitled options are labeled in the movie's source list. Automatic movie fallback still requires the same year and edition.

For a series, pick a season and expand an episode to choose its source. A single-source episode opens directly. **Servers & quality** shows the chosen source's versions. Series source pages are below the episode list. The guide combines live episode lists, individual search hits and saved catalogues. Pending searches continue when an episode opens, and newly discovered sources appear in the guide when you return. Previous and next follow available episode numbers in the current season, including gaps. If the selected source or edition lacks that episode, the guide opens on the target episode. Back restores the season, filter and focused episode.

- **Play automatically** starts the suggested direct video and tries another direct version from the same source after a failure or stall.
- Choose any quality or host to select it manually. A failed manual choice stays selected for a retry. **Try another** favors a working direct video when one has already played. Each source has a bookmark in the episode guide. Sharing and downloads follow the selected provider.
- Quality and size come from the matching publisher entry. An unknown size stays blank. **Played** means the browser displayed video with an advancing clock. An external frame can show a private error or verification page, so its load event never counts as playback.

Use `S02E03` or `الموسم الثاني الحلقة ٣` after a series title to open the guide on a specific episode. A direct title link or saved bookmark keeps its original destination.

## Numeric ratings

Movie and series cards show a star and a score out of ten at the top of the poster. The badge has no link or separate tab stop. The same score appears in the details and source picker. Only an unambiguous match on title, type and release year gets a score. A separate edition keeps its own playback URL and display name. Scores are dated snapshots and can differ from today's rating.

With `httpx` installed, run `python scripts/refresh_ratings.py` at the repository root to refresh [Wikidata review scores](https://www.wikidata.org/wiki/Property:P444) attributed to IMDb. Run `python scripts/refresh_ratings.py --cinemeta` to supplement them with the explicit `imdbRating` field from [Cinemeta](https://github.com/Stremio/stremio-addon-sdk/blob/master/docs/advanced.md) for popular and featured titles. The date records the statement date or the day we retrieved the supplemental score. Review `ratings.json` before rebuilding. The build bundles scores for known titles and serves the wider index as one optional static file. Browsing sends no search terms to either metadata service.

## What runs where

- Pages serves the static assets, including the local poster collection, feature backgrounds and fonts. Only `/catalogue/*` invokes the bundled Worker. The Worker reads public catalogue pages for six providers. A fixed set of HTTPS hosts and paths is accepted. Browser cookies, authorization and range requests are never forwarded.
- The browser reads the listings in inert templates. Saved listings and curated titles fill missing sections. The local release index adds search results when a catalogue is temporarily unavailable. Neither file requires Vercel at runtime.
- Discovery checks poster badges, release names and title paths before filling each row. CAM, CAMRip, HDCAM, HDTS and HDTC editions stay out of featured titles, recommendations and browse grids. A different edition can still appear. Direct search, shared links and saved titles remain available.
- Exact movie searches can use recently browsed catalogues and bundled picks immediately, then add live results as they arrive. The source chooser also has access to matching releases that share one card on the home page.
- When refreshing `snapshot.json`, keep the provider's quality label in `quality` even if the title omits it. Include enough eligible cards for 12 per section. The snapshot includes announcements and camera copies. Discovery excludes explicit future release years and tops up short Akwam sections with curated titles. Older device snapshots lack badge data, so discovery uses `vortexDiscovery.v2`.
- The browser opens published media files directly or uses a sandboxed player. The Worker reads bounded public HTML, including Akwam edition pages, the declared EgyBestVid playlist address and Wecima and Royal Drama download lists. It never transfers movie files, playlists or segments. The Cloudflare player has no Vercel fallback.
- Akwam qualities, published video sources and supported Shahid4u file links play in the native video element. Native HLS is preferred. Browsers with MediaSource can load the bundled hls.js on demand. Switching quality keeps the current position and playback speed.
- For films with a known year, **Other sources & quality** checks the other catalogues for the same title, year and dubbing. It opens automatically for an unavailable source, an embedded player or a final playback failure. Select a published quality or player to switch sources. Back returns to the original title. Leaving Lazyus requires an explicit click. Closing the dialog cancels the previous attempt.
- Grouped movie results show labelled Akwam and Shahid4u editions as they arrive. Switching between direct sources carries the playback position only when their durations match within two seconds. For live and saved EgyDead movies and episodes, the browser checks up to 16 KiB of the playlist before offering HLS. The episode picker displays resolutions declared in the master playlist. An inaccessible playlist leaves a link to the source page. No video segments or third-party frames are loaded to populate the chooser.
- The Worker checks up to six supported embeds from Wecima title and watch pages and resolves up to six published options from an unlocked FaselHD player. It checks only a fixed set of HTTPS embed hosts and paths, with a 64 KiB HTML limit. It skips confirmed 404, 410 and explicit missing-file pages. A timeout, challenge or redirect leaves the result unverified.
- After a detectable playback error, the player tries another server for the same listing. Hosts that require a separate tab appear under **Open in a new tab**. Cross-origin frames can show an error after loading without reporting it to Lazyus. Use **Next server** or the episode player's **Try another** for those cases. **Open player** opens the current player separately.
- No payment method, storage subscription, scheduled job, logging service or paid add-on is required. [Free Workers limits](https://developers.cloudflare.com/workers/platform/limits/) apply to dynamic traffic. [Requests for static assets](https://developers.cloudflare.com/workers/platform/pricing/) are free. Keep video delivery off the Worker in accordance with [Cloudflare's video policy](https://developers.cloudflare.com/fundamentals/reference/policies-compliances/delivering-videos-with-cloudflare/).

## Watching a video

Direct MP4 and supported HLS videos use the same controls in the dialog and in fullscreen. The controls hide after three seconds of playback. Move the pointer, tap the picture or pause to show them again. A publisher's embedded player has its own controls.

Playback starts at 480p when a matching file or HLS.js level is available. Native HLS and embedded players can choose their own starting resolution. Choosing a specific edition overrides this preference. After about five seconds of waiting for a video to start, the player offers another available edition. Press Up from Play to reach it with a remote and Down to return. If an MP4 file stores its index at the end, the browser may need an extra request to begin playback. The player allows 30 seconds without progress for the initial MP4 metadata and 15 seconds for subsequent buffering.

| Action | Controls |
| --- | --- |
| Pause or continue | Center button, Space or K |
| Move 10 seconds | Curved arrows, double tap the left or right side, J / L or left / right arrow while focused on Play |
| Move 30 seconds | −30 s / +30 s for videos at least 30 seconds long, or Shift with left / right arrow |
| Jump to a specific position | Drag the timeline to preview a time, then release |
| Change playback speed | Select a rate from 0.5× to 2× next to the clock |
| Change quality, captions or framing | Open settings. The available choices depend on the source and browser. Fill crops the edges. |
| Mute or enter fullscreen | M or F. Picture in picture appears on supported browsers. |

Reopening a direct video on the same page resumes where you left off. Use **Start over** to return to the beginning. Positions are kept in memory for up to 30 titles with at least 15 seconds watched and remaining. Reloading the page clears them. No playback URLs or positions are uploaded.

## Saving files

- Open **Download** to choose a quality. **Open & save** opens a file on the original host when that host requires browser-native saving. Use the browser's download or save-video action. Some publishers offer only their own player or a separate download page. A server may restrict its links by location, expiry, cookies or cross-origin permissions.
- For supported files, the tab streams verified video containers to the download manager through a one-use browser service worker scoped to `/save/`. Keep the tab open. The page sends a stream over a local message port. The site receives no file URL or video data. Devices without transferable streams use up to 32 MiB in memory for small files, or temporary private disk storage. The fallback needs enough disk space for the staged file and the saved copy.
- Supported HLS downloads use completed, unencrypted VOD playlists with a single muxed stream. Transport-stream segments save as TS and supported fragmented MP4 as MP4. Live streams, protected playlists, separate audio, byte ranges and discontinuities require the original player. The app never transcodes on Cloudflare.
- **Download season** checks individual episodes on demand for Akwam, EgyDead and Shahid4u. Select the episodes and quality, then save, copy links or export a text file. Links are issued by the provider and may expire. Refresh the title to request new ones. The browser may ask permission for multiple downloads.

## Testing

From the repository root, use a Python environment with Playwright Chromium and FFmpeg on PATH. Use a current Node.js release supported by the package.

```sh
source .venv/bin/activate
cd workers/lazyus
npm ci
npm test
```

The tests use a local Worker runtime, synthetic publisher responses and generated video. They block requests to Vercel and check quality badges, offline suggestions, manual search, direct playback, seeking, provider outages and all six fallback destinations on desktop and mobile. The media tests compare downloaded MP4 and TS bytes with the generated video, exercise the local service worker and disk fallback, and verify season selection. Set `LARGE_MEDIA=1` to also check a 33 MiB transfer.

The episode tests cover delayed providers, source selection in the guide, missing embeds, quality and size pairing, automatic recovery, manual selection, cancellation and language editions. With Playwright Firefox installed, run `python test/episodes.py firefox` and `python test/media.py firefox` after the build. Set `LAZYUS_SCREENSHOTS` to a local directory to capture the episode guide and player at five viewport widths.

To check the deployed UI using generated media and simulated publisher responses, run `python test/media.py chromium https://lazyus.pages.dev`. Run `LAZYUS_TEST_SITE=https://lazyus.pages.dev python test/browse.py` for the mobile and desktop navigation, language, import and multi-tab tests. The browser fetches static files from the public site. Check real catalogue availability separately.

## Releasing

Run `npm run build` to prepare the static assets and Worker. The script checks the original site's integration points before building. If a UI function changes, update the adapter and rerun the tests. Keep the season delivery hooks in the root `downloads.js` and both hls.js files in `vendor/` with this build.

The build uses `cf build` for the catalogue module. The Pages release directory is `dist/`. Run `npm run deploy -- --dry-run` to package it without contacting the deployment API. For Direct Upload with `pages.py`, install Python `httpx`, set `CLOUDFLARE_ACCOUNT_ID` and supply `CLOUDFLARE_API_TOKEN` with Pages edit permission through your environment. Keep credentials outside the checkout.

Use `npm run deploy -- --branch review` for a preview. After verification, run `npm run deploy` to publish the main branch to the existing `lazyus` Pages project. These commands leave the old Worker, the private catalogue Worker and the account subdomain unchanged.

The original `lazyus` Worker has a separate entry point in `src/legacy.mjs`. Its second module, `index.mjs`, is the catalogue bundle from `dist/_worker.js` for previous tabs. It redirects GET and HEAD requests on `/` and `/index.html` to Pages with their queries intact. The opt-in `?transfer=1` page has to run at the original origin to read the old library. A plain `cf deploy` here would replace that redirect.

## Temporary Vercel redirect

The live Vercel CDN rule sends `lazyus.vercel.app` and `/index.html` to the original Worker, which forwards visitors to Pages. The static Vercel package now points directly to Pages. Keep an explicit route to the old transfer page if changing that CDN rule. The old API is blocked. Reload older tabs to use Pages. Run Python checks locally.

If Vercel pauses the team, open the Cloudflare link directly. The redirect needs Vercel to respond. A 307 has no automatic expiry. Restoring the original site would require a working application deployment and a review of the API firewall, project routing and usage limits. Disabling the redirect alone will not restore Python playback.
