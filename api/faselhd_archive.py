"""Subtitled film mirrors published by the FaselHD video archive."""
import json
import re
from functools import lru_cache
from pathlib import Path


ORIGIN = 'https://www.fasel-hd.com'
INDEX = Path(__file__).with_name('faselhd_archive.json')
VIDEO = re.compile(re.escape(ORIGIN) + r'/video/watch-[a-z0-9-]{1,220}-translated/')
FRAME = re.compile(re.escape(ORIGIN) + r'/embed/[1-9][0-9]{0,9}/')
PLAYER = re.compile(r'https://w\.aflamy\.pro/albaplayer/[a-z0-9-]{1,220}/?')
MIRROR = re.compile(r'https://mp4plus\.(?:cyou|space|org)/embed-[a-zA-Z0-9]{12}\.html')


def name(value):
    return ' '.join(re.findall(r'[^\W_]+', value.casefold())) if isinstance(value, str) else ''


@lru_cache(maxsize=1)
def _index():
    """Cache catalogue pages and stable embed links only, never a resolved file."""
    try:
        rows = json.loads(INDEX.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    matches = {}
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        title, year = name(row.get('title')), str(row.get('year'))
        if not title or not re.fullmatch(r'(?:19|20)[0-9]{2}', year):
            continue
        if not all(isinstance(row.get(k), str) and pattern.fullmatch(row[k])
                   for k, pattern in [('page', VIDEO), ('embed', FRAME), ('mirror', MIRROR)]):
            continue
        key = title, year
        if key in matches:
            matches[key] = None
        else:
            matches[key] = row['mirror']
    return matches


def find_movie(title, year):
    return _index().get((name(title), str(year)))
