"""
Video URL resolver for embed players.
Uses yt-dlp as primary resolver with fallbacks.
"""

import asyncio
import re
import time
from html import unescape
from urllib.parse import urljoin, urlsplit
from typing import Optional, Dict, List
from dataclasses import dataclass

import yt_dlp

from .provider_links import log_provider_failure


VIDARA_EMBED = re.compile(r'https://(?:vidara\.so|vidaraa\.cc)/e/[a-zA-Z0-9]{12}/?')


@dataclass
class ResolvedVideo:
    """Result of resolving an embed URL."""
    url: str                    # Direct video URL
    title: Optional[str] = None
    ext: Optional[str] = None   # 'mp4', 'mkv', 'm3u8'
    quality: Optional[str] = None
    filesize: Optional[int] = None
    formats: Optional[List[Dict]] = None  # All available formats
    media_referer: Optional[str] = None
    media_cookies: Optional[List[Dict]] = None
    preloaded_playlists: Optional[Dict[str, str]] = None


def media_extension(url):
    path = urlsplit(url or '').path.lower()
    if path.endswith(('.m3u8', '.m3u', '/master.txt')):
        return 'm3u8'
    extension = path.rsplit('.', 1)[-1]
    return extension if extension in ('mp4', 'webm', 'mkv', 'm4v', 'mov') else None


class VideoResolver:
    """Resolves embed player URLs to direct video URLs."""

    # Resolver results are commonly signed, short-lived URLs.  A small cache
    # absorbs duplicate UI requests without serving an expired stream later.
    CACHE_TTL_SECONDS = 90

    # yt-dlp options for silent extraction
    YDL_OPTS = {
        'quiet': True,
        'no_warnings': True,
        'extract_flat': False,
        'skip_download': True,
        'socket_timeout': 7,
        'retries': 0,
        'extractor_retries': 0,
        'noplaylist': True,
    }

    # Known embed hosts and their extraction methods
    EMBED_HOSTS = {
        'uqload': {'method': 'yt-dlp', 'pattern': r'uqload\.(com|io)'},
        'doodstream': {'method': 'yt-dlp', 'pattern': r'dood'},
        'streamtape': {'method': 'yt-dlp', 'pattern': r'streamtape'},
        'voe': {'method': 'yt-dlp', 'pattern': r'voe\.sx|voeun'},
        'mixdrop': {'method': 'yt-dlp', 'pattern': r'mixdrop'},
        'filemoon': {'method': 'yt-dlp', 'pattern': r'filemoon'},
        'vidoza': {'method': 'yt-dlp', 'pattern': r'vidoza'},
        'upstream': {'method': 'yt-dlp', 'pattern': r'upstream'},
        'streamlare': {'method': 'yt-dlp', 'pattern': r'streamlare'},
    }

    def __init__(self):
        self._cache: Dict[str, tuple[float, ResolvedVideo]] = {}

    async def resolve(self, embed_url: str, cookies: list = None,
                      referer: str = None) -> Optional[ResolvedVideo]:
        """
        Resolve an embed URL to a direct video URL.
        
        Args:
            embed_url: URL from embed player (e.g., https://uqload.com/xyz)
            
        Returns:
            ResolvedVideo with direct URL, or None if resolution failed
        """
        # Cookie/referer-backed resolutions are user-session-specific and must
        # never be shared through the process-wide cache.
        use_cache = not cookies and not referer
        if use_cache and embed_url in self._cache:
            cached_at, cached_result = self._cache[embed_url]
            if time.monotonic() - cached_at < self.CACHE_TTL_SECONDS:
                return cached_result
            self._cache.pop(embed_url, None)

        # Run resolution in thread pool (yt-dlp is blocking)
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None, self._resolve_sync, embed_url, cookies, referer)

        if result and use_cache and not result.media_cookies:
            if len(self._cache) >= 128:
                self._cache.pop(next(iter(self._cache)), None)
            self._cache[embed_url] = (time.monotonic(), result)
        return result

    # Known JS-only hosts — skip yt-dlp, go directly to Playwright
    _JS_ONLY_HOSTS = [
        'govid.live', 'govid.me', 'vidspeed.org', 'vidoba.org',
        'hglink.to', 'dhcplay.com', 'callistanise.com', 'dingtezuni.com', 'playmogo.com',
        'hgcloud.to',
        'miiiixdrop.net', 'fastvid.cam', 'fastved.cam', 'vinovo.to',
        'vipserver.liiivideo.com', 'lulustream.com', 'shaaheid4u.rpmvip.com',
        'doodstream.com', 'mixdrop.ps', 'mixdrop.top', 'vidtube.pro',
        # Watch pages are rendered client-side.
        'shahie4u.co', 'shhahhid4u.com', 'sahid4u.com', 'shahid4u.', 'shahied4u.', 'shahidfuryu.',
    ]

    def _is_js_only(self, url: str) -> bool:
        from urllib.parse import urlparse
        host = urlparse(url).netloc.lower()
        return any(d in host for d in self._JS_ONLY_HOSTS)

    def _resolve_vidara(self, embed_url: str, referer: str = None) -> Optional[ResolvedVideo]:
        """Resolve Vidara embed pages via their JSON stream endpoint."""
        parts = urlsplit(embed_url)
        host = (parts.hostname or '').lower().rstrip('.')
        if host != 'vidara.to' and not host.endswith('.vidara.to') and not VIDARA_EMBED.fullmatch(embed_url):
            return None
        filecode = parts.path.rstrip('/').split('/')[-1]
        if not filecode or filecode in ('e', 'v', 'embed'):
            return None
        try:
            from curl_cffi import requests as cffi_req
            origin = f'{parts.scheme}://{parts.netloc}'
            resp = cffi_req.post(
                f'{origin}/api/stream',
                json={'filecode': filecode, 'device': 'web', 'codecs': {}},
                headers={'Referer': embed_url, 'Origin': origin},
                impersonate='chrome120',
                allow_redirects=False,
                timeout=10,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            stream_url = data.get('streaming_url') or ''
            if not stream_url.startswith(('http://', 'https://')):
                return None
            ext = media_extension(stream_url) or 'm3u8'
            return ResolvedVideo(
                url=stream_url,
                title=data.get('title'),
                ext=ext,
                media_referer=f'{origin}/',
            )
        except Exception:
            return None

    def _resolve_voe(self, embed_url: str, referer: str = None) -> Optional[ResolvedVideo]:
        """Resolve VOE embed pages by following their redirect and decoding the player JSON."""
        import base64
        import json

        parts = urlsplit(embed_url)
        host = (parts.hostname or '').lower().rstrip('.')
        if host != 'voe.sx' and not host.endswith('.voe.sx'):
            return None
        try:
            from curl_cffi import requests as cffi_req
            session = cffi_req.Session(impersonate='chrome120')
            headers = {'Referer': referer} if referer else {}
            r1 = session.get(embed_url, headers=headers, timeout=10, allow_redirects=True)
            if r1.status_code != 200:
                log_provider_failure("Voe player", r1)
                return None
            page_url = r1.url
            page_html = r1.text
            redirect_m = re.search(r"location\.href\s*=\s*['\"](https?://[^'\"]+)['\"]", page_html)
            if redirect_m and redirect_m.group(1) != page_url:
                r2 = session.get(redirect_m.group(1), headers={'Referer': page_url}, timeout=10, allow_redirects=True)
                if r2.status_code != 200:
                    log_provider_failure("Voe redirect", r2)
                else:
                    page_url = r2.url
                    page_html = r2.text
            for raw_script in re.findall(
                r'<script[^>]*type=["\']application/json["\'][^>]*>([\s\S]*?)</script>',
                page_html,
                re.IGNORECASE,
            ):
                try:
                    arr = json.loads(raw_script.strip())
                    if not (isinstance(arr, list) and arr and isinstance(arr[0], str)):
                        continue
                    text = ''.join(
                        chr((ord(c) - 97 + 13) % 26 + 97) if 'a' <= c <= 'z'
                        else chr((ord(c) - 65 + 13) % 26 + 65) if 'A' <= c <= 'Z'
                        else c
                        for c in arr[0]
                    )
                    for junk in ('@$', '^^', '~@', '%?', '*~', '!!', '#&'):
                        text = text.replace(junk, '')
                    text = base64.b64decode(text + '=' * (-len(text) % 4)).decode('utf-8', 'ignore')
                    text = ''.join(chr(ord(c) - 3) for c in text)[::-1]
                    data = json.loads(base64.b64decode(text + '=' * (-len(text) % 4)).decode('utf-8'))
                    if not isinstance(data, dict):
                        continue
                    mp4_url = data.get('direct_access_url') or ''
                    hls_url = data.get('source') or ''
                    if mp4_url.startswith(('http://', 'https://')):
                        return ResolvedVideo(
                            url=mp4_url,
                            title=data.get('title'),
                            ext='mp4',
                            media_referer=page_url,
                        )
                    if hls_url.startswith(('http://', 'https://')):
                        return ResolvedVideo(
                            url=hls_url,
                            title=data.get('title'),
                            ext='m3u8',
                            media_referer=page_url,
                        )
                except Exception:
                    continue
        except Exception as error:
            log_provider_failure("Voe player", error=error)
            return None
        return None

    def _resolve_sync(self, embed_url: str, cookies: list = None,
                      referer: str = None) -> Optional[ResolvedVideo]:
        """Synchronous resolution using direct host extractors, then yt-dlp."""
        direct_ext = media_extension(embed_url)
        if direct_ext:
            return ResolvedVideo(url=embed_url, ext=direct_ext, media_referer=referer)
        for direct_fn in (self._resolve_vidara, self._resolve_voe):
            resolved = direct_fn(embed_url, referer=referer)
            if resolved:
                return resolved
        deadline = time.monotonic() + 27
        # Skip yt-dlp for known JS-only hosts — go directly to fallback
        if self._is_js_only(embed_url):
            return self._fallback_resolve(embed_url, cookies=cookies, referer=referer, deadline=deadline)

        try:
            options = dict(self.YDL_OPTS)
            if referer:
                options['http_headers'] = {'Referer': referer}
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(embed_url, download=False)
                
                if not info:
                    return self._fallback_resolve(embed_url, cookies=cookies, referer=referer, deadline=deadline)

                # Get best format
                formats = [f for f in info.get('formats') or [] if f.get('url')]
                best = self._select_best_format(formats)
                
                selected = best or info
                target = selected.get('url')
                if not target:
                    return self._fallback_resolve(embed_url, cookies=cookies, referer=referer, deadline=deadline)
                is_hls = 'm3u8' in (selected.get('protocol') or '') or media_extension(target) == 'm3u8'
                return ResolvedVideo(
                    url=target,
                    media_referer=embed_url if is_hls else None,
                    title=info.get('title'),
                    ext='m3u8' if is_hls else selected.get('ext') or media_extension(target) or 'mp4',
                    quality=self._get_quality_label(best) if best else None,
                    filesize=best.get('filesize') if best else None,
                    formats=[{'url': f['url'], 'ext': f.get('ext'), 
                              'quality': f.get('format_note', '')}
                             for f in formats if f.get('url')]
                )
        except Exception as e:
            print(f"[VideoResolver] yt-dlp failed: {e}")
            # Try fallback methods
            return self._fallback_resolve(
                embed_url, cookies=cookies, referer=referer, deadline=deadline)

    def _select_best_format(self, formats: List[Dict]) -> Optional[Dict]:
        """Select best quality format with video + audio."""
        # Prefer formats with both video and audio
        combined = [f for f in formats 
                    if f.get('vcodec') != 'none' and f.get('acodec') != 'none']
        if combined:
            return max(combined, key=lambda f: f.get('height', 0) or 0)
        
        # Fallback to any video format
        video = [f for f in formats if f.get('vcodec') != 'none']
        if video:
            return max(video, key=lambda f: f.get('height', 0) or 0)
        
        return formats[0] if formats else None

    def _get_quality_label(self, fmt: Dict) -> str:
        """Get human-readable quality label."""
        height = fmt.get('height') or 0
        if height >= 2160: return '4K'
        if height >= 1080: return '1080p'
        if height >= 720: return '720p'
        if height >= 480: return '480p'
        if height >= 360: return '360p'
        return fmt.get('format_note', 'Unknown')

    def _fallback_resolve(self, url: str, _depth: int = 0, cookies: list = None,
                          referer: str = None, deadline=None) -> Optional[ResolvedVideo]:
        """Try static player markup and then the rendered page, within one budget."""
        import requests
        deadline = deadline or time.monotonic() + 25
        if _depth > 2 or deadline <= time.monotonic():
            return None
        if not self._is_js_only(url):
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                              'AppleWebKit/537.36 (KHTML, like Gecko) '
                              'Chrome/120.0.0.0 Safari/537.36',
            }
            if referer:
                headers['Referer'] = referer
            try:
                with requests.get(url, headers=headers, stream=True,
                                  timeout=min(6, max(.1, deadline - time.monotonic()))) as r:
                    if r.status_code in (401, 403, 404, 410, 429):
                        return None
                    r.raise_for_status()
                    ct = r.headers.get('content-type', '').lower()
                    if 'mpegurl' in ct or ct.startswith('video/'):
                        ext = 'm3u8' if 'mpegurl' in ct else media_extension(r.url) or 'mp4'
                        return ResolvedVideo(url=r.url, ext=ext, media_referer=referer or url)
                    body = bytearray()
                    for block in r.iter_content(65536):
                        body.extend(block)
                        if len(body) >= 2 * 1024 * 1024 or time.monotonic() >= deadline:
                            break
                    markup = body.decode('utf-8', errors='replace')
                    if markup.lstrip().startswith('#EXTM3U'):
                        return ResolvedVideo(url=r.url, ext='m3u8', media_referer=referer or url)
                    found = self._scrape_html_for_video(
                        markup, r.url, _depth, cookies=cookies, referer=referer, deadline=deadline)
                    if found:
                        return found
            except requests.RequestException:
                return None
        remaining_ms = int((deadline - time.monotonic()) * 1000)
        if remaining_ms < 1000:
            return None
        return self._browser_resolve(url, referer, cookies, timeout_ms=min(16000, remaining_ms))

    def _browser_resolve(self, url: str, referer: str = None, cookies: list = None,
                         timeout_ms: int = 16000) -> Optional[ResolvedVideo]:
        from .browser_extractor import capture_hls_manifest
        capture = capture_hls_manifest(url, referer=referer, cookies=cookies, timeout_ms=timeout_ms)
        if not capture:
            return None
        video_url, playlist, origin, jar = capture
        ext = 'm3u8' if playlist else media_extension(video_url) or 'mp4'
        return ResolvedVideo(url=video_url, ext=ext, media_referer=origin, media_cookies=jar)

    def _scrape_html_for_video(self, html: str, page_url: str, _depth: int = 0,
                               cookies: list = None,
                               referer: str = None, deadline=None) -> Optional[ResolvedVideo]:
        """Try many patterns to extract a video URL from HTML."""
        import re as _re

        def _check_url(candidate):
            if not candidate:
                return None
            raw = unescape(candidate.strip().strip('"').strip("'").replace(r'\/', '/'))
            url = urljoin(page_url, raw)
            parsed = urlsplit(url)
            if parsed.scheme not in ('https', 'http') or not parsed.hostname:
                return None
            extension = media_extension(url)
            if not extension and ('urlset' in parsed.path or '/manifest' in parsed.path):
                extension = 'm3u8'
            if extension:
                return ResolvedVideo(url=url, ext=extension, media_referer=page_url)
            return None

        # ── Pattern 1: <source> tags ──────────────────────────────
        for src_tag in _re.finditer(
            r'<source\s+[^>]*src=["\']([^"\']+)["\']',
            html, _re.IGNORECASE
        ):
            result = _check_url(src_tag.group(1))
            if result:
                return result

        # ── Pattern 2: <video> tag with src ───────────────────────
        for vid in _re.finditer(
            r'<video[^>]*src=["\']([^"\']+)["\']',
            html, _re.IGNORECASE
        ):
            result = _check_url(vid.group(1))
            if result:
                return result

        # ── Pattern 3: <a href="...mp4" download> ─────────────────
        for a_tag in _re.finditer(
            r'href=["\']([^"\']+\.(?:mp4|mkv|m3u8|webm))["\'][^>]*download',
            html, _re.IGNORECASE
        ):
            result = _check_url(a_tag.group(1))
            if result:
                return result

        # ── Pattern 4: any <a href="...mp4"> ──────────────────────
        for a_tag in _re.finditer(
            r'href=["\']([^"\']+\.(?:mp4|mkv|m3u8|webm))["\']',
            html, _re.IGNORECASE
        ):
            result = _check_url(a_tag.group(1))
            if result:
                return result

        # ── Pattern 5: JS variables (file, src, url, source, video) ──
        for var_name in ['file', 'src', 'url', 'source', 'video', 'link', 'mp4', 'u']:
            # "var_name": "value" or 'var_name': 'value'
            for m in _re.finditer(
                rf'''["']{var_name}["']\s*(?::|=)\s*["']([^"']+)["']''',
                html
            ):
                result = _check_url(m.group(1))
                if result:
                    return result

        # ── Pattern 6: JS sources array ───────────────────────────
        # sources: [{file: "..."}, ...] or playlist: [{file: "..."}, ...]
        for array_var in ['sources', 'playlist', 'files']:
            for m in _re.finditer(
                rf'''["']{array_var}["']\s*:\s*\[([\s\S]*?)\]''',
                html
            ):
                for file_m in _re.finditer(
                    r'''["']file["']\s*:\s*["']([^"']+)["']''',
                    m.group(1)
                ):
                    result = _check_url(file_m.group(1))
                    if result:
                        return result

        # ── Pattern 7: data-src ───────────────────────────────────
        for ds in _re.finditer(
            r'data-src=["\']([^"\']+\.(?:mp4|m3u8|mkv))["\']',
            html, _re.IGNORECASE
        ):
            result = _check_url(ds.group(1))
            if result:
                return result

        # ── Pattern 8: data-video / data-file / data-url ──────────
        for attr in ['data-video', 'data-file', 'data-url', 'data-href']:
            for m in _re.finditer(
                rf'{attr}=["\']([^"\']+\.(?:mp4|m3u8|mkv))["\']',
                html, _re.IGNORECASE
            ):
                result = _check_url(m.group(1))
                if result:
                    return result

        # ── Pattern 9: direct URL in plain text (unquoted .mp4 URLs) ──
        for m in _re.finditer(
            r'(https?://[^\s"\'<>]+\.(?:mp4|m3u8|mkv)[^\s"\'<>]*)',
            html
        ):
            result = _check_url(m.group(1))
            if result:
                return result

        # ── Pattern 10: base64-encoded video URLs in JS ───────────
        # Some sites encode URLs like window.atob("base64...")
        for m in _re.finditer(
            r'(?:atob|b64_decode)\s*\(\s*["\']([A-Za-z0-9+/=]{20,})["\']',
            html
        ):
            try:
                import base64
                decoded = base64.b64decode(m.group(1)).decode('utf-8')
                result = _check_url(decoded)
                if result:
                    return result
            except Exception:
                pass

        # ── Pattern 11: hex-encoded strings (like \x68\x74\x74\x70) ──
        for m in _re.finditer(
            r'(?:\\x[0-9a-fA-F]{2}){10,}',
            html
        ):
            try:
                decoded = m.group(0).encode('utf-8').decode('unicode_escape')
                result = _check_url(decoded)
                if result:
                    return result
            except Exception:
                pass

        # ── Pattern 12: iframe src — recurse ──────────────────────
        for m in _re.finditer(
            r'<iframe[^>]*src=["\'](https?://[^"\']+)["\']',
            html, _re.IGNORECASE
        ):
            iframe_url = urljoin(page_url, unescape(m.group(1)))
            if iframe_url != page_url and not iframe_url.startswith('javascript'):
                result = self._fallback_resolve(
                    iframe_url, _depth + 1, cookies=cookies,
                    referer=page_url, deadline=deadline)
                if result:
                    return result

        # ── Pattern 13: embed tag src ─────────────────────────────
        for m in _re.finditer(
            r'<embed[^>]*src=["\']([^"\']+)["\']',
            html, _re.IGNORECASE
        ):
            result = _check_url(m.group(1))
            if result:
                return result

        # ── Pattern 14: JW Player-style setup ─────────────────────
        for m in _re.finditer(
            r'setup\s*\(\s*\{([\s\S]*?)\}\s*\)',
            html
        ):
            for fm in _re.finditer(
                r'''["']file["']\s*:\s*["']([^"']+)["']''',
                m.group(1)
            ):
                result = _check_url(fm.group(1))
                if result:
                    return result

        return None
