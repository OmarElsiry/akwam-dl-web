"""Confirm exact releases and their embedded file players in the FaselHD archive."""
import argparse
import json

import httpx

from api import faselhd_archive as archive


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
            entry = archive.verify(title, year, client)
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
