"""Common handling for provider-published player and download links."""
import html
import logging
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup


TITLE_PREFIX = re.compile(r"^(?:مشاهدة\s+)?(فيلم|مسلسل|movie|series)\s+", re.I)
SEASON_NAMES = {
    "الأول": 1, "الاول": 1, "الثاني": 2, "الثانى": 2, "الثالث": 3, "الرابع": 4,
    "الخامس": 5, "السادس": 6, "السابع": 7, "الثامن": 8, "التاسع": 9, "العاشر": 10,
    "الحادي عشر": 11, "الثاني عشر": 12, "الثالث عشر": 13, "الرابع عشر": 14,
    "الخامس عشر": 15, "السادس عشر": 16, "السابع عشر": 17, "الثامن عشر": 18,
    "التاسع عشر": 19, "العشرون": 20,
}
SEASON_SUFFIX = re.compile(
    r"\s+(?:season|s|الموسم|موسم)\s*(\d{1,5}|" + "|".join(SEASON_NAMES) + r")"
    r"(?:\s*(?:episode|ep|e|الحلق[ةه]|حلق[ةه])\s*(\d{1,6}))?$", re.I
)
EPISODE_SUFFIX = re.compile(r"\s+(?:episode|ep|الحلق[ةه]|حلق[ةه])\s*(\d{1,6})$", re.I)


def log_provider_failure(source, response=None, error=None):
    """Report upstream status without logging searches, signed URLs or cookies."""
    if response is None:
        response = getattr(error, 'response', None)
    status = getattr(response, 'status_code', None)
    headers = getattr(response, 'headers', {}) or {}
    logging.getLogger(__name__).warning(
        'Upstream %s unavailable status=%s challenge=%s error=%s', source, status,
        headers.get('cf-mitigated') == 'challenge', type(error).__name__ if error else None,
    )


def web_link(raw, page_url):
    raw = html.unescape((raw or '').strip())
    if not raw or raw.startswith('#'):
        return ''
    try:
        url = urljoin(page_url, raw)
        parsed = urlsplit(url)
        if parsed.scheme in ('http', 'https') and parsed.hostname and not parsed.username:
            return url
    except ValueError:
        pass
    return ''


def card_poster(card, page_url):
    """Prefer the lazy-loaded artwork over the missing-image placeholder."""
    image = card.find('img')
    if not image:
        return ''
    for attribute in ('data-src', 'data-lazy-src', 'data-original', 'src'):
        url = web_link(image.get(attribute), page_url)
        if url and not re.search(r'/(?:placeholder|blank|spacer)\.', urlsplit(url).path, re.I):
            return url
    return ''


def download_links(markup, page_url):
    """Keep explicit download anchors, including host pages and quality choices."""
    links = {}
    soup = BeautifulSoup(markup or '', 'html.parser')
    for a in soup.select('a[href]'):
        url = web_link(a.get('href'), page_url)
        if not url or url in links:
            continue
        parts = urlsplit(url)
        path = parts.path.lower()
        classes = ' '.join(a.get('class', []))
        if not (a.has_attr('download') or re.search(r'\bdownload\b', classes, re.I)
                or path.startswith(('/quality/', '/download/'))
                or (parts.hostname == 'govid.live' and path.startswith('/d/'))
                or path.endswith(('.mp4', '.mkv', '.webm', '.m4v'))):
            continue
        name = a.get_text(' ', strip=True) or a.get('title') or parts.hostname
        quality = re.search(r'\b(?:\d{3,4}p|4k)\b', name, re.I)
        links[url] = {'name': name, 'url': url, 'quality': quality[0] if quality else ''}
    return list(links.values())
