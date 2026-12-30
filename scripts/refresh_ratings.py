"""Refresh the optional, dated IMDb review scores published on Wikidata (CC0).

Run manually from the repository. The deployed site never queries Wikidata
for individual visitors. Do not replace missing scores with publisher votes.
"""
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

import httpx

OUTPUT = Path(__file__).resolve().parents[1] / 'ratings.json'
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


def main():
    response = httpx.get('https://query.wikidata.org/sparql', params={'query': QUERY, 'format': 'json'},
                         headers={'User-Agent': 'Lazyus-Catalogue/1.0 (https://lazyus.pages.dev/; film metadata)',
                                  'Accept': 'application/sparql-results+json'}, timeout=65)
    response.raise_for_status()
    rows = list(collect(response.json()['results']['bindings']))
    if not rows or (OUTPUT.exists() and len(rows) < len(json.loads(OUTPUT.read_text())) * .9):
        raise SystemExit('Unexpectedly few scores. Kept the previous file.')
    lines = [json.dumps(row, ensure_ascii=False, separators=(',', ':')) for row in rows]
    with NamedTemporaryFile('w', encoding='utf-8', dir=OUTPUT.parent, delete=False) as draft:
        draft.write('[\n' + ',\n'.join(lines) + '\n]\n')
    staged = Path(draft.name)
    staged.chmod(0o644)
    staged.replace(OUTPUT)
    print(len(rows), 'dated IMDb scores from Wikidata')


if __name__ == '__main__':
    main()
