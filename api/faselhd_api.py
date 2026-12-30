import html as html_mod
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, quote, quote_plus, unquote, urlsplit

import requests
from bs4 import BeautifulSoup

from . import faselhd_archive, faselhd_si
from .provider_links import EPISODE_SUFFIX, SEASON_NAMES, SEASON_SUFFIX, TITLE_PREFIX, download_links, web_link
from .release_quality import camera_badge

WP_API = 'https://faselhd.rip/wp-json/wp/v2'
AJAX_URL = 'https://faselhd.rip/wp-content/themes/timemovies/ajax.php'
SITE_URL = 'https://faselhd.rip'
CATALOG_URL = 'https://faselhd.online'
CATALOG_POST_ID = 1_000_000_000
CATALOG_EPISODE_ID = 2_000_000_000

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': SITE_URL,
}

def safe_get(url, *, session=None, **kwargs):
    kwargs.setdefault('headers', HEADERS)
    kwargs.setdefault('timeout', 15)
    return (session or requests).get(url, **kwargs)

def safe_post(url, data, *, session=None, **kwargs):
    kwargs.setdefault('headers', HEADERS)
    kwargs.setdefault('timeout', 15)
    return (session or requests).post(url, data=data, **kwargs)

def decode_title(slug):
    try:
        return unquote(slug).replace('-', ' ')
    except:
        return slug.replace('-', ' ')

def detect_type(title, slug, categories):
    title_lower = title.lower()
    slug_lower = slug.lower()
    cat_names = [c.get('name', '') for c in categories] if categories else []

    is_episode = any(x in title_lower or x in slug_lower
                     for x in ['الحلقة', 'episode', ' الموسم '])
    is_movie = any(x in title_lower or x in slug_lower
                   for x in ['فيلم', 'movie', 'film'])
    is_series = any(x in title_lower or x in slug_lower
                    for x in ['مسلسل', 'series'])

    for c in cat_names:
        if 'فيلم' in c or 'movie' in c.lower():
            return 'movie' if not is_episode else 'episode'
        if 'مسلسل' in c or 'series' in c.lower():
            return 'series' if not is_episode else 'episode'

    if is_episode:
        return 'episode'
    if is_movie:
        return 'movie'
    if is_series:
        return 'series'
    return 'movie'

class _LegacyFaselhdAPI:
    def search(self, query, page=1):
        url = f'{WP_API}/posts?search={quote_plus(query)}&page={page}&per_page=20&_embed=1'
        r = safe_get(url, timeout=10)
        r.raise_for_status()
        posts = r.json()
        if not isinstance(posts, list):
            raise ValueError('Invalid FaselHD search response')

        results = []
        for p in posts:
            title = p.get('title', {}).get('rendered', '')
            slug = p.get('slug', '')
            post_id = p.get('id')
            link = p.get('link', '')
            excerpt = p.get('excerpt', {}).get('rendered', '')

            categories = []
            terms = p.get('_embedded', {}).get('wp:term', [])
            for term_group in terms:
                for term in term_group:
                    categories.append({'id': term.get('id'), 'name': term.get('name')})

            thumb = None
            media = p.get('_embedded', {}).get('wp:featuredmedia', [])
            if media:
                thumb = media[0].get('source_url') or (media[0].get('media_details', {}) or {}).get('sizes', {}).get('medium', {}).get('source_url')

            item_type = detect_type(title, slug, categories)

            results.append({
                'id': post_id,
                'name': title,
                'url': link,
                'slug': slug,
                'type': item_type,
                'thumbnail': thumb,
                'excerpt': excerpt,
                'categories': categories,
                'source': 'faselhd',
            })

        return results

    def get_categories(self):
        url = f'{WP_API}/categories?per_page=50&hide_empty=1'
        try:
            r = safe_get(url)
            cats = r.json()
        except:
            return []

        results = []
        for c in cats:
            results.append({
                'id': c.get('id'),
                'name': c.get('name'),
                'slug': c.get('slug'),
                'count': c.get('count'),
                'parent': c.get('parent', 0),
            })
        return results

    def get_category_posts(self, cat_id, page=1):
        url = f'{WP_API}/posts?categories={cat_id}&page={page}&per_page=20&_embed=1'
        try:
            r = safe_get(url)
            posts = r.json()
        except:
            return []

        results = []
        for p in posts:
            title = p.get('title', {}).get('rendered', '')
            slug = p.get('slug', '')
            thumb = None
            media = p.get('_embedded', {}).get('wp:featuredmedia', [])
            if media:
                thumb = media[0].get('source_url')

            results.append({
                'id': p.get('id'),
                'name': title,
                'url': p.get('link'),
                'slug': slug,
                'thumbnail': thumb,
                'source': 'faselhd',
            })

        return results

    def get_post_detail(self, post_id):
        url = f'{WP_API}/posts/{post_id}?_embed=1'
        r = safe_get(url, timeout=8)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        p = r.json()
        if not isinstance(p, dict) or not p.get('id'):
            raise ValueError('Unexpected FaselHD legacy title response')

        title = p.get('title', {}).get('rendered', '')
        slug = p.get('slug', '')
        content = p.get('content', {}).get('rendered', '')
        link = p.get('link', '')

        categories = []
        terms = p.get('_embedded', {}).get('wp:term', [])
        for term_group in terms:
            for term in term_group:
                categories.append({'id': term.get('id'), 'name': term.get('name')})

        thumb = None
        media = p.get('_embedded', {}).get('wp:featuredmedia', [])
        if media:
            thumb = media[0].get('source_url') or (media[0].get('media_details', {}) or {}).get('sizes', {}).get('medium', {}).get('source_url')

        item_type = detect_type(title, slug, categories)

        downloads = download_links(content, link or SITE_URL)
        servers = self._get_servers(post_id, link, downloads)

        return {
            'id': post_id,
            'title': title,
            'slug': slug,
            'content': content,
            'thumbnail': thumb,
            'type': item_type,
            'categories': categories,
            'servers': servers,
            'downloads': list({d['url']: d for d in downloads}.values()),
            'url': link,
        }

    def _get_servers(self, post_id, page_url=None, downloads=None):
        """Get embed servers for a FaselHD post.

        The theme loads servers via AJAX using a POST_ID that differs from
        the WordPress post ID. We first fetch the page to extract the real
        POST_ID, then call ajax.php. Falls back to extracting embed URLs
        directly from the page HTML, and finally to the govid download page.
        """
        # Step 1: fetch the post page to extract the real POST_ID
        real_post_id = str(post_id)
        govid_dl_url = None
        page_html = None

        if page_url:
            try:
                r = safe_get(page_url)
                page_html = r.content.decode('utf-8', errors='replace')

                if downloads is not None:
                    downloads.extend(download_links(page_html, page_url))
                pid_match = re.search(r'var\s+POST_ID\s*=\s*(\d+)', page_html)
                if pid_match:
                    real_post_id = pid_match.group(1)

                govid_match = re.search(r'href="(https?://govid\.\w+/d/\d+/)"', page_html)
                if govid_match:
                    govid_dl_url = govid_match.group(1)
            except Exception:
                pass

        servers = []
        seen_urls = set()

        # Step 2: Try AJAX to get server iframes.
        # Ponytail: parallelize (worst-case ~15 s wall vs 225 s sequential).
        # Keep index==0 miss non-fatal (site still probes higher indices on
        # rare pages), but otherwise fail fast on the first hard error.
        def _ajax(idx):
            try:
                r = safe_post(AJAX_URL, {'post_id': real_post_id, 'server': str(idx)}, timeout=6)
                d = r.json()
                if not d.get('success'):
                    return idx, None
                srcs = re.findall(r'src=["\']([^"\']+)["\']', d.get('iframe', ''))
                return idx, (web_link(srcs[0], page_url or SITE_URL) if srcs else None)
            except Exception:
                return idx, None

        with ThreadPoolExecutor(max_workers=6) as ex:
            for idx, src in sorted(ex.map(_ajax, range(12))):
                if src and src not in seen_urls:
                    seen_urls.add(src)
                    servers.append({
                        'index': idx,
                        'name': f'Server {idx + 1}',
                        'embed_url': src,
                        'post_id': int(real_post_id),
                    })

        # Step 3: Fallback — extract embed URLs directly from page HTML
        if not servers and page_html:
            for src in re.findall(
                r'<iframe[^>]+src=["\'](https?://[^"\']+)["\']',
                page_html, re.IGNORECASE
            ):
                if 'govid' not in src and 'faselhd' not in src and src not in seen_urls:
                    seen_urls.add(src)
                    servers.append({
                        'index': len(servers),
                        'name': f'Server {len(servers) + 1}',
                        'embed_url': src,
                        'post_id': int(real_post_id),
                    })
            if not servers:
                video_hosts = [
                    'uqload', 'dood', 'streamtape', 'voe', 'mixdrop', 'filemoon',
                    'vidoza', 'upstream', 'streamlare', 'miiiixdrop', 'playmogo',
                    'fastvid', 'vinovo', 'hglink', 'callistanise', 'dhcplay',
                    'lulustream', 'vidspeed', 'vidoba', 'fastved',
                ]
                for host in video_hosts:
                    for m in re.finditer(
                        rf'''href=["'](https?://[^"']*{re.escape(host)}[^"']+)["']''',
                        page_html, re.IGNORECASE
                    ):
                        url = m.group(1)
                        if url not in seen_urls:
                            seen_urls.add(url)
                            servers.append({
                                'index': len(servers),
                                'name': f'Server {len(servers) + 1} ({host})',
                                'embed_url': url,
                                'post_id': int(real_post_id),
                            })
                            break

        # Step 4: Always add the govid download page as a server fallback
        if govid_dl_url and govid_dl_url not in seen_urls:
            name = f'Server {len(servers) + 1}'
            servers.append({
                'index': len(servers),
                'name': f'{name} (Download)',
                'embed_url': govid_dl_url,
                'post_id': int(real_post_id),
            })

        # Step 5: Fallback — extract any direct .mp4/.m3u8 URLs from page HTML
        if not servers and page_html:
            for m in re.finditer(
                r'(https?://[^\s"\'<>]+\.(?:mp4|m3u8|mkv)[^\s"\'<>]*)',
                page_html
            ):
                url = m.group(1)
                if 'faselhd' not in url:
                    servers.append({
                        'index': len(servers),
                        'name': f'Server {len(servers) + 1} (Direct)',
                        'embed_url': url,
                        'post_id': int(real_post_id),
                    })
                    break  # Just take the first direct URL

        return servers

    def resolve_govid_embed(self, embed_url, post_id):
        """Resolve a govid watch/download URL to playable media.

        ``/play/`` is a wrapper around ``/e/{id}/``.  The latter keeps the
        HLS URL as a hex-encoded JavaScript string, so looking only for clear
        ``.m3u8`` text leaves every FaselHD watch server unresolved.
        """
        try:
            host = urlsplit(embed_url).hostname or ''
            if host != 'govid.live' and not host.endswith('.govid.live'):
                return None
            pages = []
            media_id = str(post_id) if post_id else None

            r = safe_get(
                embed_url,
                headers={**HEADERS, 'Referer': 'https://faselhd.rip/'},
                timeout=10,
            )
            if r is not None and r.ok:
                pages.append(r.text)

                # Wrapper pages expose the canonical player URL.  This also
                # recovers the media id when /resolve is called without one.
                player_match = re.search(
                    r'https?://(?:www\.)?govid\.live/e/(\d+)/[^"\'<>\s]*',
                    r.text,
                    re.IGNORECASE,
                )
                if player_match:
                    media_id = player_match.group(1)

            if not media_id:
                id_match = re.search(r'govid\.live/(?:d|e)/(\d+)', embed_url, re.IGNORECASE)
                if id_match:
                    media_id = id_match.group(1)

            # Fetch the canonical player even for /d/ links: it is immediately
            # playable, while the download endpoint may need time to prepare.
            if media_id:
                player_url = f'https://govid.live/e/{media_id}/'
                if not embed_url.startswith(player_url):
                    player = safe_get(
                        player_url,
                        headers={**HEADERS, 'Referer': embed_url},
                        timeout=10,
                    )
                    if player is not None and player.ok:
                        pages.append(player.text)

            for page_html in pages:
                normalized = html_mod.unescape(page_html).replace(r'\/', '/')

                for m in re.finditer(
                    r'(https?://[^\s"\'<>]+\.(?:m3u8|mp4)(?:\?[^\s"\'<>]*)?)',
                    normalized,
                    re.IGNORECASE,
                ):
                    url = m.group(1)
                    return {'url': url, 'type': 'hls' if '.m3u8' in url.lower() else 'mp4'}

                # Current govid player: const Mohix = "<hex encoded URL>".
                # Accept variable renames but only return decoded HTTP media.
                for encoded in re.findall(
                    r'(?:const|let|var)\s+\w+\s*=\s*["\']([0-9a-fA-F]{40,})["\']',
                    normalized,
                ):
                    try:
                        url = bytes.fromhex(encoded).decode('utf-8')
                    except (ValueError, UnicodeDecodeError):
                        continue
                    if url.startswith(('http://', 'https://')) and re.search(r'\.(?:m3u8|mp4)(?:\?|$)', url, re.I):
                        return {'url': url, 'type': 'hls' if '.m3u8' in url.lower() else 'mp4'}

            # Fallback: return the embed URL for browser-based resolution
            return {'url': embed_url, 'type': 'embed'}
        except Exception:
            return {'url': embed_url, 'type': 'embed'}

    def resolve_embed(self, embed_url):
        try:
            with __import__('yt_dlp').YoutubeDL({
                'quiet': True,
                'no_warnings': True,
                'extract_flat': False,
                'skip_download': True,
                'nocheckcertificate': True,
            }) as ydl:
                info = ydl.extract_info(embed_url, download=False)
                if not info:
                    return None

                formats = info.get('formats', [])
                best = None
                combined = [f for f in formats if f.get('vcodec') != 'none' and f.get('acodec') != 'none']
                if combined:
                    best = max(combined, key=lambda f: f.get('height', 0) or 0)
                if not best:
                    video = [f for f in formats if f.get('vcodec') != 'none']
                    if video:
                        best = max(video, key=lambda f: f.get('height', 0) or 0)
                if not best and formats:
                    best = formats[0]

                return {
                    'url': best.get('url') if best else info.get('url'),
                    'title': info.get('title'),
                    'ext': info.get('ext', 'mp4'),
                    'quality': f"{best.get('height', 0)}p" if best and best.get('height') else None,
                    'filesize': best.get('filesize') if best else None,
                    'formats': [{'url': f.get('url'), 'ext': f.get('ext'),
                                 'quality': f.get('format_note', '')}
                                for f in formats if f.get('url')] if formats else None,
                }
        except Exception as e:
            pass

        # Fallback: VideoResolver (yt-dlp → streamlink → HTML scrape → browser)
        try:
            from .video_resolver import VideoResolver
            resolved = VideoResolver()._resolve_sync(embed_url)
            if resolved:
                return {
                    'url': resolved.url,
                    'title': resolved.title,
                    'ext': resolved.ext,
                    'quality': resolved.quality,
                    'filesize': resolved.filesize,
                }
        except Exception:
            pass
        return None

    def get_series_structure(self, series_slug):
        series_slug_clean = series_slug.replace('-%d8%a7%d9%84%d9%85%d9%88%d8%b3%d9%85', '')
        series_slug_clean = re.sub(r'%d8%a7%d9%84%d8%ad%d9%84%d9%82%d8%a9-\d+.*', '', series_slug_clean)
        series_slug_clean = re.sub(r'-\d{4}.*', '', series_slug_clean)
        series_slug_clean = series_slug_clean.rstrip('-')

        search_query = series_slug.replace('-', ' ').replace('+', ' ')
        from urllib.parse import quote
        search_query_encoded = quote(search_query, safe='')

        search_url = f'{WP_API}/posts?search={search_query_encoded}&per_page=100&_embed=1'
        try:
            r = safe_get(search_url)
            all_posts = r.json()
        except:
            return None

        if not all_posts or isinstance(all_posts, dict):
            return None

        title = all_posts[0].get('title', {}).get('rendered', '')
        thumb = None
        media = all_posts[0].get('_embedded', {}).get('wp:featuredmedia', [])
        if media:
            thumb = media[0].get('source_url')

        episodes = []
        for p in all_posts:
            post_title = p.get('title', {}).get('rendered', '')
            post_slug = p.get('slug', '')
            link = p.get('link', '')
            pid = p.get('id')

            season_num = 1
            ep_num = 0

            season_match = re.search(r'%d8%a7%d9%84%d9%85%d9%88%d8%b3%d9%85-%d8%a7%d9%84(%d8%a7%d9%88%d9%84|%d8%ab%d8%a7%d9%86%d9%8a|%d8%ab%d8%a7%d9%84%d8%ab)', post_slug)
            if not season_match:
                season_match = re.search(r'mawsim-(\d+)', post_slug, re.I)
            if not season_match:
                season_match = re.search(r' season[-\s]*(\d+)', post_slug, re.I)

            if season_match:
                season_text = season_match.group(1)
                season_map = {
                    '%d8%a7%d9%84%d8%a7%d9%88%d9%84': 1,
                    '%d8%ab%d8%a7%d9%86%d9%8a': 2,
                    '%d8%ab%d8%a7%d9%84%d8%ab': 3,
                }
                season_num = season_map.get(season_text, int(season_text) if season_text.isdigit() else 1)

            ep_match = re.search(r'%d8%a7%d9%84%d8%ad%d9%84%d9%82%d8%a9-(\d+)', post_slug)
            if ep_match:
                ep_num = int(ep_match.group(1))

            episodes.append({
                'id': pid,
                'title': post_title,
                'url': link,
                'season': season_num,
                'episode': ep_num,
            })

        episodes.sort(key=lambda x: (x['season'], x['episode']))

        seasons = {}
        for ep in episodes:
            s = ep['season']
            if s not in seasons:
                seasons[s] = []
            seasons[s].append({
                'episode': ep['episode'],
                'title': ep['title'],
                'url': ep['url'],
                'id': ep['id'],
            })

        result = {
            'title': title,
            'thumbnail': thumb,
            'seasons': [],
        }
        for s_num in sorted(seasons.keys()):
            result['seasons'].append({
                'season_number': s_num,
                'episodes': seasons[s_num],
            })

        return result

    def extract_series_info(self, title, slug):
        series_name = title
        ep_num = None
        season_num = 1

        ep_match = re.search(r'%d8%a7%d9%84%d8%ad%d9%84%d9%82%d8%a9-(\d+)', slug)
        if ep_match:
            ep_num = int(ep_match.group(1))
            series_name = re.sub(r'\s*%d8%a7%d9%84%d8%ad%d9%84%d9%82%d8%a9-\d+.*', '', slug)

        season_match = re.search(r'%d8%a7%d9%84%d9%85%d9%88%d8%b3%d9%85-%d8%a7%d9%84(%d8%a7%d9%88%d9%84|%d8%ab%d8%a7%d9%86%d9%8a|%d8%ab%d8%a7%d9%84%d8%ab)', slug)
        if season_match:
            season_text = season_match.group(1)
            season_map = {
                '%d8%a7%d9%84%d8%a7%d9%88%d9%84': 1,
                '%d8%ab%d8%a7%d9%86%d9%8a': 2,
                '%d8%ab%d8%a7%d9%84%d8%ab': 3,
            }
            season_num = season_map.get(season_text, 1)
            series_name = re.sub(r'-%d8%a7%d9%84%d9%85%d9%88%d8%b3%d9%85-%d8%a7%d9%84\w+.*', '', slug)

        return series_name, season_num, ep_num

    def get_trending(self):
        try:
            r = safe_get(SITE_URL)
            html = r.text
        except:
            return []

        results = []
        cards = re.findall(r'<div[^>]*class="[^"]*hero-card[^"]*"[^>]*>(.*?)</div>\s*</div>', html, re.DOTALL)

        if not cards:
            links = re.findall(r'<a[^>]*href="(https?://faselhd\.rip/[^"]+)"[^>]*class="[^"]*show-card[^"]*"[^>]*>', html)
            seen = set()
            for link in links:
                if link not in seen:
                    seen.add(link)
                    slug = link.rstrip('/').split('/')[-1]
                    results.append({
                        'name': slug.replace('-', ' ').title(),
                        'url': link,
                        'slug': slug,
                        'source': 'faselhd',
                    })
            return results[:20]

        for card in cards:
            title_m = re.search(r'card-title[^>]*>([^<]+)', card)
            link_m = re.search(r'href="([^"]+)"', card)
            if title_m and link_m:
                slug = link_m.group(1).rstrip('/').split('/')[-1]
                results.append({
                    'name': html_mod.unescape(title_m.group(1).strip()),
                    'url': link_m.group(1),
                    'slug': slug,
                    'source': 'faselhd',
                })

        return results[:20]


def _catalog_url(raw, page_url=CATALOG_URL):
    url = web_link(raw, page_url)
    parts = urlsplit(url)
    if parts.scheme == 'https' and parts.netloc == urlsplit(CATALOG_URL).netloc:
        return url
    return ''


def _single_slug(raw):
    slug = unquote(raw).strip()
    if (not slug or slug in ('.', '..') or any(c in slug for c in '/\\?#%')
            or any(ord(c) < 32 or ord(c) == 127 for c in slug)):
        return ''
    return slug


def _catalog_post_id(slug):
    match = re.search(r'-(\d+)(?:-مترجم(?:ة)?|-مدبلج(?:ة)?)?$', unquote(slug))
    return CATALOG_POST_ID + int(match.group(1)) if match else None


def _meta(soup, property_name):
    tag = soup.find('meta', property=property_name)
    return tag.get('content', '').strip() if tag else ''


def _release_year(soup):
    for field in soup.select('.video-attr'):
        label, value = field.select_one('.attr'), field.select_one('.text')
        if label and value and label.get_text(strip=True) == 'تاريخ الإصدار':
            year = value.get_text(strip=True)
            if re.fullmatch(r'(?:19|20)\d{2}', year):
                return year
    return ''


def _movie_title(title, year):
    match = re.fullmatch(r'فيلم (.+?) ((?:19|20)\d{2}) مترجم(?: اون لاين)?', title)
    if match and match[2] == year:
        return match[1]


def title_identity(detail):
    """Only match public, subtitled listings with an explicit release year."""
    year = detail.get('year')
    kind = detail.get('type')
    if (not year or kind not in ('movie', 'episode') or not _catalog_url(detail.get('url'))
            or detail.get('server_status') not in ('available', 'partial')):
        return None
    title = ' '.join(detail.get('title', '').split())
    if kind == 'episode':
        match = re.fullmatch(r'مسلسل (.+?) مترجم [—–-] الموسم (\d{1,4}) الحلقة (\d{1,5})', title)
        if not match:
            return None
        name, season, episode = match.groups()
        slug = unquote(urlsplit(detail['url']).path)
        if f'-الموسم-{season}-الحلقة-{episode}-' not in slug:
            return None
        return name, year, int(season), int(episode)
    movie = _movie_title(title, year)
    if movie:
        return movie, year, None, None


def add_fasel_player(detail):
    """Keep the published mirrors and add only a matching FaselHD release."""
    identity = title_identity(detail)
    if identity:
        title, year, season, episode = identity
        if season is None:
            watch = faselhd_si.find_movie(title, year)
            extras = [('VidCore', watch), ('MP4Plus', faselhd_archive.find_movie(title, year, discover=not watch))]
        else:
            extras = [('VidCore', faselhd_si.find_episode(title, year, season, episode))]
        servers = detail['servers']
        for name, extra in extras:
            if extra and all(server.get('embed_url') != extra for server in servers):
                servers.append({'index': len(servers), 'post_id': detail['id'],
                                'name': 'FaselHD · ' + name, 'embed_url': extra})
    return detail


def _load_catalog(url, *, session=None, allow_missing=False):
    response = safe_get(url, session=session, timeout=8, headers={
        'Referer': CATALOG_URL + '/',
    })
    if allow_missing and response.status_code == 404:
        return response, None
    response.raise_for_status()
    return response, BeautifulSoup(response.text, 'html.parser')


def _catalog_cards(soup, *, discovery=False):
    results = {}
    for title in soup.select('.list-movie .list-title[href], .item a.poster[href] .title, '
                             '[data-home-section="movies"] .cinema-card-caption h3 a[href], '
                             '[data-home-section="series"] .cinema-card-caption h3 a[href]'):
        link = title if title.name == 'a' else title.find_parent('a')
        url = _catalog_url(link['href'])
        slug = urlsplit(url).path.strip('/')
        if not url or not _single_slug(slug):
            continue
        card = title.find_parent(class_=['list-movie', 'cinema-card', 'item']) or link
        if discovery and camera_badge(card):
            continue
        image = card.select_one('.media-cover[data-src], img[data-src], img[src]')
        category = card.select_one('.list-category')
        categories = [{'name': category.get_text(' ', strip=True)}] if category else []
        name = title.get_text(' ', strip=True)
        if not name:
            continue
        results[url] = {
            'id': _catalog_post_id(slug),
            'name': name,
            'url': url,
            'slug': slug,
            'type': detect_type(name, unquote(slug), categories),
            'thumbnail': (web_link(image.get('data-src') or image.get('src'), url) or None) if image else None,
            'excerpt': '',
            'categories': categories,
            'source': 'faselhd',
        }
        if results[url]['type'] == 'series':
            year = card.select_one('.cinema-card-meta span')
            if year and re.fullmatch(r'(?:19|20)\d{2}', year.get_text(strip=True)):
                results[url]['year'] = year.get_text(strip=True)
    return list(results.values())


def _search_page(term, page):
    url = f'{CATALOG_URL}/search?q={quote_plus(term)}&page={page or 1}'
    _, soup = _load_catalog(url)
    results = _catalog_cards(soup)
    if results or (soup.select_one('.app-section p[role="status"]') and 'لم نعثر على نتائج' in soup.get_text()):
        return results
    raise ValueError('Unexpected FaselHD search page')


def _words(text):
    return re.findall(r'[^\W_]+', text.casefold())


def _matching_cards(term, page):
    items = _search_page(term, page)
    if items or page != 1:
        return items
    # The provider matches literal punctuation. For "Title Part Two" use a
    # distinctive word, but only return cards with the entire phrase in order.
    words = _words(term)
    if len(words) < 2:
        return []
    key = max(words, key=len)
    if len(key) < 3:
        return []
    phrase = ' ' + ' '.join(words) + ' '
    return [item for item in _search_page(key, page)
            if phrase in ' ' + ' '.join(_words(item['name'])) + ' ']


def _movie_cards(term, *, indexed_only=False):
    cards = [m.card() for m in faselhd_si.movies(term, indexed_only=indexed_only)]
    # Both catalogues can publish the same film with different punctuation.
    # Each lookup is already an exact title match, so only add distinct years.
    years = {card['year'] for card in cards}
    cards.extend(card for card in faselhd_archive.movie_cards(term) if card['year'] not in years)
    return cards


class FaselhdAPI(_LegacyFaselhdAPI):
    def search(self, query, page=1):
        if query.startswith(('https://', 'http://')):
            if faselhd_archive.VIDEO.fullmatch(query):
                movie = faselhd_archive.movie_detail(query)
                return [movie] if movie else []
            if faselhd_si.MOVIE.fullmatch(query):
                movie = faselhd_si.movie_detail(query)
                return [movie] if movie else []
            parts = urlsplit(_catalog_url(query))
            slug = _single_slug(parts.path.strip('/'))
            if not slug or not re.match(r'^(?:مسلسل|فيلم|انمي|أنمي|برنامج)-', slug):
                return []
            item = self.get_post_detail(0, slug)
            if not item:
                return []
            return [{key: item[key] for key in ('url', 'slug', 'type', 'thumbnail', 'id')} |
                    {'name': item['title'], 'source': 'faselhd'}]
        term = TITLE_PREFIX.sub('', query.strip())
        season = SEASON_SUFFIX.search(term)
        suffix = season or EPISODE_SUFFIX.search(term)
        if suffix:
            term = term[:suffix.start()].strip()
        if not term:
            return []
        try:
            results = _matching_cards(term, page)
        except (requests.ConnectionError, requests.Timeout, ValueError):
            if page == 1 and not suffix:
                movies = _movie_cards(term)
                if movies:
                    return movies
            return super().search(query, page)
        if not suffix:
            if page == 1:
                # Include an exact film hit even if the original search only
                # turned up a sequel. Keep the original card and its mirrors
                # for a release already present in that catalogue.
                extra = _movie_cards(term, indexed_only=bool(results))
                if extra:
                    names = {tuple(_words(row['name'])) for row in extra}
                    exact, other = [], []
                    for row in results:
                        key = tuple(_words(row['name'].removesuffix(' اون لاين')))
                        if row['type'] == 'movie' and key in names:
                            exact.append(row)
                        else:
                            other.append(row)
                    existing = {tuple(_words(row['name'].removesuffix(' اون لاين'))) for row in exact}
                    return exact + [row for row in extra if tuple(_words(row['name'])) not in existing] + other
            return results
        shows = [row for row in results if row['type'] == 'series']
        number = suffix[2 if season else 1]
        if not number or len(shows) != 1:
            return shows
        show = shows[0]
        try:
            listing = self.get_series_structure(show['slug'])
        except (requests.RequestException, ValueError):
            return shows
        options = (listing or {}).get('seasons') or []
        if season:
            target = int(season[1]) if season[1].isdecimal() else SEASON_NAMES.get(season[1])
            options = [entry for entry in options if entry['season_number'] == target]
        if len(options) == 1:
            matches = [ep for ep in options[0]['episodes'] if ep['episode'] == int(number)]
            if len(matches) == 1:
                return [{**matches[0], 'type': 'episode', 'source': 'faselhd', 'thumbnail': show['thumbnail'],
                         'name': f"{show['name']} · S{options[0]['season_number']} E{int(number)}"}]
        return shows

    def get_categories(self):
        _, soup = _load_catalog(f'{CATALOG_URL}/categories/')
        categories = []
        for link in soup.select('a.list-category-box[href]'):
            path = urlsplit(_catalog_url(link['href'])).path
            prefix = '/category/'
            if not path.startswith(prefix):
                continue
            slug = path[len(prefix):].strip('/')
            if _single_slug(slug):
                categories.append({
                    'id': slug,
                    'name': link.get_text(' ', strip=True),
                    'slug': slug,
                    'count': None,
                    'parent': 0,
                })
        if not categories:
            raise ValueError('Unexpected FaselHD categories page')
        return categories

    def get_category_posts(self, cat_id, page=1):
        if str(cat_id).isdecimal():
            return super().get_category_posts(cat_id, page)
        slug = _single_slug(cat_id)
        if not slug:
            return []
        url = f'{CATALOG_URL}/category/{quote(slug)}/?page={page or 1}'
        _, soup = _load_catalog(url)
        return _catalog_cards(soup)

    def get_trending(self):
        _, soup = _load_catalog(f'{CATALOG_URL}/trends')
        return _catalog_cards(soup, discovery=True)[:20]

    def get_latest(self):
        _, soup = _load_catalog(CATALOG_URL + '/')
        return _catalog_cards(soup, discovery=True)

    def get_post_detail(self, post_id, slug=None):
        if slug is not None:
            if faselhd_archive.VIDEO.fullmatch(slug):
                return faselhd_archive.movie_detail(slug)
            if faselhd_si.MOVIE.fullmatch(slug):
                return faselhd_si.movie_detail(slug)
            path = _single_slug(slug)
            if not path:
                return None
            url = f'{CATALOG_URL}/{quote(path)}/'
        elif post_id >= CATALOG_EPISODE_ID:
            url = f'{CATALOG_URL}/?e={post_id - CATALOG_EPISODE_ID}'
        elif post_id >= CATALOG_POST_ID:
            url = f'{CATALOG_URL}/?p={post_id - CATALOG_POST_ID}'
        else:
            return super().get_post_detail(post_id)

        with requests.Session() as session:
            response, soup = _load_catalog(url, session=session, allow_missing=True)
            if soup is None:
                return None
            canonical = _catalog_url(_meta(soup, 'og:url'))
            heading = soup.select_one('.app-detail h1, h1')
            if not canonical or heading is None:
                raise ValueError('Unexpected FaselHD title page')

            slug = urlsplit(canonical).path.strip('/')
            title = heading.get_text(' ', strip=True)
            category = soup.select_one('.app-detail .category')
            categories = [{'name': category.get_text(' ', strip=True)}] if category else []
            shortlink = soup.select_one('input[data-shortlink-input]')
            if shortlink:
                query = parse_qs(urlsplit(_catalog_url(shortlink.get('value'))).query)
                for key, offset in (('e', CATALOG_EPISODE_ID), ('p', CATALOG_POST_ID)):
                    value = query.get(key, [''])[0]
                    if value.isdecimal():
                        post_id = offset + int(value)
                        break

            servers, server_status = self._catalog_servers(response.url, soup, session, post_id)
            detail = {
                'id': post_id,
                'title': title,
                'slug': slug,
                'content': _meta(soup, 'og:description'),
                'thumbnail': web_link(_meta(soup, 'og:image'), canonical) or None,
                'year': _release_year(soup),
                'type': detect_type(title, unquote(slug), categories),
                'categories': categories,
                'servers': servers,
                'server_status': server_status,
                'downloads': download_links(response.text, canonical),
                'url': canonical,
            }
            if detail['type'] == 'movie' and not servers and not detail['downloads']:
                # Keep the original availability state intact. A separately
                # published archive release has its own catalogue URL and ID.
                movie = _movie_title(' '.join(title.split()), detail['year'])
                listing = movie and faselhd_archive.public_listing(movie, detail['year'])
                if listing:
                    detail['public_listing'] = listing
            return add_fasel_player(detail)

    def _catalog_servers(self, page_url, soup, session, post_id):
        player = soup.select_one('[data-watch-player]')
        if player is None:
            return [], 'none'
        if player.get('data-player-locked') == 'true':
            return [], 'locked'
        buttons = [
            button for button in player.select('.cinema-server[data-embed]')
            if not button.has_attr('disabled') and button['data-embed'].isdecimal()
        ]
        if not buttons:
            return [], 'none'
        parts = urlsplit(page_url)
        if (parts.scheme != 'https' or parts.hostname != parts.netloc
                or not (parts.hostname == urlsplit(CATALOG_URL).hostname
                        or parts.hostname.endswith('.fasel4hdx.space'))):
            return [], 'unavailable'

        origin = f'{parts.scheme}://{parts.netloc}'
        headers = {
            'Referer': page_url,
            'Origin': origin,
            'X-Requested-With': 'XMLHttpRequest',
        }
        csrf = soup.select_one('meta[name="csrf-token"][content]')
        if csrf:
            headers['X-CSRF-Token'] = csrf['content']

        def load_server(entry):
            index, button = entry
            try:
                response = safe_post(f'{origin}/ajax/embed', {'id': button['data-embed']},
                                     headers=headers, cookies=session.cookies.copy(),
                                     allow_redirects=False, timeout=6)
            except requests.RequestException:
                return None
            if response.status_code != 200:
                return None

            fragment = BeautifulSoup(response.text, 'html.parser')
            if fragment.find(['html', 'body']):
                return None
            media = fragment.select_one('iframe[src], video[src], video source[src]')
            url = web_link(media['src'], page_url) if media else ''
            if not url:
                return None
            label = button.select_one('.cinema-server-copy')
            return {
                'index': index,
                'name': label.get_text(' ', strip=True) if label else f'Server {index + 1}',
                'embed_url': url,
                'post_id': post_id,
            }

        with ThreadPoolExecutor(max_workers=min(8, len(buttons))) as executor:
            servers = list(executor.map(load_server, enumerate(buttons)))
        unique = {}
        for server in servers:
            if server:
                unique.setdefault(server['embed_url'], server)
        if not unique:
            return [], 'unavailable'
        return list(unique.values()), 'available' if all(servers) else 'partial'

    def get_series_structure(self, series_slug):
        slug = _single_slug(series_slug)
        if not slug:
            return None
        if not _catalog_post_id(slug):
            return super().get_series_structure(series_slug)

        url = f'{CATALOG_URL}/{quote(slug)}/'
        _, soup = _load_catalog(url, allow_missing=True)
        if soup is None:
            return super().get_series_structure(series_slug)
        heading = soup.select_one('.app-detail h1, h1')
        if heading is None or not _catalog_url(_meta(soup, 'og:url')):
            raise ValueError('Unexpected FaselHD series page')

        seasons = []
        for tab in soup.select('.season-list .seasons a[aria-controls]'):
            panel_id = tab['aria-controls']
            number = re.fullmatch(r'season-(\d+)', panel_id)
            panel = soup.find(id=panel_id)
            if not number or panel is None:
                continue
            season_number = int(number.group(1))
            episodes = []
            for anchor in panel.select('a[href]'):
                episode_url = _catalog_url(anchor['href'])
                episode_slug = urlsplit(episode_url).path.strip('/')
                label = anchor.select_one('.episode')
                if not episode_url or not _single_slug(episode_slug) or label is None:
                    continue
                title = label.get_text(' ', strip=True)
                episode = re.search(r'\d+', title)
                episodes.append({
                    'id': None,
                    'episode': int(episode.group()) if episode else None,
                    'title': title,
                    'url': episode_url,
                    'slug': episode_slug,
                })
            seasons.append({
                'season_number': season_number,
                'number': season_number,
                'name': tab.get_text(' ', strip=True),
                'episodes': episodes,
            })
        return {
            'title': heading.get_text(' ', strip=True),
            'thumbnail': web_link(_meta(soup, 'og:image'), CATALOG_URL) or None,
            'seasons': seasons,
        }
