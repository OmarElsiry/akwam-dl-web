"""HTTP and link checks shared by the public catalogue adapters."""
from urllib.parse import urlsplit

import httpx
from bs4 import BeautifulSoup

from .provider_links import log_provider_failure, web_link


class CatalogueUnavailable(RuntimeError):
    """The publisher did not provide a usable page."""


class CatalogueNotFound(CatalogueUnavailable):
    """A listing is missing or has been removed by the publisher."""


class VerificationRequired(CatalogueUnavailable):
    """The publisher asks the browser to verify access before serving a page."""


def on_site(url, origins):
    try:
        parts = urlsplit(url)
        return parts.scheme == "https" and f"https://{parts.netloc}" in origins
    except ValueError:
        return False


def page(url, origins, *, timeout=6):
    """Follow only same-catalogue redirects. Never forward a visitor's cookies."""
    for _ in range(3):
        if not on_site(url, origins):
            break
        try:
            response = httpx.get(url, follow_redirects=False, timeout=httpx.Timeout(timeout, connect=3))
        except httpx.HTTPError as exc:
            log_provider_failure(urlsplit(url).hostname, error=exc)
            raise CatalogueUnavailable("Catalogue connection failed") from exc
        if response.has_redirect_location:
            url = web_link(response.headers["Location"], url)
            continue
        if response.status_code != 200 or response.headers.get("cf-mitigated") == "challenge":
            log_provider_failure(urlsplit(url).hostname, response)
            if response.headers.get("cf-mitigated") == "challenge":
                raise VerificationRequired("The catalogue requires browser verification")
            if response.status_code in (404, 410):
                raise CatalogueNotFound("Catalogue page not found")
            raise CatalogueUnavailable(f"Catalogue returned HTTP {response.status_code}")
        soup = BeautifulSoup(response.content.decode("utf-8", errors="replace"), "html.parser")
        if soup.title and soup.title.get_text(strip=True).lower().startswith(("just a moment", "attention required")):
            raise VerificationRequired("The catalogue requires browser verification")
        return soup
    raise CatalogueUnavailable("The catalogue did not return the requested page")


def search(query, current, previous):
    """Retain the original adapter if a public catalogue is unavailable."""
    query = query.strip()
    if not query:
        return []
    try:
        return current(query)
    except CatalogueUnavailable:
        return previous(query)


def player_url(raw, base):
    # Our player accepts a link only, never HTML or a publisher-supplied script.
    if not isinstance(raw, str) or not raw.startswith(("https://", "//")):
        return ""
    return web_link(raw, base)
