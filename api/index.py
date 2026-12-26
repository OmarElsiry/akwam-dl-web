import asyncio
import re
from contextlib import AsyncExitStack
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional, List, Dict
from .akwam_api import AkwamAPI
from . import catalogue_players, discovery, faselhd_archive, faselhd_si, file_choices, shahid4u_fans, streamtape
from . import egydead_ca, egydead_index, mywecima, public_catalogue, shahid4u_catalogue
from .egydead_api import EgyDeadAPI, EgyDeadUnavailable
from .faselhd_api import FaselhdAPI
from .wecima_api import (
    WecimaUnavailable,
    search as wecima_search,
    get_categories as wecima_categories,
    get_category_items as wecima_category_items,
    get_content_detail as wecima_detail,
    get_series_detail as wecima_series,
    get_season_episodes as wecima_episodes,
    get_homepage_tab as wecima_homepage,
    get_trends as wecima_trends,
)
from .sahid4u_api import (
    search as sahid4u_search,
    get_seasons as sahid4u_seasons,
    get_episodes as sahid4u_episodes,
    get_content_info as sahid4u_content_info,
    get_content_servers as sahid4u_servers,
    get_content_servers_and_downloads as sahid4u_servers_downloads,
    get_episode_series_info as sahid4u_episode_series_info,
)
from .royaldrama_api import (
    search as royaldrama_search,
    get_homepage as royaldrama_homepage,
    get_series as royaldrama_series,
    get_movies as royaldrama_movies,
    get_episodes_list as royaldrama_episodes_list,
    get_categories as royaldrama_categories,
    get_category_items as royaldrama_category_items,
    get_detail as royaldrama_detail,
)
from .video_resolver import VideoResolver, ResolvedVideo, media_extension
from .media_files import MAX_PLAYLIST, attachment, check_public_request, download_media, file_type
from fastapi.middleware.cors import CORSMiddleware

import os
import httpx
import uuid
import urllib.parse as _up
import time

app = FastAPI(title="Vortex Media API")

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
app.mount("/artwork", StaticFiles(directory=os.path.join(PROJECT_ROOT, "artwork")), name="artwork")
PUBLIC_ASSETS = {
    "hls-1.6.13.min.js": "vendor/hls-1.6.13.min.js",
    "binance id  425075013.jpg": "binance id  425075013.jpg",
    "0xe21e3f2149caae5330702ca0e6cf6e66f668433f.jpg": "0xe21e3f2149caae5330702ca0e6cf6e66f668433f.jpg",
}

@app.get("/", response_class=FileResponse)
async def read_root():
    return os.path.join(os.path.dirname(__file__), "..", "index.html")

@app.get("/style.css")
async def get_css():
    return FileResponse(os.path.join(PROJECT_ROOT, "style.css"), headers={"Cache-Control": "no-cache"})

@app.get("/app.js")
async def get_js():
    return FileResponse(os.path.join(PROJECT_ROOT, "app.js"), headers={"Cache-Control": "no-cache"})

@app.get("/downloads.js")
async def get_downloads_js():
    return FileResponse(os.path.join(PROJECT_ROOT, "downloads.js"), headers={"Cache-Control": "no-cache"})

@app.get("/download-worker.js")
async def get_download_worker():
    return FileResponse(os.path.join(PROJECT_ROOT, "download-worker.js"), media_type="text/javascript",
                        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/api/akwam-stream"})

@app.get("/catalog.js")
async def get_catalog():
    return FileResponse(os.path.join(PROJECT_ROOT, "catalog.js"))

@app.get("/discovery.js")
async def get_discovery_js():
    return FileResponse(os.path.join(PROJECT_ROOT, "discovery.js"), headers={"Cache-Control": "no-cache"})

@app.get("/akwam-worker.js")
async def get_worker_js():
    return FileResponse(os.path.join(os.path.dirname(__file__), "..", "akwam-worker.js"))

@app.get("/sahid4u-worker.js")
async def get_sahid4u_worker_js():
    return FileResponse(os.path.join(os.path.dirname(__file__), "..", "sahid4u-worker.js"))

@app.get("/faselhd-worker.js")
async def get_faselhd_worker_js():
    return FileResponse(os.path.join(os.path.dirname(__file__), "..", "faselhd-worker.js"))

@app.get("/favicon.svg")
async def get_favicon():
    return FileResponse(os.path.join(PROJECT_ROOT, "favicon.svg"))

@app.get("/static/{filename:path}")
async def get_public_asset(filename: str):
    asset = PUBLIC_ASSETS.get(filename)
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    return FileResponse(os.path.join(PROJECT_ROOT, asset))


# Enable CORS for frontend interaction
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

akwam = AkwamAPI()
egydead = EgyDeadAPI()
faselhd = FaselhdAPI()
video_resolver = VideoResolver()


@app.get("/api/discover/{source}")
async def discover(source: str, response: Response, group: str = 'all'):
    if source not in discovery.PROVIDERS:
        raise HTTPException(404, "Unknown source")
    if group not in ('all', 'main', 'arabic') or (group == 'arabic' and 'arabic' not in discovery.PROVIDERS[source]):
        raise HTTPException(404, "Unknown listing")
    result = await discovery.discover(source, group)
    if not result['sections']:
        raise HTTPException(503, "Listings unavailable", headers={"Cache-Control": "no-store"})
    oldest = min(section['updated'] for section in result['sections'].values())
    ttl = discovery.RETRY if result['partial'] else max(1, oldest + discovery.REFRESH - int(time.time()))
    response.headers['Cache-Control'] = f"public, max-age=0, s-maxage={ttl}"
    return result

# ------------------------------------------------------------------ #
#  Shared models
# ------------------------------------------------------------------ #

class LinkRequest(BaseModel):
    url: str

class ResolveEmbedRequest(BaseModel):
    url: str
    preload_playlists: bool = False
    quality: Optional[str] = None  # 'best', '1080p', '720p', '480p'
    # Forwarded end-user session (from the partner site) so gated players
    # (Mixdrop / vinovo / shaaheid4u) can load their source server-side.
    cookies: Optional[List[dict]] = None
    referer: Optional[str] = None

class DownloadRequest(BaseModel):
    url: str
    filename: Optional[str] = None

# ------------------------------------------------------------------ #
#  Akwam endpoints  (unchanged)
# ------------------------------------------------------------------ #

@app.get("/api/search")
def search(q: str, type: str = "movie"):
    try:
        results = akwam.search(q, type)
        # Tag each result with its source
        for r in results:
            r['source'] = 'akwam'
        return {"results": results}
    except Exception as e:
        raise HTTPException(status_code=502, detail="Source search unavailable") from e

@app.post("/api/episodes")
def get_episodes(req: LinkRequest):
    try:
        episodes = akwam.get_episodes(req.url)
        return {"episodes": episodes}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/qualities")
def get_qualities(req: LinkRequest):
    try:
        qualities = akwam.get_qualities(req.url)
        return {"qualities": qualities}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/resolve")
def resolve(req: LinkRequest):
    try:
        url = akwam.resolve_direct_url(req.url)
        return {"url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def _resolve_watch_url(target_url: str):
    return akwam.resolve_direct_url(target_url), target_url


@app.get("/api/akwam-resolve-stream")
async def akwam_resolve_stream(url: str):
    """Resolve an Akwam watch/download URL to a direct MP4 URL.

    The new Akwam site embeds direct MP4 URLs in the HTML of watch/download
    pages — no JavaScript execution needed.
    """
    if not url:
        raise HTTPException(status_code=400, detail="Missing 'url' parameter")

    if not url.startswith('http'):
        url = 'https://' + url

    loop = asyncio.get_event_loop()
    mp4_url, referer = await loop.run_in_executor(None, _resolve_watch_url, url)

    if not mp4_url:
        raise HTTPException(
            status_code=502,
            detail="Could not resolve a streamable URL from Akwam"
        )

    return {"url": mp4_url, "referer": referer}


# A browser can request the rest of a multi-gigabyte film in one open-ended
# range. Bound those responses so seeks and closed players don't leave a
# serverless function reading the whole movie. A compliant player continues
# at the next byte indicated by Content-Range. Downloads remain unmodified.
PLAYBACK_WINDOW = 8 * 1024 * 1024


def _playback_range(value):
    match = re.fullmatch(r'bytes=([0-9]{1,19})-', value or '', re.IGNORECASE)
    if not match:
        return value
    start = int(match[1])
    return f'bytes={start}-{start + PLAYBACK_WINDOW - 1}'


@app.get("/api/akwam-stream")
async def akwam_stream(url: str, request: Request, download: str = "", quality: str = "", watch: str = ""):
    """Resolve an Akwam page and proxy its media with byte-range support.

    Some Downet shards currently present an incomplete TLS chain, which makes
    an otherwise valid direct MP4 fail in browsers.  The provider keeps its
    TLS workaround scoped to ``*.downet.net``; this endpoint exposes that
    working connection as a normal same-origin video stream.
    """
    from urllib.parse import urlparse

    parsed = urlparse(url)
    hostname = (parsed.hostname or '').lower().rstrip('.')
    if parsed.scheme not in ('http', 'https') or not hostname:
        raise HTTPException(status_code=400, detail="Invalid Akwam URL")
    if (parsed.netloc not in file_choices.TITLE_HOSTS['akwam']
            or not re.match(r'^/(?:watch|link|download)/\d+(?:/|$)', parsed.path)):
        raise HTTPException(status_code=403, detail="Only Akwam pages are allowed")
    if quality and quality != file_choices.quality_label(quality):
        raise HTTPException(400, "Invalid quality")
    if watch:
        other = urlparse(watch)
        if (other.netloc not in file_choices.TITLE_HOSTS['akwam'] or other.scheme not in ('http', 'https')
                or not parsed.path.startswith('/download/')
                or other.path != '/watch/' + parsed.path.removeprefix('/download/')):
            watch = ''  # No matching backup published for this file.

    requested = request.headers.get('range')
    # The download worker requests explicit, bounded ranges. Only use the
    # parallel reader for these small transfers, preserving normal file GETs
    # and the exact requested boundaries for external download managers.
    chunk = re.fullmatch(r'bytes=(\d{1,19})-(\d{1,19})', requested or '', re.I)
    read_ahead = (bool(chunk and 0 < int(chunk[2]) - int(chunk[1]) < PLAYBACK_WINDOW)
                  if download else bool(re.fullmatch(r'bytes=\d{1,19}-', requested or '', re.I)))
    upstream, info = await asyncio.to_thread(
        akwam.stream_video, url, requested if download else _playback_range(requested),
        quality, watch, read_ahead)
    # ``requests.Response`` is falsey for 4xx/5xx statuses.  Keep a real
    # upstream response so range errors such as 416 reach the browser with
    # their Content-Range metadata instead of being collapsed into a 502.
    if upstream is None or not info:
        raise HTTPException(status_code=502, detail="Could not open Akwam stream")

    response_headers = {
        'Access-Control-Allow-Origin': '*',
        'Accept-Ranges': info.get('accept_ranges') or 'bytes',
        'Cache-Control': 'no-store',
    }
    if info.get('content_length'):
        response_headers['Content-Length'] = info['content_length']
    if info.get('content_range'):
        response_headers['Content-Range'] = info['content_range']

    if download and info['status_code'] not in (200, 206):
        upstream.close()
        raise HTTPException(502, 'This file is unavailable. Try another quality.')
    chunks = upstream.iter_content(chunk_size=65536)
    first = None
    if info['status_code'] in (200, 206):
        if 'text/html' in info['content_type'] or 'json' in info['content_type']:
            upstream.close()
            raise HTTPException(502, 'Akwam returned a page instead of video')
        if download:
            ext = 'mkv' if 'matroska' in info['content_type'] else 'mp4'
            if info['status_code'] == 200 or (info.get('content_range') or '').startswith('bytes 0-'):
                first = await asyncio.to_thread(next, chunks, b'')
                ext = file_type(first, url)
                if not ext:
                    upstream.close()
                    raise HTTPException(502, 'Invalid video response')
            response_headers['Content-Disposition'] = attachment(download, ext)
            if info.get('etag'):
                response_headers['ETag'] = info['etag']

    def stream_body():
        try:
            if first:
                yield first
            yield from chunks
        finally:
            upstream.close()

    return StreamingResponse(
        stream_body(),
        status_code=info['status_code'],
        media_type=info['content_type'],
        headers=response_headers,
    )


class BulkResolveRequest(BaseModel):
    urls: List[Dict[str, str]] # List of {name: "...", url: "..."}

@app.post("/api/bulk-resolve")
async def bulk_resolve(req: BulkResolveRequest):
    """Compatibility API. Retain missing episodes and every published file choice."""
    limit = asyncio.Semaphore(3)

    async def episode(item):
        name = item.get('name') or 'Episode'
        try:
            async with limit:
                url = item['url']
                file_choices.check_title('akwam', url)
                choices = file_choices.akwam_choices(await asyncio.to_thread(akwam.get_qualities, url))
        except Exception:
            choices = []
        for choice in choices:
            choice['url'] += '&' + _up.urlencode({'download': name + ' ' + choice['quality']})
        best = next((q for q in choices if q['quality'] == '720p'), choices[0] if choices else {})
        return {'name': name, **best, 'qualities': choices, 'available': bool(choices),
                'download_links': [q['url'] for q in choices]}

    return {'results': await asyncio.gather(*(episode(item) for item in req.urls))}


# ------------------------------------------------------------------ #
#  EgyDead endpoints
# ------------------------------------------------------------------ #

@app.get("/api/egydead/search")
async def egydead_search(q: str):
    """Search EgyDead for movies, series, seasons and episodes."""
    try:
        q = q.strip()
        if q.lower().startswith(("http://", "https://")):
            # A provider link belongs only to that catalogue. Never send it to legacy search.
            search = asyncio.to_thread(egydead_ca.search, q)
        else:
            search = asyncio.to_thread(public_catalogue.search, q, egydead_index.search, egydead.search)
        results = await asyncio.wait_for(search, timeout=28)
        return {"results": results}
    except public_catalogue.CatalogueNotFound:
        return {"results": []}
    except asyncio.TimeoutError as e:
        raise HTTPException(status_code=504, detail="Source search timed out") from e
    except Exception as e:
        raise HTTPException(status_code=502, detail="Source search unavailable") from e

@app.post("/api/egydead/seasons")
async def egydead_seasons(req: LinkRequest, offset: int = 0):
    """Get seasons list for an EgyDead series page."""
    try:
        loop = asyncio.get_event_loop()
        if egydead_ca.owns(req.url):
            return await loop.run_in_executor(None, egydead_index.listing, req.url, "seasons", offset)
        seasons = await loop.run_in_executor(None, egydead.get_seasons, req.url)
        return {"seasons": seasons}
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, str(exc)) from exc
    except EgyDeadUnavailable as e:
        raise HTTPException(status_code=502, detail="EgyDead seasons unavailable") from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/egydead/episodes")
async def egydead_episodes(req: LinkRequest, offset: int = 0):
    """Get episode list for an EgyDead season page."""
    try:
        loop = asyncio.get_event_loop()
        if egydead_ca.owns(req.url):
            return await loop.run_in_executor(None, egydead_index.listing, req.url, "episodes", offset)
        episodes = await loop.run_in_executor(None, egydead.get_episodes, req.url)
        return {"episodes": episodes}
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, str(exc)) from exc
    except EgyDeadUnavailable as e:
        raise HTTPException(status_code=502, detail="EgyDead episodes unavailable") from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/egydead/watch")
async def egydead_watch(req: LinkRequest):
    """Extract embed / direct stream URLs from a movie or episode page."""
    try:
        loop = asyncio.get_event_loop()
        handler = egydead_index.watch if egydead_ca.owns(req.url) else egydead.get_watch_url
        watch_data = await loop.run_in_executor(None, handler, req.url)
        return watch_data
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, str(exc)) from exc
    except EgyDeadUnavailable as e:
        raise HTTPException(status_code=502, detail="EgyDead video unavailable") from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ------------------------------------------------------------------ #
#  Wecima endpoints
# ------------------------------------------------------------------ #

class WecimaSlugRequest(BaseModel):
    slug: str
    page: Optional[int] = 1

class WecimaSeasonRequest(BaseModel):
    post_id: str
    season: int = 1

@app.get("/api/wecima/search")
async def wecima_search_ep(q: str):
    """Search Wecima for movies and series."""
    try:
        loop = asyncio.get_event_loop()
        results = await asyncio.wait_for(loop.run_in_executor(
            None, public_catalogue.search, q, mywecima.search, wecima_search
        ), timeout=28)
        return {"results": results}
    except asyncio.TimeoutError as e:
        raise HTTPException(status_code=504, detail="Source search timed out") from e
    except Exception as e:
        raise HTTPException(status_code=502, detail="Source search unavailable") from e

@app.get("/api/wecima/categories")
async def wecima_list_categories():
    """List all available Wecima categories."""
    try:
        return {"categories": [c for c in wecima_categories() if c["slug"] in mywecima.CATEGORIES]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/wecima/category")
async def wecima_category(req: WecimaSlugRequest):
    """Get items from a specific category page."""
    try:
        loop = asyncio.get_event_loop()
        number = req.page or 1
        if req.slug in mywecima.CATEGORIES:
            try:
                items = await loop.run_in_executor(None, mywecima.category, req.slug, number)
                return {"items": items}
            except public_catalogue.CatalogueUnavailable:
                pass
        items = await loop.run_in_executor(None, wecima_category_items, req.slug, number)
        return {"items": items}
    except WecimaUnavailable as e:
        raise HTTPException(status_code=502, detail=str(e)) from e

@app.post("/api/wecima/detail")
async def wecima_content_detail(req: LinkRequest):
    """Get movie/episode detail: servers + downloads + metadata."""
    try:
        loop = asyncio.get_event_loop()
        handler = mywecima.watch if mywecima.owns(req.url) else wecima_detail
        data = await loop.run_in_executor(None, handler, req.url)
        return data
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, "Provider page unavailable") from exc
    except WecimaUnavailable as e:
        raise HTTPException(status_code=502, detail=str(e)) from e

@app.post("/api/wecima/series")
async def wecima_series_detail(req: LinkRequest):
    """Get series metadata and season list."""
    try:
        loop = asyncio.get_event_loop()
        handler = mywecima.series if mywecima.owns(req.url) else wecima_series
        data = await loop.run_in_executor(None, handler, req.url)
        return data
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, "Provider page unavailable") from exc
    except WecimaUnavailable as e:
        raise HTTPException(status_code=502, detail=str(e)) from e

@app.post("/api/wecima/episodes")
async def wecima_season_episodes(req: WecimaSeasonRequest):
    """Get episodes for a given season of a series."""
    try:
        loop = asyncio.get_event_loop()
        handler = mywecima.episodes if mywecima.owns(req.post_id) else wecima_episodes
        episodes = await loop.run_in_executor(None, handler, req.post_id, req.season)
        return {"episodes": episodes}
    except (WecimaUnavailable, public_catalogue.CatalogueUnavailable) as e:
        raise HTTPException(status_code=502, detail=str(e)) from e

@app.get("/api/wecima/homepage")
async def wecima_homepage_ep(tab: str = "new"):
    """Get homepage content by tab: new, movies, series, episodes."""
    try:
        loop = asyncio.get_event_loop()
        try:
            items = await loop.run_in_executor(None, mywecima.browse, tab)
        except public_catalogue.CatalogueUnavailable:
            items = await loop.run_in_executor(None, wecima_homepage, tab)
        return {"items": items}
    except WecimaUnavailable as e:
        raise HTTPException(status_code=502, detail=str(e)) from e

@app.get("/api/wecima/trends")
async def wecima_trends_ep():
    """Get trending content."""
    try:
        loop = asyncio.get_event_loop()
        try:
            items = await loop.run_in_executor(None, mywecima.browse, "trends")
        except public_catalogue.CatalogueUnavailable:
            items = await loop.run_in_executor(None, wecima_trends)
        return {"items": items}
    except WecimaUnavailable as e:
        raise HTTPException(status_code=502, detail=str(e)) from e

# ------------------------------------------------------------------ #
#  Sahid4u endpoints (server-side fallback)
# ------------------------------------------------------------------ #

@app.get("/api/sahid4u/search")
async def sahid4u_search_ep(q: str):
    """Search Sahid4u for movies and series."""
    try:
        loop = asyncio.get_event_loop()
        results = await asyncio.wait_for(loop.run_in_executor(
            None, public_catalogue.search, q, shahid4u_catalogue.search, sahid4u_search
        ), timeout=28)
        return {"results": results}
    except asyncio.TimeoutError as e:
        raise HTTPException(status_code=504, detail="Source search timed out") from e
    except Exception as e:
        raise HTTPException(status_code=502, detail="Source search unavailable") from e

@app.post("/api/sahid4u/seasons")
async def sahid4u_seasons_ep(req: LinkRequest):
    """Get seasons for a Sahid4u series page."""
    try:
        loop = asyncio.get_event_loop()
        handler = shahid4u_catalogue.seasons if shahid4u_catalogue.owns(req.url) else sahid4u_seasons
        seasons = await loop.run_in_executor(None, handler, req.url)
        return {"seasons": seasons}
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, "Provider page unavailable") from exc
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/sahid4u/episodes")
async def sahid4u_episodes_ep(req: LinkRequest):
    """Get episodes for a Sahid4u season page."""
    try:
        loop = asyncio.get_event_loop()
        handler = shahid4u_catalogue.episodes if shahid4u_catalogue.owns(req.url) else sahid4u_episodes
        episodes = await loop.run_in_executor(None, handler, req.url)
        return {"episodes": episodes}
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, "Provider page unavailable") from exc
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/sahid4u/watch")
async def sahid4u_watch_ep(req: LinkRequest):
    """Get servers and download info for a Sahid4u content page."""
    try:
        loop = asyncio.get_event_loop()
        handler = shahid4u_catalogue.watch if shahid4u_catalogue.owns(req.url) else sahid4u_servers_downloads
        data = await loop.run_in_executor(None, handler, req.url)
        return data
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, "Provider page unavailable") from exc
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/sahid4u/episode-series-info")
async def sahid4u_episode_series_info_ep(req: LinkRequest):
    """Get series and season info from an episode page."""
    try:
        loop = asyncio.get_event_loop()
        handler = shahid4u_catalogue.episode_series_info if shahid4u_catalogue.owns(req.url) else sahid4u_episode_series_info
        data = await loop.run_in_executor(None, handler, req.url)
        return data
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, "Provider page unavailable") from exc
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ------------------------------------------------------------------ #
#  FaselHD endpoints
# ------------------------------------------------------------------ #

class FaselhdCategorySlugRequest(BaseModel):
    slug: str
    page: Optional[int] = 1

@app.get("/api/faselhd/search")
async def faselhd_search(q: str):
    """Search FaselHD."""
    try:
        loop = asyncio.get_event_loop()
        results = await asyncio.wait_for(loop.run_in_executor(None, faselhd.search, q), timeout=28)
        return {"results": results}
    except asyncio.TimeoutError as e:
        raise HTTPException(status_code=504, detail="Source search timed out") from e
    except Exception as e:
        raise HTTPException(status_code=502, detail="Source search unavailable") from e

@app.get("/api/faselhd/categories")
async def faselhd_categories():
    """List FaselHD categories."""
    try:
        loop = asyncio.get_event_loop()
        cats = await loop.run_in_executor(None, faselhd.get_categories)
        return {"categories": cats}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/faselhd/category")
async def faselhd_category_posts(req: FaselhdCategorySlugRequest):
    """Get posts in a FaselHD category."""
    try:
        loop = asyncio.get_event_loop()
        posts = await loop.run_in_executor(None, faselhd.get_category_posts, req.slug, req.page)
        return {"posts": posts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/faselhd/post/{post_id}")
async def faselhd_post_detail(post_id: int, slug: str | None = None):
    """New episode cards identify the player by slug before a post ID exists."""
    try:
        detail = await asyncio.to_thread(faselhd.get_post_detail, post_id, slug)
        if detail is None:
            raise HTTPException(status_code=404, detail="Post not found")
        return detail
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=502, detail="FaselHD title unavailable") from e

@app.get("/api/faselhd/servers/{post_id}")
async def faselhd_get_servers(post_id: int):
    """Get available servers/embeds for a FaselHD post."""
    try:
        loop = asyncio.get_event_loop()
        # The WordPress post ID is not the player POST_ID expected by
        # ajax.php. get_post_detail fetches the canonical post page first and
        # lets _get_servers translate it, just like the main FaselHD UI path.
        detail = await loop.run_in_executor(None, faselhd.get_post_detail, post_id)
        return {"servers": (detail or {}).get("servers", [])}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/faselhd/series/{slug}")
async def faselhd_series(slug: str):
    """Get series structure (seasons & episodes) for a FaselHD series."""
    try:
        loop = asyncio.get_event_loop()
        data = await loop.run_in_executor(None, faselhd.get_series_structure, slug)
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/faselhd/trending")
async def faselhd_trending():
    """Get trending content from FaselHD."""
    try:
        loop = asyncio.get_event_loop()
        items = await loop.run_in_executor(None, faselhd.get_trending)
        return {"items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/faselhd/resolve")
async def faselhd_resolve(req: LinkRequest):
    """Resolve a FaselHD embed URL to direct video URL."""
    try:
        loop = asyncio.get_event_loop()
        # Try FaselHD-specific resolvers first
        result = await loop.run_in_executor(None, lambda: faselhd.resolve_govid_embed(req.url, None))
        if not result:
            result = await loop.run_in_executor(None, faselhd.resolve_embed, req.url)
        # Fall back to generic VideoResolver (which includes browser fallback)
        if not result:
            resolved = await video_resolver.resolve(req.url)
            if resolved:
                result = {
                    'url': resolved.url,
                    'title': resolved.title,
                    'ext': resolved.ext,
                    'quality': resolved.quality,
                    'filesize': resolved.filesize,
                }
        return result or {"error": "Could not resolve embed"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ------------------------------------------------------------------ #
#  Royal-Drama endpoints
# ------------------------------------------------------------------ #

@app.get("/api/royaldrama/search")
async def royaldrama_search_ep(q: str):
    """Search Royal-Drama (best-effort — the site's search is bot-protected)."""
    try:
        loop = asyncio.get_event_loop()
        results = await asyncio.wait_for(loop.run_in_executor(None, royaldrama_search, q), timeout=28)
        return {"results": results}
    except asyncio.TimeoutError as e:
        raise HTTPException(status_code=504, detail="Source search timed out") from e
    except Exception as e:
        raise HTTPException(status_code=502, detail="Source search unavailable") from e

@app.get("/api/royaldrama/home")
async def royaldrama_home_ep():
    try:
        loop = asyncio.get_event_loop()
        items = await loop.run_in_executor(None, royaldrama_homepage)
        return {"items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/royaldrama/series")
async def royaldrama_series_ep(page: int = 1):
    try:
        loop = asyncio.get_event_loop()
        items = await loop.run_in_executor(None, royaldrama_series, page)
        return {"items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/royaldrama/movies")
async def royaldrama_movies_ep(page: int = 1):
    try:
        loop = asyncio.get_event_loop()
        items = await loop.run_in_executor(None, royaldrama_movies, page)
        return {"items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/royaldrama/episodes")
async def royaldrama_episodes_ep(page: int = 1):
    try:
        loop = asyncio.get_event_loop()
        items = await loop.run_in_executor(None, royaldrama_episodes_list, page)
        return {"items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/royaldrama/categories")
async def royaldrama_categories_ep():
    return {"categories": royaldrama_categories()}

@app.get("/api/royaldrama/category")
async def royaldrama_category_ep(slug: str):
    try:
        loop = asyncio.get_event_loop()
        items = await loop.run_in_executor(None, royaldrama_category_items, slug)
        return {"items": items}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/royaldrama/detail")
async def royaldrama_detail_ep(url: str):
    """Get metadata + episodes + a server link for a Royal-Drama watch page."""
    try:
        loop = asyncio.get_event_loop()
        data = await loop.run_in_executor(None, royaldrama_detail, url)
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ------------------------------------------------------------------ #
#  Sahid4u endpoints
# ------------------------------------------------------------------ #

@app.post("/api/sahid4u/servers")
async def sahid4u_servers_ep(req: LinkRequest):
    """Get watch servers for a Sahid4u content URL."""

    try:
        loop = asyncio.get_event_loop()
        handler = shahid4u_catalogue.servers if shahid4u_catalogue.owns(req.url) else sahid4u_servers
        servers = await loop.run_in_executor(None, handler, req.url)
        return {"servers": servers}
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, "Provider page unavailable") from exc
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/sahid4u/info")
async def sahid4u_info_ep(req: LinkRequest):
    """Get content info (title, watch/download URLs)."""

    try:
        loop = asyncio.get_event_loop()
        handler = shahid4u_catalogue.info if shahid4u_catalogue.owns(req.url) else sahid4u_content_info
        info = await loop.run_in_executor(None, handler, req.url)
        return info
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, "Provider page unavailable") from exc
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ------------------------------------------------------------------ #
#  Video Resolver endpoint
#  Resolves embed player URLs to direct video URLs using yt-dlp.
# ------------------------------------------------------------------ #

async def _egybestvid_playlist(embed_url: str):
    try:
        return await asyncio.to_thread(egydead_ca.public_playlist, embed_url)
    except public_catalogue.CatalogueUnavailable as exc:
        raise HTTPException(502, 'No public playlist available') from exc


async def _resolve_video(req: ResolveEmbedRequest):
    """Resolve one published player without creating a playback session."""
    if not req.url:
        raise HTTPException(status_code=400, detail="Missing 'url' parameter")

    try:
        result = None
        used_specific_resolver = False
        embed_hostname = (_up.urlparse(req.url).hostname or '').lower()
        if not embed_hostname or _up.urlsplit(req.url).scheme not in ('http', 'https'):
            raise HTTPException(400, 'Invalid player URL')
        if (catalogue_players.is_shahid_link(req.url, {'secure_stream'})
                or shahid4u_fans.is_video_file(req.url)):
            # Follow the file redirect in the same request as the range read.
            # A CDN URL obtained on another worker may already be unusable.
            ref = catalogue_players.SHAHID_CATALOGUE + '/'
            return ResolvedVideo(url=req.url, ext='mp4', media_referer=ref), True
        if embed_hostname == 'www.faselhd.si':
            source = await faselhd_si.playlist(req.url)
            playlists = await _fasel_preload(req.url, source) if req.preload_playlists else None
            return ResolvedVideo(url=source.master, ext='m3u8', media_referer=source.ref,
                                 preloaded_playlists=playlists), True
        if embed_hostname == 'streamtape.cc':
            source = await streamtape.media(req.url)
            return ResolvedVideo(url=source, ext='mp4', media_referer=req.url), True
        lookup = catalogue_players.resolver(req.url)
        if lookup:
            if asyncio.iscoroutinefunction(lookup):
                media, ref = await lookup(req.url)
            else:
                media, ref = await asyncio.to_thread(lookup, req.url)
            extension = media_extension(media)
            if not extension:
                raise HTTPException(502, 'Unsupported player source')
            return ResolvedVideo(url=media, ext=extension, media_referer=ref), True
        if embed_hostname == 'egybestvid.com':
            embed = egydead_ca.EMBED_URL.fullmatch(req.url)
            if not embed:
                raise HTTPException(400, 'Invalid player URL')
            manifest = await _egybestvid_playlist(req.url)
            result = ResolvedVideo(url=manifest, ext='m3u8', media_referer=req.url)
        if not media_extension(req.url) and (embed_hostname == 'govid.live' or embed_hostname.endswith('.govid.live')):
            # FaselHD's Govid wrapper exposes the real HLS source as hex JS.
            # Its focused extractor is much faster and more reliable than the
            # generic yt-dlp/browser chain.
            loop = asyncio.get_event_loop()
            specific = await loop.run_in_executor(
                None, faselhd.resolve_govid_embed, req.url, None)
            if specific and specific.get('url') and specific.get('type') in ('hls', 'mp4'):
                used_specific_resolver = True
                result = ResolvedVideo(
                    url=specific['url'],
                    ext='m3u8' if specific['type'] == 'hls' else 'mp4',
                )
        if result is None:
            result = await asyncio.wait_for(video_resolver.resolve(
                req.url, cookies=req.cookies, referer=req.referer), timeout=30)
        if not result or not result.url:
            raise HTTPException(
                status_code=502, 
                detail="Could not resolve video URL from embed"
            )
        
        return result, used_specific_resolver
    except TimeoutError as exc:
        raise HTTPException(504, 'The video host timed out') from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, 'Video host unavailable') from exc


def _media_ref(req, result, specific):
    parts = _up.urlsplit(req.url)
    return result.media_referer or (req.url if specific else f'{parts.scheme}://{parts.netloc}/')


@app.post("/api/resolve-embed")
async def resolve_embed(req: ResolveEmbedRequest):
    if streamtape.EMBED.fullmatch(req.url):
        # The CDN session cannot move between workers. Validate the player
        # and its file in the range/download request, where it will be used.
        proxy = '/api/proxy-stream?' + _up.urlencode({'url': req.url})
        return {'url': proxy, 'proxy_url': proxy, 'ext': 'mp4', 'title': None, 'quality': None,
                'filesize': None, 'formats': None,
                'download_url': '/api/download/faselhd/streamtape?' + _up.urlencode({'page': req.url})}
    try:
        result, used_specific_resolver = await _resolve_video(req)
        embed = egydead_ca.EMBED_URL.fullmatch(req.url)
        response = {
            "url": result.url,
            "title": result.title,
            "ext": result.ext,
            "quality": result.quality,
            "filesize": result.filesize,
            "formats": result.formats,
        }
        from urllib.parse import quote
        if faselhd_si.is_player(req.url):
            # Playlist URLs are tied to the worker that opened the player. A
            # later request can reach a different worker, even within a region.
            response['proxy_url'] = _fasel_playlist_url(req.url)
            response['url'] = response['proxy_url']
            kind = 'movie' if faselhd_si.WATCH.fullmatch(req.url) else 'episode'
            response['download_url'] = f'/api/download/faselhd/{kind}?' + _up.urlencode({'page': req.url})
            if result.preloaded_playlists:
                response['playlists'] = result.preloaded_playlists
            return response
        if embed:
            # A download can land on a different serverless instance. This
            # public player needs only its ID to obtain a fresh playlist.
            response['download_url'] = f'/api/download/egybestvid/{embed[1]}'
            response['proxy_url'] = (
                f"/api/hls-seg?url={quote(result.url, safe='')}&ref={quote(req.url, safe='')}"
            )
            return response
        embed_host = f"{_up.urlparse(req.url).scheme}://{_up.urlparse(req.url).netloc}"
        # Cookie-backed results need the session proxy.  Media CDNs generally
        # validate the embed origin, while req.referer is only the partner page
        # used to unlock the embed itself.
        media_ref = _media_ref(req, result, used_specific_resolver)
        ref_parts = _up.urlsplit(media_ref)
        origin = f'{ref_parts.scheme}://{ref_parts.netloc}'
        cookies = result.media_cookies or req.cookies or []
        sid = _store_session(cookies, media_ref, origin)
        SESSION_STORE[sid]['media_url'] = result.url
        response['download_url'] = f'/api/download/{sid}'
        if cookies:
            # result.url is the captured media URL (m3u8 manifest OR direct file).
            target = result.url
            response["proxy_url"] = (
                f"/api/media-proxy?sid={sid}&url={quote(target, safe='')}"
            )
        elif result.ext == 'm3u8':
            from .browser_extractor import _host_is_sahid4u
            if result.media_referer or media_extension(req.url) == 'm3u8':
                response["proxy_url"] = (
                    f"/api/hls-seg?url={quote(result.url, safe='')}"
                    f"&ref={quote(media_ref, safe='')}"
                )
            elif _host_is_sahid4u(req.url):
                # Sahid4u capture already produced the final signed master; the
                # generic hls-proxy browser pass would rerun a consumed click.
                response["proxy_url"] = (
                    f"/api/hls-seg?url={quote(result.url, safe='')}"
                    f"&ref={quote(embed_host + '/', safe='')}"
                )
            elif used_specific_resolver:
                # Govid already yielded the final manifest; do not repeat the
                # much slower browser extraction on its wrapper URL.
                response["proxy_url"] = (
                    f"/api/hls-seg?url={quote(result.url, safe='')}"
                    f"&ref={quote(req.url, safe='')}"
                )
            else:
                # Standard JS-only HLS: capture player state/cookies on demand.
                response["proxy_url"] = f"/api/hls-proxy?url={quote(req.url, safe='')}"
                if req.referer:
                    response["proxy_url"] += (
                        f"&referer={quote(req.referer, safe='')}"
                    )
        else:
            # Direct files are also proxied so CORS, TLS and Referer policy are
            # consistent across hosts and byte-range seeking keeps working.
            response["proxy_url"] = (
                f"/api/proxy-stream?url={quote(result.url, safe='')}"
                f"&referer={quote(media_ref, safe='')}"
            )
        return response
    except asyncio.TimeoutError as exc:
        raise HTTPException(504, 'The video host timed out') from exc
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ------------------------------------------------------------------ #
#  Download choices and file delivery for all providers
# ------------------------------------------------------------------ #

class FileRequest(BaseModel):
    url: str = ''
    post_id: int = 0


async def _published_files(provider, url, post_id):
    file_choices.check_title(provider, url, post_id)
    req = LinkRequest(url=url)
    try:
        if provider == 'faselhd':
            parts = _up.urlsplit(url)
            slug = parts.path.strip('/') if parts.hostname == 'faselhd.online' else None
            if faselhd_si.MOVIE.fullmatch(url) or faselhd_archive.VIDEO.fullmatch(url):
                slug = url
            if not slug and not 0 < post_id <= 9999999999:
                raise HTTPException(400, 'Invalid FaselHD post')
            detail = await faselhd_post_detail(post_id, slug or None)
            url = detail.get('url') or url
        elif provider == 'royaldrama':
            detail = await royaldrama_detail_ep(url)
        elif provider == 'sahid4u':
            detail = await sahid4u_watch_ep(req)
        elif provider == 'wecima':
            detail = await wecima_content_detail(req)
        elif provider == 'egydead':
            detail = await egydead_watch(req)
        else:
            raise HTTPException(400, 'Unsupported provider')
        return url, file_choices.file_groups(detail, url)
    except HTTPException as exc:
        if exc.status_code in (400, 404):
            raise
        raise HTTPException(502, 'Could not read this title. Try again.') from exc


@app.post('/api/faselhd/alternate', include_in_schema=False)
async def faselhd_alternate(req: FileRequest):
    """Old clients can still ask. Never contact another catalogue for FaselHD."""
    return {'alternate': None}


def _file_headers(referer, origin):
    return {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Referer': referer, 'Origin': origin,
    }


async def _file_source(target, page):
    if media_extension(target) or catalogue_players.is_shahid_link(target, {'secure_stream'}):
        parts = _up.urlsplit(page)
        return target, _file_headers(page, f'{parts.scheme}://{parts.netloc}'), [], None
    req = ResolveEmbedRequest(url=target, referer=page)
    result, specific = await _resolve_video(req)
    ref = _media_ref(req, result, specific)
    parts = _up.urlsplit(ref)
    headers = _file_headers(ref, f'{parts.scheme}://{parts.netloc}')
    if egydead_ca.is_playlist_host(result.url) or egydead_ca.EMBED_URL.fullmatch(target):
        headers = {}
    return result.url, headers, result.media_cookies or [], result.quality


async def _download_source(target, page, filename, height):
    """Reopen a failed movie player once, before sending attachment headers."""
    started = time.monotonic()
    media = None
    try:
        media, headers, cookies, _ = await _file_source(target, page)
        return await download_media(media, filename, headers, cookies, height=height or None)
    except HTTPException as exc:
        elapsed = time.monotonic() - started
        if exc.status_code not in (502, 504):
            raise
        if streamtape.EMBED.fullmatch(target) and elapsed <= 23:
            streamtape.expire(target, media)
        elif faselhd_si.WATCH.fullmatch(target) and elapsed <= 12:
            faselhd_si.expire_playlist(target, media)
        else:
            raise
    media, headers, cookies, _ = await _file_source(target, page)
    return await download_media(media, filename, headers, cookies, height=height or None)


@app.post('/api/download-options/{provider}')
async def download_options(provider: str, req: FileRequest):
    """Check one title at a time so large seasons can report results incrementally."""
    if provider == 'akwam':
        file_choices.check_title(provider, req.url)
        try:
            rows = await asyncio.to_thread(akwam.get_qualities, req.url)
        except Exception as exc:
            raise HTTPException(502, 'Could not check the Akwam files') from exc
        return {'qualities': file_choices.akwam_choices(rows)}
    page, groups = await _published_files(provider, req.url, req.post_id)
    choices = await file_choices.inspect_choices(provider, page, req.post_id, groups, _file_source)
    return {'qualities': choices}


@app.get('/api/download/title/{provider}')
async def download_title(provider: str, url: str = '', post_id: int = 0, quality: str = '',
                         height: int = 0, host: str = '', filename: str = 'video', player: str = ''):
    """Refresh the title on this worker. A copied link contains no temporary player session."""
    if (quality and quality != file_choices.quality_label(quality)) or not 0 <= height <= 8640:
        raise HTTPException(400, 'Invalid quality')
    if player and (provider != 'sahid4u' or host != catalogue_players.PLAYER or
                   player not in catalogue_players.SHAHID_PLAYERS):
        raise HTTPException(400, 'Invalid player')
    page, groups = await _published_files(provider, url, post_id)
    candidates = groups.get(quality, [])
    # Unlabelled hosts can carry different resolutions. Do not replace the
    # selected file with another host unless the publisher confirms its quality.
    ordered = sorted(candidates, key=lambda item: _up.urlsplit(item[0]).hostname != host)
    if host and not quality:
        ordered = [item for item in ordered if _up.urlsplit(item[0]).hostname == host]
    if player:
        ordered = [item for item in ordered if catalogue_players.is_shahid_link(item[0], {player})]
    if not ordered:
        raise HTTPException(404, 'This quality is no longer available')
    deadline = asyncio.get_running_loop().time() + 40
    for target, _ in ordered:
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            break
        try:
            async with asyncio.timeout(remaining):
                return await _download_source(target, page, filename, height)
        except (HTTPException, TimeoutError, ValueError):
            continue
    raise HTTPException(502, 'No file from this host. Try another quality or source.')


@app.get("/api/download/egybestvid/{video_id}")
async def download_egybestvid(video_id: str, filename: str = "video", height: int = 0):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", video_id):
        raise HTTPException(400, 'Invalid player ID')
    manifest = await _egybestvid_playlist(f'https://egybestvid.com/embed-{video_id}.html')
    if height:
        return await download_media(manifest, filename, {}, [], height=height)
    return await download_media(manifest, filename, {}, [])


@app.get("/api/download/{sid}")
async def download_video(sid: str, filename: str = "video", height: int = 0):
    """Use the same resolved file, referrer and session as the selected player."""
    session = _get_session(sid)
    if not session or not session.get('media_url'):
        raise HTTPException(410, 'Link expired. Select the server again.')
    public = egydead_ca.is_playlist_host(session['media_url'])
    headers = {} if public else _file_headers(session['referer'], session['host'])
    return await download_media(session['media_url'], filename, headers,
                                [] if public else session['cookies'], height=height or None)


@app.post("/api/egydead/download")
async def egydead_download(req: DownloadRequest):
    """Keep the original endpoint compatible with the shared streaming path."""
    data = await resolve_embed(ResolveEmbedRequest(url=req.url))
    filename = req.filename or data.get('title') or 'video'
    if egydead_ca.EMBED_URL.fullmatch(req.url):
        return await download_media(data['url'], filename, {}, [])
    sid = data['download_url'].rsplit('/', 1)[1]
    return await download_video(sid, filename)


# ------------------------------------------------------------------ #
#  Proxy Stream endpoint
#  Downloads from the embed server and streams to the client,
#  preventing ad redirects and enabling server-side caching.
# ------------------------------------------------------------------ #

async def _player_response(client, url, headers):
    """Open session-bound files on this worker and validate progressive video ranges."""
    value = headers.get('Range')
    bounded = _playback_range(value)
    if streamtape.EMBED.fullmatch(url):
        headers = {**headers, 'Referer': url, 'Origin': 'https://streamtape.cc'}
        if bounded:
            headers['Range'] = bounded
        target = None
        for attempt in range(2):
            try:
                target = await streamtape.media(url, expired=target)
            except Exception as exc:
                raise HTTPException(502, 'The movie server is unavailable') from exc
            request = client.build_request('GET', target, headers=headers)
            response = await client.send(request, stream=True, follow_redirects=False)
            if response.status_code in (401, 403, 404, 410) and attempt == 0:
                await response.aclose()
                continue
            if response.status_code not in (200, 206):
                await response.aclose()
                raise HTTPException(502, 'The movie server did not return video')
            return response
    match = re.fullmatch(r'bytes=([0-9]{1,19})-([0-9]{1,20})', bounded or '', re.I)
    shahid = (shahid4u_fans.is_video_file(url)
              or catalogue_players.is_shahid_link(url, {'secure_stream'}))
    if not shahid or not match:
        return await client.send(client.build_request('GET', url, headers=headers), stream=True)

    # This CDN intermittently answers a seek with HTTP 200 and the entire film.
    # Close the incorrect response before reading it. Never send byte zero as
    # the beginning of a later range or buffer a whole movie in the function.
    start, end = map(int, match.groups())
    for attempt in range(3):
        req = client.build_request('GET', url, headers={**headers, 'Range': bounded})
        try:
            response = await client.send(req, stream=True)
        except (httpx.ReadError, httpx.ConnectError, httpx.RemoteProtocolError):
            if attempt == 2:
                raise
            continue
        if (response.status_code in (502, 503, 504) and attempt < 2
                and 'retry-after' not in response.headers):
            await response.aclose()
            await asyncio.sleep(0.2 * (attempt + 1))
            continue
        if response.status_code not in (200, 206):
            return response
        returned = re.fullmatch(r'bytes (\d{1,20})-(\d{1,20})/(\d{1,20})',
                                response.headers.get('content-range', ''), re.I)
        if response.status_code == 206 and returned:
            first, last, size = map(int, returned.groups())
            if (start == first <= last <= min(end, size - 1)
                    and response.headers.get('content-length', str(last - first + 1)) == str(last - first + 1)):
                return response
        await response.aclose()
    raise HTTPException(502, 'Video host did not return the requested range')


@app.get("/api/proxy-stream")
async def proxy_stream(url: str, request: Request, referer: str = ""):
    """Proxy a video stream through the server.
    
    This downloads the video from the remote server and streams it to the
    client. This avoids:
    - Ad popups from embed players
    - CORS issues
    - Referrer-based blocking
    """
    if not url:
        raise HTTPException(status_code=400, detail="Missing 'url' parameter")

    # Validate URL to prevent SSRF attacks
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https'):
        raise HTTPException(status_code=400, detail="Invalid URL scheme")
    if not parsed.hostname:
        raise HTTPException(status_code=400, detail="Invalid URL")
    # Block internal network access (basic SSRF prevention)
    hostname = parsed.hostname.lower()
    blocked = ['localhost', '127.0.0.1', '0.0.0.0', '::1', '169.254']
    if any(hostname.startswith(b) for b in blocked) or hostname.endswith('.local'):
        raise HTTPException(status_code=403, detail="Access denied")

    # Forward Range header for seeking support
    range_header = request.headers.get('range')
    ref = url
    if referer:
        ref_parsed = urlparse(referer)
        if ref_parsed.scheme in ('http', 'https') and ref_parsed.hostname:
            ref = referer
    ref_parsed = urlparse(ref)
    origin = f"{ref_parsed.scheme}://{ref_parsed.netloc}"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Referer': ref,
        'Origin': origin,
        'Accept': '*/*',
        'Accept-Encoding': 'identity',
    }
    if range_header:
        headers['Range'] = range_header

    try:
        client = httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(20.0, read=120.0),
                                   event_hooks={'request': [check_public_request]})

        # Stream the response
        response = await _player_response(client, url, headers)

        # Determine content type
        content_type = response.headers.get('content-type', 'video/mp4')
        if ('text/html' in content_type.lower() or 'application/json' in content_type.lower()) and response.is_success:
            await response.aclose()
            await client.aclose()
            raise HTTPException(502, 'Media host returned a page instead of video')
        content_length = response.headers.get('content-length') if not response.headers.get('content-encoding') else None
        content_range = response.headers.get('content-range')
        accept_ranges = response.headers.get('accept-ranges', 'bytes')

        resp_headers = {
            'Content-Type': content_type,
            'Accept-Ranges': accept_ranges,
            'Access-Control-Allow-Origin': '*',
            # Resolved host URLs are usually signed and short-lived.
            'Cache-Control': 'no-store',
        }
        if content_length:
            resp_headers['Content-Length'] = content_length
        if content_range:
            resp_headers['Content-Range'] = content_range

        status_code = response.status_code

        async def stream_generator():
            try:
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    yield chunk
            finally:
                await response.aclose()
                await client.aclose()

        return StreamingResponse(
            stream_generator(),
            status_code=status_code,
            headers=resp_headers,
            media_type=content_type
        )
    except HTTPException:
        if 'client' in locals():
            await client.aclose()
        raise
    except httpx.HTTPError as e:
        if 'response' in locals():
            await response.aclose()
        if 'client' in locals():
            await client.aclose()
        raise HTTPException(status_code=502, detail=f"Upstream error: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ------------------------------------------------------------------ #
#  HLS Proxy  (for EarnVids-style / JS-only embed hosts)
#  These hosts serve an HLS manifest that is referer-locked to the embed
#  host and rotates on a short TTL, so a plain direct link is unusable.
#  We capture a fresh manifest in a browser session, then proxy the
#  manifest + every variant/segment through our server (injecting the
#  required Referer) so the client can play it.
# ------------------------------------------------------------------ #

_HLS_SEG_CT = 'application/vnd.apple.mpegurl'


# ------------------------------------------------------------------ #
#  Session store for forwarded user cookies/referer
#  (used by /api/media-proxy to replay a gated host's session)
# ------------------------------------------------------------------ #
SESSION_STORE: dict = {}
SESSION_TTL = 1800  # seconds
SESSION_MAX = 256


def _store_session(cookies, referer, host):
    now = time.time()
    expired = [key for key, value in SESSION_STORE.items()
               if now - value.get('ts', 0) > SESSION_TTL]
    for key in expired:
        SESSION_STORE.pop(key, None)
    while len(SESSION_STORE) >= SESSION_MAX:
        oldest = min(SESSION_STORE, key=lambda key: SESSION_STORE[key].get('ts', 0))
        SESSION_STORE.pop(oldest, None)
    sid = uuid.uuid4().hex
    SESSION_STORE[sid] = {
        'cookies': cookies or [],
        'referer': referer,
        'host': host,
        'ts': now,
    }
    return sid


def _get_session(sid):
    s = SESSION_STORE.get(sid)
    if not s:
        return None
    now = time.time()
    if now - s['ts'] > SESSION_TTL:
        SESSION_STORE.pop(sid, None)
        return None
    # Sessions back active HLS playback, so expiry and capacity eviction must
    # be based on the most recent segment request rather than creation time.
    s['ts'] = now
    return s


def _cookie_dict_for(cookies, target_host):
    """Build a name->value dict of cookies whose domain matches target_host."""
    out = {}
    for c in (cookies or []):
        if not isinstance(c, dict) or not c.get('name'):
            continue
        dom = (c.get('domain') or c.get('host') or '').lstrip('.')
        if dom and not (target_host == dom or target_host.endswith('.' + dom)):
            continue
        out[c['name']] = str(c.get('value', ''))
    return out


@app.get("/api/hls-proxy")
async def hls_proxy(url: str, referer: str = ""):
    """Capture a fresh HLS manifest for an embed URL and serve a
    rewritten playlist whose segments point back at our segment proxy."""
    if not url:
        raise HTTPException(status_code=400, detail="Missing 'url' parameter")
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise HTTPException(status_code=400, detail="Invalid URL")

    loop = asyncio.get_event_loop()
    captured = await loop.run_in_executor(
        None, lambda: __import__('api.browser_extractor', fromlist=['capture_hls_manifest']).capture_hls_manifest(url, referer=referer or None)
    )
    if not captured:
        raise HTTPException(status_code=502, detail="Could not capture HLS manifest")

    if isinstance(captured, tuple):
        manifest = captured[0]
        raw = captured[1] if len(captured) > 1 else None
        effective_referer = captured[2] if len(captured) > 2 else None
        captured_cookies = captured[3] if len(captured) > 3 else []
    else:
        manifest, raw, effective_referer, captured_cookies = captured, None, None, []

    # The CDN serves the manifest/segments and requires the Referer to be the
    # EMBED host (e.g. callistanise.com), not the random manifest CDN host.
    embed_referer = effective_referer or url
    embed_parts = _up.urlparse(embed_referer)
    embed_origin = f"{embed_parts.scheme}://{embed_parts.netloc}"

    # Prefer the manifest content captured in-session (avoids a second,
    # TTL-limited fetch). Fall back to a fresh fetch if needed.
    if not raw or '#EXTM3U' not in raw:
        try:
            async with httpx.AsyncClient(follow_redirects=True, verify=False, timeout=30.0) as client:
                resp = await client.get(
                    manifest,
                    headers={
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                      'AppleWebKit/537.36 (KHTML, like Gecko) '
                                      'Chrome/120.0.0.0 Safari/537.36',
                        'Accept-Language': 'en-US,en;q=0.9',
                        'Referer': embed_referer,
                        'Origin': embed_origin,
                        'Accept': '*/*',
                    },
                )
                raw = resp.text
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"Upstream manifest error: {str(e)}")

    if not raw or '#EXTM3U' not in raw:
        raise HTTPException(status_code=502, detail="Captured manifest was empty/expired")

    if captured_cookies:
        sid = _store_session(captured_cookies, embed_referer, embed_origin)
        rewritten = _rewrite_hls_to(
            raw,
            manifest,
            lambda target: (
                f"/api/media-proxy?sid={sid}"
                f"&url={_up.quote(target, safe='')}"
            ),
        )
    else:
        rewritten = _rewrite_hls(raw, manifest, embed_referer)
    return Response(
        content=rewritten,
        media_type=_HLS_SEG_CT,
        headers={'Access-Control-Allow-Origin': '*', 'Cache-Control': 'no-store'},
    )


def _fasel_playlist_url(page, height=0):
    return '/api/faselhd/playlist?' + _up.urlencode({'page': page, 'height': height})


def _fasel_master(page, source, variants):
    targets = {url: _fasel_playlist_url(page, h) for h, url in variants.items()}
    return _rewrite_hls_to(source.text, source.master, targets.__getitem__)


async def _fasel_rendition(url, ref):
    headers = _file_headers(ref, 'https://' + _up.urlsplit(ref).netloc)
    return await _fasel_segment(url, ref, {**headers, 'Accept-Encoding': 'identity'}, playlist=True)


async def _fasel_preload(page, source):
    """Send startup playlists together while this worker has the player open.

    A separate HTTP request can otherwise start another cold browser for
    each playlist. Missing, slow or oversized renditions use the normal URL.
    """
    variants = source.variants()
    cached = {_fasel_playlist_url(page): _fasel_master(page, source, variants)}

    async def load(height):
        try:
            async with asyncio.timeout(3):
                response = await _fasel_rendition(variants[height], source.ref)
                if (response.status_code == 200 and response.media_type == _HLS_SEG_CT
                        and len(response.body) <= 512 * 1024):
                    text = response.body.decode()
                    if '#EXT-X-ENDLIST' in text:
                        cached[_fasel_playlist_url(page, height)] = text
        except (HTTPException, httpx.HTTPError, TimeoutError, ValueError):
            pass

    await asyncio.gather(*(load(h) for h in (480, 720, 1080) if h in variants))
    return cached


@app.get('/api/download/faselhd/episode')
async def faselhd_file(page: str, filename: str = 'video', height: int = 0):
    if not faselhd_si.EPISODE.fullmatch(page) or not 0 <= height <= 8640:
        raise HTTPException(400, 'Invalid FaselHD episode')
    media, headers, cookies, _ = await _file_source(page, page)
    return await download_media(media, filename, headers, cookies, height=height or None)


@app.get('/api/download/faselhd/streamtape')
async def faselhd_streamtape_file(page: str, filename: str = 'video'):
    if not streamtape.EMBED.fullmatch(page):
        raise HTTPException(400, 'Invalid movie player')
    return await _download_source(page, page, filename, 0)


@app.get('/api/download/faselhd/movie')
async def faselhd_movie_file(page: str, filename: str = 'video', height: int = 0):
    if not faselhd_si.WATCH.fullmatch(page) or not 0 <= height <= 8640:
        raise HTTPException(400, 'Invalid FaselHD movie')
    return await _download_source(page, page, filename, height)


@app.get('/api/faselhd/playlist')
async def faselhd_playlist(page: str, height: int = 0):
    """Reopen the listed player locally when a rendition request changes worker."""
    if not faselhd_si.is_player(page) or not 0 <= height <= 8640:
        raise HTTPException(400, 'Invalid FaselHD player page')
    try:
        source = await faselhd_si.playlist(page)
        variants = source.variants()
        if height:
            if height not in variants:
                raise HTTPException(404, 'This quality is no longer available')
            return await _fasel_rendition(variants[height], source.ref)
        text = _fasel_master(page, source, variants)
        return Response(text, media_type=_HLS_SEG_CT, headers={'Cache-Control': 'no-store'})
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, 'FaselHD playlist unavailable') from exc


async def _fasel_segment(url, ref, headers, *, playlist=False):
    """Forward fMP4 init and media fragments without buffering whole 4K segments."""
    if not faselhd_si.PLAYER.fullmatch(ref) or not url.startswith('https://'):
        raise HTTPException(400, 'Invalid FaselHD player page')
    out = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
           'Access-Control-Allow-Origin': '*'}
    async with AsyncExitStack() as stack:
        client = await stack.enter_async_context(httpx.AsyncClient(
            event_hooks={'request': [check_public_request]}, follow_redirects=False, timeout=35))
        response = await stack.enter_async_context(client.stream('GET', url, headers=headers))
        if response.status_code not in (200, 206):
            if response.headers.get('retry-after'):
                out['Retry-After'] = response.headers['retry-after']
            return Response(status_code=response.status_code if response.status_code >= 400 else 502, headers=out)

        chunks = response.aiter_bytes(16384)
        head = await anext(chunks, b'')
        if head.lstrip(b'\xef\xbb\xbf \t\r\n').startswith(b'#EXTM3U'):
            body = bytearray(head)
            async for part in chunks:
                body.extend(part)
                if len(body) > MAX_PLAYLIST:
                    raise HTTPException(502, 'Playlist is too large')
            text = body.decode('utf-8-sig', 'replace')
            return Response(_rewrite_hls(text, url, ref), media_type=_HLS_SEG_CT, headers=out)

        if playlist or (response.status_code == 200 and file_type(head) != 'mp4'):
            return Response(status_code=422, headers=out)
        if response.headers.get('content-range'):
            out['Content-Range'] = response.headers['content-range']
        if response.headers.get('content-length') and not response.headers.get('content-encoding'):
            out['Content-Length'] = response.headers['content-length']
        if len(head) < 16384:
            return Response(head, status_code=response.status_code, media_type='video/mp4', headers=out)

        resources = stack.pop_all()

        async def stream():
            async with resources:
                yield head
                async for block in chunks:
                    yield block

        return StreamingResponse(stream(), status_code=response.status_code, media_type='video/mp4', headers=out)


@app.get("/api/hls-seg")
async def hls_segment(url: str, request: Request, ref: str = ""):
    """Proxy a single HLS variant/segment through our server, injecting the
    Referer required by the embed host's CDN."""
    if not url:
        raise HTTPException(status_code=400, detail="Missing 'url' parameter")
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise HTTPException(status_code=400, detail="Invalid URL")
    hostname = parsed.hostname.lower()
    blocked = ['localhost', '127.0.0.1', '0.0.0.0', '::1', '169.254']
    if any(hostname.startswith(b) for b in blocked) or hostname.endswith('.local'):
        raise HTTPException(status_code=403, detail="Access denied")

    referrer = ref or f"{parsed.scheme}://{parsed.netloc}/"
    ref_parts = urlparse(referrer)
    ref_origin = f"{ref_parts.scheme}://{ref_parts.netloc}"
    try:
        upstream_headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                          'AppleWebKit/537.36 (KHTML, like Gecko) '
                          'Chrome/120.0.0.0 Safari/537.36',
            'Accept-Language': 'en-US,en;q=0.9',
            'Referer': referrer,
            'Origin': ref_origin,
            'Accept': '*/*',
            'Accept-Encoding': 'identity',
        }
        if egydead_ca.is_playlist_host(url):
            # Use the public CDN as a server client. Don't assert a browser origin.
            upstream_headers = {'Accept-Encoding': 'identity'}
        range_header = request.headers.get('Range')
        if range_header:
            upstream_headers['Range'] = range_header
        if faselhd_si.PLAYER.fullmatch(referrer):
            return await _fasel_segment(url, referrer, upstream_headers)
        async with httpx.AsyncClient(follow_redirects=True, event_hooks={'request': [check_public_request]},
                                     timeout=httpx.Timeout(20.0, read=120.0)) as client:
            resp = await client.get(
                url,
                headers=upstream_headers,
            )
            content_type = resp.headers.get('content-type', 'video/mp2t')
            body = resp.content
            if resp.status_code in (200, 206) and body[:200].lstrip(b'\xef\xbb\xbf \t\r\n').startswith(b'#EXTM3U'):
                rewritten = _rewrite_hls(
                    body.decode('utf-8-sig', 'replace'), str(getattr(resp, 'url', url)), referrer)
                return Response(
                    content=rewritten,
                    media_type=_HLS_SEG_CT,
                    headers={
                        'Access-Control-Allow-Origin': '*',
                        'Cache-Control': 'no-store',
                    },
                )
            response_headers = {
                'Access-Control-Allow-Origin': '*',
                'Accept-Ranges': resp.headers.get('accept-ranges', 'bytes'),
                'Cache-Control': 'no-store',
            }
            for source, target in (
                ('content-range', 'Content-Range'),
                ('content-length', 'Content-Length'),
            ):
                if source == 'content-length' and resp.headers.get('content-encoding'):
                    continue
                if resp.headers.get(source):
                    response_headers[target] = resp.headers[source]
            return Response(
                content=body,
                status_code=resp.status_code,
                media_type=content_type,
                headers=response_headers,
            )
    except HTTPException:
        raise
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"Upstream error: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/media-proxy")
async def media_proxy(sid: str, url: str, request: Request):
    """Replay a forwarded user session (cookies/referer) to fetch a gated
    host's media. For HLS manifests, the playlist is rewritten so every
    variant/segment also goes through this proxy with the same session."""
    s = _get_session(sid)
    if not s:
        raise HTTPException(status_code=403, detail="Invalid or expired session")

    from urllib.parse import urlparse as _p
    parsed = _p(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise HTTPException(status_code=400, detail="Invalid URL")
    hostname = parsed.hostname.lower()
    blocked = ['localhost', '127.0.0.1', '0.0.0.0', '::1', '169.254']
    if any(hostname.startswith(b) for b in blocked) or hostname.endswith('.local'):
        raise HTTPException(status_code=403, detail="Access denied")

    target_host = hostname
    cookie_dict = _cookie_dict_for(s['cookies'], target_host)
    referer = s['referer'] or s['host'] or url
    origin = s['host'] or f"{parsed.scheme}://{parsed.netloc}"
    headers = {
        # Some signed CDNs (currently Vidoba's cdnz.quest transport) bind the
        # URL to the browser request fingerprint used during capture.  Keep
        # these values aligned with browser_extractor's Chromium context.
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                      'AppleWebKit/537.36 (KHTML, like Gecko) '
                      'Chrome/120.0.0.0 Safari/537.36',
        'Accept-Language': 'en-US,en;q=0.9',
        'Referer': referer,
        'Origin': origin.rstrip('/'),
        'Accept': '*/*',
        'Accept-Encoding': 'identity',
    }
    range_hdr = request.headers.get('Range')
    if range_hdr:
        headers['Range'] = range_hdr

    try:
        client = httpx.AsyncClient(
            follow_redirects=True, event_hooks={'request': [check_public_request]},
            timeout=httpx.Timeout(20.0, read=120.0),
        )
        req = client.build_request(
            'GET', url, headers=headers, cookies=cookie_dict)
        resp = await client.send(req, stream=True)
        ct = resp.headers.get('content-type', '')
        if 'html' in ct.lower() or 'json' in ct.lower():
            await resp.aclose()
            await client.aclose()
            raise HTTPException(502, 'Invalid media response')
        media_name = parsed.path.lower().rsplit('/', 1)[-1]
        looks_like_hls = (
            'mpegurl' in ct.lower()
            or media_name.endswith(('.m3u8', '.m3u'))
            or media_name == 'master.txt'
            or 'playlist' in media_name
            or 'manifest' in media_name
            or 'urlset' in media_name
        )
        byte_iterator = None
        first_chunk = b''
        collected_hls = None
        if not looks_like_hls and (
                not ct or 'octet-stream' in ct.lower() or ct.lower().startswith('text/')):
            byte_iterator = resp.aiter_bytes(chunk_size=65536)
            try:
                first_chunk = await anext(byte_iterator)
            except StopAsyncIteration:
                first_chunk = b''
            if first_chunk[:200].lstrip().startswith(b'#EXTM3U'):
                looks_like_hls = True
                remainder = b''.join([chunk async for chunk in byte_iterator])
                collected_hls = first_chunk + remainder
        if looks_like_hls:
            try:
                raw_body = collected_hls if collected_hls is not None else await resp.aread()
                body = raw_body.decode('utf-8', 'replace')
            finally:
                await resp.aclose()
                await client.aclose()
            if body and body[:200].lstrip().startswith('#EXTM3U'):
                rewritten = _rewrite_hls_to(
                    body,
                    str(getattr(resp, 'url', url)),
                    lambda u: f"/api/media-proxy?sid={sid}&url={_up.quote(u, safe='')}",
                )
                return Response(
                    content=rewritten,
                    media_type=_HLS_SEG_CT,
                    headers={'Access-Control-Allow-Origin': '*', 'Cache-Control': 'no-store'},
                )
            raise HTTPException(status_code=502, detail="Upstream HLS manifest was invalid")

        response_headers = {
            'Access-Control-Allow-Origin': '*',
            'Accept-Ranges': resp.headers.get('Accept-Ranges', 'bytes'),
            'Cache-Control': 'no-store',
        }
        for header in ('Content-Range', 'Content-Length', 'ETag', 'Last-Modified'):
            value = resp.headers.get(header)
            if header == 'Content-Length' and resp.headers.get('content-encoding'):
                continue
            if value:
                response_headers[header] = value

        async def stream_body():
            try:
                if first_chunk:
                    yield first_chunk
                iterator = byte_iterator or resp.aiter_bytes(chunk_size=65536)
                async for chunk in iterator:
                    yield chunk
            finally:
                await resp.aclose()
                await client.aclose()

        return StreamingResponse(
            stream_body(),
            status_code=resp.status_code,
            media_type=ct or 'application/octet-stream',
            headers=response_headers,
        )
    except httpx.HTTPError as e:
        if 'resp' in locals():
            await resp.aclose()
        if 'client' in locals():
            await client.aclose()
        raise HTTPException(status_code=502, detail=f"Upstream error: {str(e)}")
    except HTTPException:
        raise
    except Exception as e:
        if 'resp' in locals():
            await resp.aclose()
        if 'client' in locals():
            await client.aclose()
        raise HTTPException(status_code=500, detail=str(e))


def _rewrite_hls_to(text: str, manifest_url: str, proxy_for) -> str:
    """Rewrite every URL in an HLS playlist through the given proxy builder."""
    import re as _re
    base = manifest_url
    out = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            # Directives may carry a URI="..." attribute that also needs rewriting
            def _rewrite_uri(m, _base=base):
                return f'URI="{proxy_for(_up.urljoin(_base, m.group(1)))}"'
            out.append(_re.sub(r'URI="([^"]+)"', _rewrite_uri, line))
            continue
        out.append(proxy_for(_up.urljoin(base, stripped)))
    return "\n".join(out) + "\n"


def _rewrite_hls(text: str, manifest_url: str, embed_referer: str) -> str:
    """Rewrite every URL in an HLS playlist to go through /api/hls-seg."""
    return _rewrite_hls_to(
        text, manifest_url,
        lambda u: "/api/hls-seg?url=" + _up.quote(u, safe="")
        + "&ref=" + _up.quote(embed_referer, safe=""),
    )


# ------------------------------------------------------------------ #
#  Image Proxy (for CORS-blocked thumbnails)
# ------------------------------------------------------------------ #

def _poster_type(data):
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'image/webp'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if data[4:12] in (b'ftypavif', b'ftypavis'):
        return 'image/avif'
    return None


@app.get("/api/proxy-image")
async def proxy_image(url: str):
    """Retry a poster that failed to load in the browser. Cache only real images."""
    try:
        source = httpx.URL(url)
        if source.scheme not in ('http', 'https') or not source.host or source.userinfo:
            raise HTTPException(400, 'Invalid image URL')
        headers = {
            'Accept': 'image/avif,image/webp,image/*',
            'Referer': str(source.copy_with(path='/', query=None, fragment=None)),
        }
        async with httpx.AsyncClient(follow_redirects=True, max_redirects=4, timeout=8,
                                     event_hooks={'request': [check_public_request]}) as client:
            async with client.stream('GET', source, headers=headers) as response:
                response.raise_for_status()
                data = bytearray()
                async for chunk in response.aiter_bytes(65536):
                    data.extend(chunk)
                    if len(data) > 4 * 1024 * 1024:
                        raise HTTPException(413, 'Image is too large')
        mime = _poster_type(data)
        if not mime:
            raise HTTPException(502, 'Poster unavailable')
        return Response(bytes(data), media_type=mime, headers={
            'Cache-Control': 'public, max-age=86400, s-maxage=86400',
            'X-Content-Type-Options': 'nosniff',
        })
    except httpx.InvalidURL as exc:
        raise HTTPException(400, 'Invalid image URL') from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, 'Poster unavailable') from exc

# ------------------------------------------------------------------ #
#  Provider HTML for the in-browser adapters
# ------------------------------------------------------------------ #

@app.get("/api/cors-proxy")
async def cors_proxy(url: str):
    """Return public provider markup as inert text for the browser adapters."""
    try:
        async with httpx.AsyncClient(
            follow_redirects=True, max_redirects=4, timeout=8,
            event_hooks={'request': [check_public_request]},
        ) as client:
            async with client.stream('GET', httpx.URL(url), headers={'Accept': 'text/html'}) as response:
                response.raise_for_status()
                if response.headers.get('cf-mitigated') == 'challenge':
                    raise HTTPException(502, 'Provider verification required')
                body = bytearray()
                async for chunk in response.aiter_bytes(65536):
                    body.extend(chunk)
                    if len(body) > 4 * 1024 * 1024:
                        raise HTTPException(413, 'Provider page too large')
        if re.search(rb'<title[^>]*>\s*(?:Just a moment|Attention Required)|id=["\x27]cf-error-details', body, re.I):
            raise HTTPException(502, 'Provider verification required')
        return Response(bytes(body), media_type='text/plain', headers={
            'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, max-age=120',
        })
    except httpx.InvalidURL as exc:
        raise HTTPException(400, 'Invalid provider URL') from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, 'Provider page unavailable') from exc


# ------------------------------------------------------------------ #
#  Health
# ------------------------------------------------------------------ #

@app.get("/api/health")
async def health():
    return {"status": "ok"}
