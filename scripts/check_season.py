"""Opt-in live check of season navigation, native video playback and seeking."""

import argparse
import json
import re
import time
from urllib.parse import urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .playback_cli import parse_playback_args
else:
    from playback_cli import parse_playback_args


def open_search(page, site, provider, title):
    # Start directly on the provider so that the all-source home feed is never
    # part of a provider-isolation check. Still observe every outgoing request.
    query = urlencode({'source': provider, 'q': title})
    page.goto(urlsplit(site)._replace(query=query, fragment='').geturl(), wait_until='domcontentloaded')
    expect(page.locator('.provider-opt.active')).to_have_attribute('data-value', provider)


def open_season(page, args, season):
    open_search(page, args.site, args.provider, args.title)
    title = re.compile(r'^\s*' + re.escape(args.title) + r'\s*$', re.I)
    cards = page.locator('#resultsGrid .result-item').filter(
        has=page.locator('.title-info strong', has_text=title)
    ).filter(has=page.locator('.type-badge', has_text=re.compile('^series$', re.I)))
    # Ambiguous titles must fail rather than testing a different release.
    cards.click()
    tab = page.locator('button.list-item:not(.episode-item)').filter(
        has=page.locator('span[dir=auto]', has_text=re.compile(rf'^(?:Season|الموسم)\s+{season}$', re.I)))
    tab.click()
    numbers = page.locator('.episode-item .ep-num-badge')
    numbers.first.wait_for()
    found = [int(value) for value in numbers.all_text_contents()]
    if not found or len(set(found)) != len(found):
        raise ValueError('Empty or ambiguous episode list')
    if args.count and sorted(found) != list(range(1, args.count + 1)):
        raise ValueError('Incomplete season')
    return found


def check_player(page, number, seek, row, play_for=1):
    expect(page.locator('.ep-nav-title')).to_have_text(f'Episode {number}', timeout=60000)
    check_playback(page, seek, row, play_for)


def check_playback(page, seek, row, play_for=1):
    """Require moving, decoded frames after seeking in the current native player."""
    row['stage'] = 'play'
    page.wait_for_function("""() => {
        const v = document.querySelector('video.player-direct-video');
        return v && !v.paused && v.videoWidth && v.currentTime > .5;
    }""", timeout=75000)
    video = page.locator('video.player-direct-video')
    row['stage'] = 'seek'
    video.evaluate("""(v, t) => {
        if (v.duration <= t + 2) throw Error('Short video');
        v.currentTime = t;
    }""", seek)
    page.wait_for_function("""t => {
        const v = document.querySelector('video.player-direct-video');
        return v && !v.seeking && !v.paused && v.currentTime >= t && v.currentTime < t + 8;
    }""", arg=seek, timeout=60000)
    # Count only frames presented after the seek. Queued frames before it
    # and a successful playlist or media response are insufficient.
    sample = """v => {
        const q = v.getVideoPlaybackQuality();
        return [v.currentTime, q.totalVideoFrames - q.droppedVideoFrames, v.videoWidth, v.videoHeight];
    }"""
    position, frames, *_ = video.evaluate(sample)
    page.wait_for_function("""t => {
        const v = document.querySelector('video.player-direct-video');
        return v && !v.paused && !v.seeking && v.currentTime > t;
    }""", arg=position + play_for, timeout=30000 + play_for * 1500)
    after, presented, width, height = video.evaluate(sample)
    row.update(position=round(after, 2), presented=presented - frames, dimensions=[width, height])
    if row['presented'] < 3 or not width or not height:
        raise ValueError('No moving picture after seek')
    active = page.locator('#videoServer option:checked, .server-btn[aria-pressed=true]')
    if active.count() and 'EgyDead · backup' in active.inner_text():
        row['source'] = 'egydead'
        row['stage'] = 'provider'
        raise ValueError('Playback switched providers')
    row['stage'] = 'passed'


def run(page, args, season):
    base = dict(provider=args.provider, season=season, seek=args.seek)
    other_provider = []

    def check_source(request):
        if any(name in request.url.lower() for name in ('/api/faselhd/alternate', 'egydead', 'egybestvid.com')):
            other_provider.append(True)

    if args.provider == 'faselhd':
        page.on('request', check_source)
    try:
        numbers = open_season(page, args, season)
    except Exception as exc:
        print(json.dumps(dict(base, stage='listing', error=type(exc).__name__)), flush=True)
        return False
    passed = True
    for index, number in enumerate(numbers):
        row = dict(base, episode=number, stage='navigation', source=args.provider)
        start = time.monotonic()
        try:
            if index == 0:
                page.locator('.episode-item').first.click()
            else:
                page.locator('.episode-nav').get_by_role('button', name='Next', exact=True).click()
            check_player(page, number, args.seek, row, args.play_for)
            if other_provider:
                row['stage'] = 'provider'
                raise ValueError('FaselHD attempted to switch providers')
        except Exception as exc:
            # Keep upstream URLs, signed media and user data out of the report.
            row['error'] = type(exc).__name__
            passed = False
        row['seconds'] = round(time.monotonic() - start, 2)
        other_provider.clear()
        print(json.dumps(row), flush=True)
        if 'error' in row and not page.locator('.episode-nav').count():
            return False
    page.locator('#modalBackBtn').click()
    expect(page.locator('.episode-item')).to_have_count(len(numbers))
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('site')
    parser.add_argument('provider', choices=['faselhd', 'sahid4u', 'egydead', 'wecima'])
    parser.add_argument('title', help='Exact series title shown in search')
    parser.add_argument('--season', type=int, action='append', required=True, help='Repeat for multiple seasons')
    parser.add_argument('--count', type=int, help='Expected number of episodes per season')
    parser.add_argument('--seek', type=float, default=92)
    parser.add_argument('--play-for', type=int, default=1, help='Seconds of playback to verify after seeking')
    parser.add_argument('--width', type=int, default=390)
    args = parse_playback_args(parser)
    if (min(args.season) < 1 or args.seek <= 0 or args.play_for < 1 or args.width < 320
            or (args.count is not None and args.count < 1)):
        parser.error('Invalid season, seek time, width or episode count')
    ok = True
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=['--autoplay-policy=no-user-gesture-required', '--mute-audio'])
        for number in args.season:
            page = browser.new_page(viewport={'width': args.width, 'height': 850}, reduced_motion='reduce')
            page.set_default_timeout(55000)
            try:
                ok = run(page, args, number) and ok
            except Exception as exc:
                print(json.dumps(dict(provider=args.provider, season=number, stage='back',
                                      error=type(exc).__name__)), flush=True)
                ok = False
            finally:
                page.close()
        browser.close()
    return int(not ok)


if __name__ == '__main__':
    raise SystemExit(main())
