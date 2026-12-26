"""Record the public players for exact FaselHD film listings. Never save media sessions."""
import argparse
import asyncio
import json
from datetime import date
from urllib.parse import urlsplit

from api import faselhd_si as si


async def verify(title, year, *, recheck_aliases=False):
    matches = await asyncio.to_thread(si._movie_matches, title, None, year)
    if len(matches) != 1:
        raise ValueError(f'Missing or ambiguous film listing for {title} ({year})')
    movie = matches[0]
    player = await si.player_url(movie.watch)
    entry = {'type': 'فيلم', 'title': movie.title, 'year': movie.year,
             'url': urlsplit(movie.page).path, 'poster': movie.poster,
             'player': player, 'checked': date.today().isoformat()}
    if recheck_aliases and not movie.aliases:
        published = await asyncio.to_thread(si._movie_page, movie.page)
        if not published or (published.title, published.year) != (movie.title, movie.year):
            raise ValueError(f'Could not confirm alternate names for {title} ({year})')
        movie = published
    if movie.aliases:
        entry['aliases'] = list(movie.aliases)
    return entry


async def refresh(films):
    target = si.MOVIE_INDEX
    rows = json.loads(target.read_text(encoding='utf-8')) if target.exists() else []
    entries = {(row['title'].casefold(), str(row['year'])): row for row in rows}
    if not films:
        films = [(r['title'], str(r['year'])) for r in rows]
    if not films:
        raise ValueError('Supply at least one --movie TITLE YEAR')
    for title, year in films:
        previous = entries.get((title.casefold(), year), {})
        entry = await verify(title, year, recheck_aliases=bool(previous.get('aliases')))
        entries[entry['title'].casefold(), year] = entry
        print('Verified', entry['url'], flush=True)
    # Only replace the index when all requested watch pages have been confirmed.
    temp = target.with_suffix('.tmp')
    temp.write_text(json.dumps([entries[k] for k in sorted(entries)], ensure_ascii=False, indent=2) + '\n',
                    encoding='utf-8')
    temp.replace(target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--movie', nargs=2, action='append', metavar=('TITLE', 'YEAR'),
                        help='Add or refresh this film. Omit to refresh all indexed films.')
    asyncio.run(refresh(parser.parse_args().movie))
