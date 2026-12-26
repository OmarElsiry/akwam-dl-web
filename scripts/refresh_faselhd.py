"""Index only public player references from a FaselHD series, never media URLs."""
import argparse
import asyncio
import json
import re
from datetime import date

import httpx
from bs4 import BeautifulSoup

from api import faselhd_si as si


async def links(client, path, suffix):
    page = si.ORIGIN + path
    response = await client.get(page)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, 'html.parser')
    canonical = soup.select_one('link[rel=canonical]')
    if not canonical or canonical.get('href') != page:
        raise ValueError('FaselHD returned a different page')
    pattern = re.compile(re.escape(path) + suffix + r'-[1-9][0-9]*/')
    paths = {a['href'].split('#')[0] for a in soup.select('a[href]')}
    return sorted(p for p in paths if pattern.fullmatch(p))


async def refresh(title, year, count):
    series = si._series(title, year, None)
    if not series:
        raise ValueError('Series missing or ambiguous')
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        seasons = await links(client, series, 'season')
        paths = []
        for path in seasons:
            paths.extend(await links(client, path, 'episode'))
    if not paths or len(paths) != count:
        raise ValueError(f'Expected {count} episode pages, found {len(paths)}')
    slots = asyncio.Semaphore(2)

    async def listed(path):
        async with slots:
            for attempt in range(2):
                try:
                    player = await si.player_url(si.ORIGIN + path)
                    print('Verified', path, flush=True)
                    return path.removeprefix(series), player
                except httpx.TransportError:
                    if attempt:
                        raise

    players = dict(await asyncio.gather(*(listed(path) for path in paths)))
    return {'title': title, 'year': year, 'path': series, 'checked': date.today().isoformat(), 'players': players}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('title')
    parser.add_argument('year')
    parser.add_argument('--count', type=int, required=True, help='Expected episode count across all seasons')
    args = parser.parse_args()
    entry = asyncio.run(refresh(args.title, args.year, args.count))
    target = si.INDEX_PATH
    rows = json.loads(target.read_text()) if target.exists() else []
    rows = [row for row in rows if (row['title'], row['year']) != (args.title, args.year)]
    target.write_text(json.dumps([*rows, entry], ensure_ascii=False, indent=2) + '\n')
