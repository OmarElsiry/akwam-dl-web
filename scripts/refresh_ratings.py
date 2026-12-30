"""Refresh dated IMDb review scores from Wikidata or Cinemeta metadata.

Run manually. Neither source receives visitor traffic or search terms.
Keep Wikidata statements if both sources have a score for the same ID.
"""
import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

import httpx

OUTPUT = Path(__file__).resolve().parents[1] / 'ratings.json'
HEADERS = {'User-Agent': 'Lazyus-Catalogue/1.0 (https://lazyus.pages.dev/; film metadata)'}
FILMS = {'Q11424', 'Q202866', 'Q20650540', 'Q93204', 'Q506240', 'Q104840802'}
SERIES = {'Q5398426', 'Q1259759', 'Q526877', 'Q117467240', 'Q117467246'}
QUERY = '''
SELECT ?item ?id ?score ?date ?type ?title (MIN(YEAR(?released)) AS ?year) WHERE {
  ?statement pq:P447 wd:Q37312 ; ps:P444 ?score ; pqv:P585 ?point .
  ?point wikibase:timeValue ?date ; wikibase:timePrecision 11 .
  FILTER NOT EXISTS { ?statement wikibase:rank wikibase:DeprecatedRank }
  ?item p:P444 ?statement ; wdt:P345 ?id ; wdt:P31 ?type ; wdt:P577 ?released ; rdfs:label ?title .
  VALUES ?type { TYPES }
  FILTER(LANG(?title) IN ('en', 'ar', 'mul'))
} GROUP BY ?item ?id ?score ?date ?type ?title
'''.replace('TYPES', ' '.join('wd:' + name for name in sorted(FILMS | SERIES)))


def collect(rows):
    # Multiple labels, release dates and old review scores may all exist.
    # Do not choose arbitrarily between conflicting identities or scores.
    records = defaultdict(set)
    for row in rows:
        values = {field: cell['value'] for field, cell in row.items()}
        kind = values['type'].rsplit('/', 1)[-1]
        qid = values['item'].rsplit('/', 1)[-1]
        name = values['title'].strip()
        imdb = values['id']
        match = re.fullmatch(r'(\d(?:\.\d)?|10(?:\.0)?)/10', values['score'])
        if (not match or not re.fullmatch(r'tt\d{7,10}', imdb) or not re.fullmatch(r'Q\d+', qid)
                or kind not in FILMS | SERIES or not 0 < len(name) <= 160):
            continue
        try:
            year = int(values['year'])
            reviewed = date.fromisoformat(values['date'][:10])
        except ValueError:
            continue
        if not 1880 <= year <= reviewed.year + 1 or reviewed > date.today() or float(match[1]) < 1:
            continue
        records[imdb].add((qid, 'movie' if kind in FILMS else 'series', year, name, reviewed.isoformat(), float(match[1])))
    for imdb, entries in sorted(records.items()):
        identities = {entry[:3] for entry in entries}
        latest = max(entry[4] for entry in entries)
        scores = {entry[5] for entry in entries if entry[4] == latest}
        if len(identities) == len(scores) == 1:
            qid, kind, year = identities.pop()
            yield [imdb, kind, year, scores.pop(), latest, qid, *sorted({entry[3] for entry in entries})]


def wikidata():
    response = httpx.get('https://query.wikidata.org/sparql', params={'query': QUERY, 'format': 'json'},
                         headers={**HEADERS, 'Accept': 'application/sparql-results+json'}, timeout=65)
    response.raise_for_status()
    return list(collect(response.json()['results']['bindings']))


def cinemeta_score(item, kind, expected_id=None):
    """Only the explicit IMDb field, with an unambiguous title and premiere year."""
    if not isinstance(item, dict):
        return None
    imdb = item.get('id')
    name = item.get('name')
    year = re.fullmatch(r'(\d{4})(?:[–-]\d{0,4})?', str(item.get('releaseInfo', '')))
    score = str(item.get('imdbRating', ''))
    if (not isinstance(imdb, str) or not re.fullmatch(r'tt\d{7,10}', imdb)
            or item.get('imdb_id', imdb) != imdb or (expected_id and imdb != expected_id)
            or kind not in ('movie', 'series') or item.get('type') != kind
            or not isinstance(name, str) or not 0 < len(name.strip()) <= 160
            or not year or not 1880 <= int(year[1]) <= date.today().year
            or not re.fullmatch(r'[1-9](?:\.\d)?|10(?:\.0)?', score)):
        return None
    return [imdb, kind, int(year[1]), float(score), date.today().isoformat(), 'cinemeta', name.strip()]


def featured_ids():
    section = ''
    for line in (OUTPUT.parent / 'catalog.js').read_text(encoding='utf-8').splitlines():
        heading = re.fullmatch(r'  (\w+): \[', line)
        if heading:
            section = heading[1]
        if line.strip().startswith('{"name"'):
            card = json.loads(line.strip().rstrip(','))
            code = re.search(r'\btt\d{7,10}\b', card.get('imdb') or card['poster'])
            if code:
                yield code[0], 'series' if section == 'series' else 'movie', int(card['year']), card['name']


def cinemeta(existing):
    # Public Stremio metadata, read at refresh time only. Keep a small
    # selection of recent popular releases and our own hand-picked titles.
    rows = {}
    with httpx.Client(base_url='https://v3-cinemeta.strem.io', headers=HEADERS,
                      follow_redirects=True, timeout=25) as client:
        def fetch(path):
            response = client.get(path)
            response.raise_for_status()
            return response.json()

        for kind in ('movie', 'series'):
            for start in range(0, 400, 50):
                offset = f'/skip={start}' if start else ''
                for item in fetch(f'/catalog/{kind}/top{offset}.json')['metas']:
                    row = cinemeta_score(item, kind)
                    if row and row[0] not in existing:
                        rows.setdefault(row[0], row)
        for imdb, kind, year, name in featured_ids():
            if imdb in existing:
                continue
            row = rows.get(imdb)
            if not row:
                item = fetch(f'/meta/{kind}/{imdb}.json')['meta']
                row = cinemeta_score(item, kind, imdb)
            if row and row[1:3] == [kind, year]:
                if name not in row[6:]:
                    row.append(name)
                rows[imdb] = row
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cinemeta', action='store_true', help='Refresh supplemental scores only')
    args = parser.parse_args()
    previous = json.loads(OUTPUT.read_text(encoding='utf-8')) if OUTPUT.exists() else []
    primary = {r[0]: r for r in previous if r[5] != 'cinemeta'}
    extra = {r[0]: r for r in previous if r[5] == 'cinemeta'}
    if args.cinemeta:
        update = cinemeta(primary)
        if not update:
            raise SystemExit('No supplemental scores. Kept the previous file.')
        extra.update(update)
    else:
        update = wikidata()
        if not update or len(update) < len(primary) * .9:
            raise SystemExit('Unexpectedly few scores. Kept the previous file.')
        primary = {r[0]: r for r in update}
    rows = [*primary.values(), *(extra[key] for key in sorted(extra.keys() - primary.keys()))]
    lines = [json.dumps(row, ensure_ascii=False, separators=(',', ':')) for row in rows]
    with NamedTemporaryFile('w', encoding='utf-8', dir=OUTPUT.parent, delete=False) as draft:
        draft.write('[\n' + ',\n'.join(lines) + '\n]\n')
    staged = Path(draft.name)
    staged.chmod(0o644)
    staged.replace(OUTPUT)
    print(len(rows), 'dated IMDb scores, including', len(rows) - len(primary), 'from Cinemeta')


if __name__ == '__main__':
    main()
