"""Opt-in production check for exact FaselHD movie releases, seeks and attachments."""
import argparse
import json
import re
import time
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

if __package__:
    from .check_season import check_playback, open_search
    from .playback_cli import parse_playback_args
else:
    from check_season import check_playback, open_search
    from playback_cli import parse_playback_args


def words(value):
    return re.findall(r'[^\W_]+', value.removesuffix(' اون لاين').casefold())


def check(page, site, title, year, row):
    expected = words(f'فيلم {title} {year} مترجم')

    def check_request(request):
        value = unquote(request.url + ' ' + (request.post_data or '')).casefold()
        if any(marker in value for marker in ('/api/faselhd/alternate', 'egydead', 'egybestvid')):
            row['cross_provider'] = True

    page.on('request', check_request)
    page.on('pageerror', lambda error: row.update(page_error=type(error).__name__))
    open_search(page, site, 'faselhd', title)
    cards = page.locator('#resultsGrid .result-item').filter(
        has=page.locator('.type-badge', has_text=re.compile('^movie$', re.I)))
    cards.first.wait_for()
    labels = cards.evaluate_all("items => items.map(item => item.getAttribute('aria-label'))")
    matches = [i for i, label in enumerate(labels) if label and words(label.removeprefix('Open ')) == expected]
    if len(matches) != 1:
        raise ValueError('Missing or ambiguous release')
    row['stage'] = 'open'
    cards.nth(matches[0]).click()
    player = page.locator('.player-resolve-btn')
    player.wait_for(state='attached')
    if words(page.locator('#modalTitle').inner_text().strip()) != expected:
        raise ValueError('Wrong release')

    row['samples'] = []
    video = page.locator('video.player-direct-video')
    for target in (92, None):
        if target is None:
            duration = video.evaluate('v => v.duration')
            if not duration or duration < 180:
                raise ValueError('Expected a full movie')
            target = duration - 44
        sample = {}
        row['stage'] = 'first seek' if not row['samples'] else 'late seek'
        check_playback(page, target, sample)
        row['samples'].append(sample)
    row['host'] = urlsplit(player.get_attribute('data-src')).hostname
    row['stage'] = 'download'
    video.evaluate('v => v.pause()')
    with page.expect_download(timeout=60000) as pending:
        page.locator('.player-download-btn').click()
    attachment = pending.value
    try:
        link = urlsplit(attachment.url)
        if link.netloc != urlsplit(page.url).netloc or not link.path.startswith('/api/download/'):
            raise ValueError('Unexpected attachment')
    finally:
        attachment.cancel()
    if row['cross_provider'] or 'page_error' in row:
        row['stage'] = 'provider' if row['cross_provider'] else 'page'
        raise ValueError('Unexpected provider request or page error')
    row['stage'] = 'passed'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site')
    parser.add_argument('--movie', nargs=2, action='append', required=True, metavar=('TITLE', 'YEAR'))
    parser.add_argument('--width', type=int, default=390)
    args = parse_playback_args(parser)
    if args.width < 320 or any(not re.fullmatch(r'(19|20)[0-9]{2}', year) for _, year in args.movie):
        parser.error('Supply a valid width and four-digit release years')
    passed = True
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required', '--mute-audio'])
        for title, year in args.movie:
            page = browser.new_page(viewport={'width': args.width, 'height': 850}, reduced_motion='reduce')
            page.set_default_timeout(45000)
            row = dict(title=title, year=year, source='faselhd', stage='search', cross_provider=False)
            start = time.monotonic()
            try:
                check(page, args.site, title, year, row)
            except Exception as exc:
                # Never print signed media URLs, query strings or player sessions.
                row['error'] = type(exc).__name__
                passed = False
            finally:
                page.close()
            row['seconds'] = round(time.monotonic() - start, 2)
            print(json.dumps(row, ensure_ascii=False), flush=True)
        browser.close()
    return int(not passed)


if __name__ == '__main__':
    raise SystemExit(main())
