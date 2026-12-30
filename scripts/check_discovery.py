"""Check all six live listings, artwork, navigation and warm reloads in Chromium."""
import argparse
from collections import Counter
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def check(page, site):
    errors = []
    responses = []
    local_images = []
    host = urlsplit(site).netloc

    def record_image(request):
        url = urlsplit(request.url)
        legacy = url.path.startswith(('/api/proxy-image', '/artwork/'))
        if url.netloc == host and (request.resource_type == 'image' or legacy):
            local_images.append(url.path)

    page.on('request', record_image)
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.on('response', lambda r: responses.append(r) if urlsplit(r.url).path.startswith('/api/discover/') else None)
    page.goto(site, wait_until='domcontentloaded')
    sources = page.locator('.provider-opt:not([data-value=all])').evaluate_all('buttons => buttons.map(b => b.dataset.value)')
    assert len(sources) == 6, sources
    listings = sources + ['akwam.arabic']
    page.wait_for_function('typeof discovery !== "undefined"', timeout=10000)
    page.wait_for_function('''sources => sources.every(source =>
        localStorage.getItem('vortexDiscovery.v2.' + source))''', arg=listings, timeout=35000)
    counts = Counter(urlsplit(r.url).path.split('/')[-1] + ('.arabic' if urlsplit(r.url).query == 'group=arabic' else '')
                     for r in responses)
    assert counts == Counter(listings), counts
    for r in responses:
        assert r.ok, (r.url, r.status)
        data = r.json()
        rows = {key: len(section['items']) for key, section in data['sections'].items()}
        print(data['source'], r.status, r.headers.get('x-vercel-cache', ''), rows, flush=True)
        assert not data['partial'], rows
        if urlsplit(r.url).query == 'group=arabic':
            assert rows['arabic']
        else:
            assert rows['movies'] and rows['series']

    slides = page.locator('.steps button')
    page.wait_for_function("count => discovery.selection()?.featured.length === count", arg=len(sources))
    expect(slides).to_have_count(page.evaluate('highlights(discovery.selection()).length'))
    for section in ['movies', 'series', 'egypt']:
        row = page.locator(f'[data-section={section}] .pick')
        expect(row.first).to_be_visible()
        contribution = Counter(row.locator('.provider-badge').all_text_contents())
        print(section, dict(contribution), flush=True)
        if section != 'egypt':
            assert len(contribution) == len(sources) and max(contribution.values()) <= 3
        # Exercise the same lazy loading and visible-image retries as a viewer.
        for card in row.all()[:6]:
            card.scroll_into_view_if_needed()
            page.wait_for_function("card => card.querySelector('img')?.naturalWidth > 0",
                                   arg=card.element_handle(), timeout=20000)
    providers = set()
    for step in slides.all():
        step.click()
        page.wait_for_function("document.querySelector('.backdrop img')?.naturalWidth > 0", timeout=20000)
        providers.add(page.locator('.feature .provider-badge').text_content())
        for width in [390, 1360]:
            page.set_viewport_size({'width': width, 'height': 850})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), width
    assert len(providers) == len(sources), providers
    for section in ['movies', 'series', 'egypt']:
        page.locator(f'[data-section={section}] a').click()
        expected = page.evaluate("s => discovery.selection()[s === 'egypt' ? 'arabic' : s].length", section)
        assert expected > 0
        expect(page.locator('.collections .pick')).to_have_count(expected)
        print('View all', section, expected, flush=True)
        page.locator('#navigation [data-view=home]').click()
    page.reload(wait_until='load')
    page.wait_for_function("count => discovery.selection()?.featured.length === count", arg=len(sources))
    expect(slides).to_have_count(page.evaluate('highlights(discovery.selection()).length'))
    page.wait_for_function('''() => [...document.querySelectorAll('.backdrop, [data-section=movies] .pick')]
        .slice(0, 7).every(card => card.querySelector('img')?.naturalWidth > 0)''', timeout=20000)
    assert len(responses) == len(listings), 'Warm reload requested more listings'
    assert not local_images, local_images
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site', help='Site root including https:// or http://')
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        check(browser.new_page(), args.site)
        browser.close()
    print('Live discovery, artwork and warm reload OK')


if __name__ == '__main__':
    main()
