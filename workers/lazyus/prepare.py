"""Assemble the public, provider-direct build. No .env files or runtime credentials."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
PUBLIC = HERE / 'public'


def replace(text, anchor, value):
    if text.count(anchor) != 1:
        raise ValueError(f'Upstream UI has changed. Check the integration at {anchor!r}.')
    return text.replace(anchor, value)


def write(path, body):
    target = PUBLIC / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body if isinstance(body, bytes) else body.encode('utf8'))


def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def prepare(root):
    def source(name):
        return (root / name).read_text(encoding='utf8')

    # Reuse the existing, tested public-field projection. Leave the private
    # catalogue Worker, its authorization check and its deployment untouched.
    projection, marker, _ = source('workers/egydead.mjs').partition('async function readHtml(')
    if not marker or 'CATALOGUE_TOKEN' in projection:
        raise ValueError('Check the public catalogue projection')
    (HERE / 'src/egydead.mjs').write_text(
        projection + 'export { requestPage, catalogueData };\n', encoding='utf8')
    names = ['style.css', 'catalog.js', 'ratings.json', 'locale.js', 'browse.js', 'search-titles.js', 'series-guide.js',
             'favicon.svg', 'akwam-worker.js',
             'sahid4u-worker.js', 'faselhd-worker.js', 'downloads.js', 'player-controls.js', 'player-controls.css']
    for path in names:
        write(path, (root / path).read_bytes())
    for family in ['manrope', 'alexandria']:
        for ext in ['.woff2', '-LICENSE.txt']:
            path = 'vendor/fonts/' + family + ext
            write(path, (root / path).read_bytes())
    # Only the images explicitly used by the public donation dialog.
    for image in ['binance id  425075013.jpg', '0xe21e3f2149caae5330702ca0e6cf6e66f668433f.jpg']:
        write('static/' + image, (root / image).read_bytes())
    for path in ['hls-1.6.13.min.js', 'hls.LICENSE']:
        write('static/' + path, (root / 'vendor' / path).read_bytes())
    for path in ['directory.js', 'media.js', 'save.js', 'save-worker.js', 'player.js', 'episode-players.js', 'publisher.css', '_headers']:
        write(path, (HERE / 'web' / path).read_bytes())

    snapshot = json.loads((HERE / 'snapshot.json').read_text(encoding='utf8'))

    # Make the existing curated art available as static files on Cloudflare.
    # Only include known catalogue images, never arbitrary files from artwork/.
    pictures = {}
    for kind, key in re.findall(r'images\.metahub\.space/(poster|background|logo)/medium/(tt\d+)/img', source('catalog.js')):
        path, = (root / 'artwork').glob(f'{key}-{kind}.*')
        if path.suffix not in ['.jpg', '.webp', '.png']:
            raise ValueError(f'Check curated image {path.name}')
        write('artwork/' + path.name, path.read_bytes())
        pictures[f'https://images.metahub.space/{kind}/medium/{key}/img'] = '/artwork/' + path.name
    for key, image in re.findall(r'/movie/(\d+)/[^"]+", "poster": "(https://img-akwam\.dl365s\.com/[^"]+)"', source('catalog.js')):
        name = f'artwork/{key}-poster.jpg'
        write(name, (root / name).read_bytes())
        pictures[image] = '/' + name
    # Keep the full release index separate so a homepage visit doesn't fetch it.
    releases = []
    for title in json.loads(source('api/egydead_titles.json'))['titles']:
        if urlsplit(title['url']).netloc != 'egydead.ca':
            continue
        releases.append({key: title[key] for key in ('name', 'url', 'type', 'year', 'poster', 'source',
                                                      'video', 'seasons') if key in title})
    for item in json.loads(source('api/faselhd_movies.json')):
        if not re.fullmatch(r'/movie/[a-z0-9-]+-\d+/', item['url']):
            continue
        releases.append({'name': item['title'], 'year': item['year'], 'poster': item['poster'].replace('/w92/', '/w342/'),
                         'type': 'movie', 'source': 'faselhd', 'url': 'https://www.faselhd.si' + item['url'],
                         'player': item['player']})
    for show in json.loads(source('api/faselhd_players.json')):
        seasons = {}
        for suffix, player in show['players'].items():
            part = re.fullmatch(r'season-(\d+)/episode-(\d+)/', suffix)
            if part:
                seasons.setdefault(part[1], {})[part[2]] = player
        if seasons:
            releases.append({'name': show['title'], 'year': show['year'], 'type': 'series', 'source': 'faselhd',
                             'url': 'https://www.faselhd.si' + show['path'], 'seasons': seasons})
    write('releases.json', pack(releases))
    # Match title, media type and year before reusing a portrait in place of
    # a widescreen thumbnail. Never change the selected provider or page URL.
    portraits = [[item['name'], item['type'], str(item['year']), item['poster']]
                 for item in releases if item.get('year') and
                 re.match(r'https://image\.tmdb\.org/t/p/w342/[\w.-]+$', item.get('poster') or '')]
    # Include the known titles' scores with their metadata. Low-end clients
    # don't need the longer search index for initial browsing.
    titles = source('catalog.js').lower() + pack(snapshot).lower() + pack(releases).lower()
    scores = [row for row in json.loads(source('ratings.json'))
              if row[0] in titles or any(name.lower() in titles for name in row[6:])]
    wecima_hosts = json.loads(source('api/wecima_hosts.json'))
    write('listings.js', 'const publishedListings = ' + pack(snapshot) + ';\n' +
          'const publishedWecimaHosts = ' + pack(wecima_hosts) + ';\n' +
          'const packagedRatings = ' + pack(scores) + ';\n' +
          'const packagedArtwork = ' + pack(pictures) + ';\n' +
          'const releasePortraits = ' + pack(portraits) + ';\n')

    # Keep all changes to the web entry points inside this independent build.
    app = source('app.js')
    app = replace(app, 'searches[provider](query, type),', 'PublicDirectory.search(provider, query, type),')
    app = replace(app, 'royaldramaDetail(first.url, AbortSignal.timeout(9000))', 'PublicPlayer.detail(first)')
    teardown = 'function teardownPlayerContent(root = dom.mainModal) {'
    app = replace(app, teardown, teardown + '\n    PublicPlayer.cancel();')
    start = app.index('async function openItem(')
    end = app.index('\n}', start)
    app = app[:start] + 'async function openItem(item, type, playNow) {\n    return PublicPlayer.open({...item, type}, playNow);' + app[end:]
    write('app.js', app)
    discovery = source('discovery.js')
    start = discovery.index('            const timeout = ', discovery.index('async function load('))
    end = discovery.index('            const incoming = ', start)
    discovery = discovery[:start] + '            const data = await PublicDirectory.fresh(source, path);\n' + discovery[end:]
    discovery = replace(discovery, 'row.items : [];', 'row.items : PublicDirectory.saved(source, section);')
    write('discovery.js', discovery)
    html = source('index.html').replace('Vortex', 'Lazyus')
    html = replace(html, '</head>', '    <link rel="stylesheet" href="/publisher.css">\n</head>')
    html = replace(html, '<script src="/app.js', '<script src="/listings.js"></script>\n    '
                   '<script src="/directory.js"></script>\n    <script src="/media.js"></script>\n    '
                   '<script src="/save.js"></script>\n    <script src="/episode-players.js"></script>\n    '
                   '<script src="/player.js"></script>\n    <script src="/app.js')

    html = re.sub(r'''onclick="copyToClipboard\('([a-zA-Z0-9]+)', this\)"''', r'data-copy="\1"', html)

    def version(match):
        path = match[2].lstrip('/')
        stamp = hashlib.sha256((PUBLIC / path).read_bytes()).hexdigest()[:12]
        return match[1] + '/' + path + '?v=' + stamp + '"'

    html = re.sub(r'((?:src|href)=")(/?[a-z0-9.-]+\.(?:js|css))(?:\?v=[\w.-]+)?"', version, html)
    write('index.html', html)
    print(f'{len(releases)} indexed releases, {sum(len(row) for s in snapshot.values() for row in s.values())} snapshot entries')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=HERE.parents[1])
    prepare(parser.parse_args().root.resolve())
