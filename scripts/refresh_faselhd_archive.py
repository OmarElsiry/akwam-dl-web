"""Confirm exact releases and their embedded file players in the FaselHD archive."""
import argparse
import json
from datetime import date

import httpx
from bs4 import BeautifulSoup

from api import faselhd_archive as archive


def verify(title, year, client):
    label = archive.name(f'فيلم {title} {year} مترجم')

    def read(url, **kwargs):
        response = client.get(url, **kwargs)
        response.raise_for_status()
        return BeautifulSoup(response.content.decode('utf-8'), 'html.parser')

    def frame(soup, pattern):
        values = [tag['src'] for tag in soup.select('iframe[src]') if pattern.fullmatch(tag['src'])]
        if len(values) != 1:
            raise ValueError('Unknown or ambiguous FaselHD iframe')
        return values[0]

    def confirm(soup, tag):
        canonical = soup.select_one('link[rel=canonical]')
        heading = soup.select_one(tag)
        if (not canonical or canonical.get('href') != page or not heading
                or archive.name(heading.get_text(' ', strip=True)) != label):
            raise ValueError('FaselHD returned a different release')

    search = read(archive.ORIGIN + '/', params={'s': archive.name(title)})
    pages = {a['href'] for a in search.select('a[href]') if archive.VIDEO.fullmatch(a['href'])
             and archive.name(a.get_text(' ', strip=True)) == label}
    if len(pages) != 1:
        raise ValueError(f'Missing or ambiguous archive result for {title} ({year})')
    page = pages.pop()
    detail = read(page)
    confirm(detail, 'h1')
    embed = frame(detail, archive.FRAME)
    wrapper = read(embed)
    confirm(wrapper, 'title')
    player = read(frame(wrapper, archive.PLAYER))
    if not player.title or archive.name(player.title.get_text(strip=True).split('–')[0]) != label:
        raise ValueError('The embedded player does not identify the requested subtitled release')
    mirror = frame(player, archive.MIRROR)
    return {'title': title, 'year': year, 'page': page, 'embed': embed,
            'mirror': mirror, 'checked': date.today().isoformat()}


def refresh(films):
    target = archive.INDEX
    rows = json.loads(target.read_text(encoding='utf-8')) if target.exists() else []
    entries = {(archive.name(row['title']), row['year']): row for row in rows}
    if not films:
        films = [(r['title'], r['year']) for r in rows]
    if not films:
        raise ValueError('Supply at least one --movie TITLE YEAR')
    with httpx.Client(timeout=10, follow_redirects=False) as client:
        for title, year in films:
            entry = verify(title, year, client)
            entries[archive.name(title), year] = entry
            print('Verified', entry['page'], flush=True)
    temp = target.with_suffix('.tmp')
    temp.write_text(json.dumps([entries[k] for k in sorted(entries)], ensure_ascii=False, indent=2) + '\n',
                    encoding='utf-8')
    temp.replace(target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--movie', nargs=2, action='append', metavar=('TITLE', 'YEAR'),
                        help='Add or refresh this movie. Omit to recheck every archive player.')
    refresh(parser.parse_args().movie)
