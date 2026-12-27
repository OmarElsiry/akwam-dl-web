"""Offline player checks for the public page layouts and CDN range handling."""
import asyncio
import json
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import HTTPException, Response
from starlette.requests import Request

from api import catalogue_players as players, egydead_index, faselhd_archive, faselhd_si, file_choices, index, streamtape
from api.browser_extractor import _metadata_request
from api.faselhd_api import add_fasel_player, title_identity
from api.public_catalogue import CatalogueUnavailable


def test_embed_metadata_capture_stops_before_reading_media():
    files = {}
    for path, kind in [('video.mp4?key=a%26b', 'media'), ('clip.ts', 'xhr'), ('init.mp4', 'fetch'),
                       ('part.m4s', 'fetch'), ('master.m3u8', 'xhr'), ('app.js', 'script')]:
        route = Mock()
        route.request.url = 'https://cdn.example/' + path
        route.request.resource_type = kind
        route.request.frame.url = 'https://player.example/embed'
        _metadata_request(route, files)
        if path in ('master.m3u8', 'app.js'):
            route.continue_.assert_called_once()
            route.abort.assert_not_called()
        else:
            route.abort.assert_called_once()
            route.continue_.assert_not_called()
    assert files == {'https://cdn.example/video.mp4?key=a%26b': 'https://player.example/embed'}


def test_akwam_direct_reads_only_the_selected_edition_and_closes_the_session(monkeypatch):
    primary = 'https://ak.sv/download/123/fixture'
    watch = primary.replace('/download/', '/watch/')
    media = 'https://s1.dl365s.com/fixture-720p.mp4?token=a%26b'
    calls = []

    class Session:
        def close(self):
            calls.append('closed')

    def resolve(url, quality, *, timeout):
        calls.append((url, quality, timeout))
        return Session(), media if url == watch else None, url

    monkeypatch.setattr(index.akwam, 'get_fresh_stream_url', resolve)
    response = Response()
    assert index.akwam_resolve_stream(primary, response, '720p', watch) == {'url': media, 'referer': watch}
    assert response.headers['cache-control'] == 'private, no-store'
    assert calls == [(primary, '720p', 3.5), 'closed', (watch, '720p', 3.5), 'closed']
    calls.clear()
    for bad, quality in [('https://other.example/download/123', '720p'), (primary, '720p extra'),
                         ('https://ak.sv@other.example/watch/123', '720p'), ('https://ak.sv/movie/123', '')]:
        with pytest.raises(HTTPException) as error:
            index.akwam_resolve_stream(bad, Response(), quality, watch)
        assert error.value.status_code in (400, 403)
    assert not calls
    with pytest.raises(HTTPException) as error:
        index.akwam_resolve_stream(primary, Response(), '720p', watch.replace('123', '456'))
    assert error.value.status_code == 502 and calls == [(primary, '720p', 7), 'closed']


def test_shahid_file_redirect_uses_the_playback_request(monkeypatch):
    source = 'https://mycima-my.com/?secure_stream=temporary'
    video = 'https://ednlink.cddn.space/watch/movie.mp4'
    body = b'\x00\x00\x00\x18ftypisom' + b'\x00' * 128

    def fetch(request):
        assert request.headers['range'] == 'bytes=0-8388607'
        assert request.headers['referer'] == 'https://shahid4u.fans/'
        if str(request.url) == source:
            return httpx.Response(302, headers={'Location': video})
        assert str(request.url) == video
        return httpx.Response(206, content=body, headers={
            'content-type': 'video/mp4', 'content-range': f'bytes 0-{len(body)-1}/{len(body)}'})

    req = index.ResolveEmbedRequest(url=source)
    result = asyncio.run(index.resolve_embed(req))
    assert result['url'] == source and result['ext'] == 'mp4'
    assert result['proxy_url'].startswith('/api/proxy-stream?')
    params = {k: v[0] for k, v in parse_qs(urlsplit(result['proxy_url']).query).items()}

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fetch), follow_redirects=True) as client:
            response = await index._player_response(client, params['url'], {
                'Range': 'bytes=0-', 'Referer': params['referer']})
            assert response.status_code == 206 and await response.aread() == body

    asyncio.run(check())


def test_shahid_public_player_and_portable_download(monkeypatch):
    src = 'https://mycima-my.com/?edn_player=temporary'
    other = 'https://mycima-my.com/?mycimafsd=adaptive'
    page = 'https://shahid4u.fans/مشاهدة-sample/'
    media = 'https://ednlink.cddn.space/watch/video.mp4'
    playlist = 'https://cdn.example/live/master.txt'

    def fetch(url, **kwargs):
        assert kwargs['headers']['Referer'] == 'https://shahid4u.fans/'
        assert not kwargs['follow_redirects']
        assert url in (src, other)
        video = (media if url == src else playlist).replace('/', r'\/')
        return httpx.Response(200, text=f'<script>const videoUrl = "{video}";</script>')

    monkeypatch.setattr(httpx, 'get', fetch)
    result = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=src, referer=page)))
    assert result['url'] == media and result['ext'] == 'mp4'
    assert result['proxy_url'].startswith('/api/proxy-stream?')
    groups = file_choices.file_groups({'servers': [other, src]}, page)

    async def inspect(url, headers, cookies):
        assert url in (media, playlist) and not cookies
        return [{'height': 532, 'bytes': '105000'}] if url == media else [{'variant': 720}]

    async def published(*args):
        return page, groups

    async def save(url, name, headers, cookies, height):
        assert url == playlist and height == 720
        return 'right player'

    monkeypatch.setattr(file_choices, 'inspect_media', inspect)
    monkeypatch.setattr(index, '_published_files', published)
    monkeypatch.setattr(index, 'download_media', save)
    # A selected HLS stream must not be replaced by the MP4 on the same host.
    link = file_choices.link('sahid4u', page, 0, other, '', 720)
    assert 'adaptive' not in link and 'temporary' not in link
    params = {k: v[0] for k, v in parse_qs(urlsplit(link).query).items()}
    params['height'] = int(params['height'])
    assert asyncio.run(index.download_title('sahid4u', **params)) == 'right player'
    with pytest.raises(HTTPException, match='Invalid player'):
        asyncio.run(index.download_title('sahid4u', **{**params, 'player': 'secure_stream'}))
    groups['720p'] = [(src, '')]
    files = asyncio.run(index.download_options('sahid4u', index.FileRequest(url=page)))
    assert [f['quality'] for f in files['qualities']] == ['720p']


@pytest.mark.parametrize('bad', [
    'https://mycima-my.com/?edn_player=', 'https://mycima-my.com/?edn_player=1&edn_player=2',
    'https://mycima-my.com/?edn_player=a&other=b', 'https://mycima-my.com/path?edn_player=1',
    'https://mycima-my.com@other.example/?edn_player=a', 'http://mycima-my.com/?edn_player=abc',
])
def test_no_unknown_player_request(monkeypatch, bad):
    monkeypatch.setattr(httpx, 'get', lambda *a, **kw: pytest.fail('Invalid request reached the network'))
    with pytest.raises(CatalogueUnavailable):
        players.shahid_media(bad)


@pytest.mark.parametrize('primary', ['playlist', 'error', 'timeout'])
def test_hgcloud_same_id_and_published_source(monkeypatch, primary):
    path = '/e/abc123abcd45'
    src = 'https://hgcloud.to' + path
    calls = []

    async def check(request):
        calls.append(str(request.url))

    def fetch(request):
        if len(calls) == 1:
            return httpx.Response(404)
        if len(calls) == 2:
            return httpx.Response(200, text="""
                <script>var links = null</script>
                <script>var links={"hls3":"https://media.example/hls3/a/master.txt",
                                   "hls2":"https://media.example/hls2/b/master.m3u8"};</script>""")
        assert request.headers['referer'] == players.HG_PLAYERS[-1] + path
        if len(calls) == 3:
            if primary == 'timeout':
                raise httpx.ReadTimeout('stalled playlist')
            if primary == 'error':
                return httpx.Response(200, text='<html>video expired</html>')
        return httpx.Response(200, text='#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nvideo.m3u8')

    original = httpx.AsyncClient
    monkeypatch.setattr(players, 'check_public_request', check)
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: original(transport=httpx.MockTransport(fetch), **kw))
    result = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=src)))
    expected = ['https://media.example/hls3/a/master.txt']
    if primary != 'playlist':
        expected.append('https://media.example/hls2/b/master.m3u8')
    assert calls == [origin + path for origin in players.HG_PLAYERS] + expected
    assert result['url'] == expected[-1]
    assert result['ext'] == 'm3u8' and result['proxy_url'].startswith('/api/hls-seg?')
    assert parse_qs(urlsplit(result['proxy_url']).query)['ref'] == [calls[1]]
    with pytest.raises(CatalogueUnavailable):
        asyncio.run(players.hg_media(src + '/more'))


@pytest.mark.parametrize('first_status', [200, 404])
def test_streamwish_uses_same_file_watch_page_and_checks_masters(monkeypatch, first_status):
    code = 'abc123abcd45'
    src = f'https://streamwish.fun/e/{code}'
    ref = f'https://streamwish.fun/{code}'
    primary = f'https://MiXeD.example/hls3/01/12345/{code}_n/master.txt?x=1'
    alternate = f'https://cdn.example/hls2/01/12345/{code}_n/master.m3u8'
    visits = []

    async def check(request):
        visits.append(str(request.url))

    def fetch(request):
        assert request.method == 'GET'
        if str(request.url) == ref:
            return httpx.Response(200, text=f"""
                <script>var links = null</script>
                <script>var links = {{"hls3":"https://bad.example/hls3/wrong_n/master.txt"}}</script>
                <script>var links = {{"hls2":"{alternate}", "hls3":"{primary}"}}</script>""")
        assert request.headers['referer'] == ref and request.headers['origin'] == 'https://streamwish.fun'
        if request.url.host == 'mixed.example':
            # A missing playlist and an HTML error page with HTTP 200 both require failover.
            return httpx.Response(first_status, text='<html>Unavailable</html>')
        assert str(request.url) == alternate
        return httpx.Response(200, text='#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nvideo.m3u8')

    original = httpx.AsyncClient
    monkeypatch.setattr(players, 'check_public_request', check)
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: original(transport=httpx.MockTransport(fetch), **kw))
    result = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=src)))
    assert visits == [ref, primary.replace('MiXeD', 'mixed'), alternate]
    assert result['ext'] == 'm3u8' and result['url'] == alternate
    assert parse_qs(urlsplit(result['proxy_url']).query) == {'ref': [ref], 'url': [alternate]}
    page = 'https://faselhd.online/fixture/'
    choices = file_choices.file_groups({'servers': ['https://vidara.to/e/a', src]}, page)
    assert choices[''][0][0] == src
    assert 'host=streamwish.fun' in file_choices.link('faselhd', page, 0, src, '', 720)


@pytest.mark.parametrize('bad', ['http://streamwish.fun/e/abc123abcd45',
                                'https://streamwish.fun.evil.example/e/abc123abcd45',
                                'https://name@streamwish.fun/e/abc123abcd45',
                                'https://streamwish.fun/e/abc123abcd45/more'])
def test_streamwish_rejects_invalid_players(bad):
    with pytest.raises(CatalogueUnavailable):
        asyncio.run(players.streamwish_media(bad))


FASEL_PAGE = 'https://www.faselhd.si/series/example-123/season-2/episode-6/'
FASEL_PLAY = faselhd_si.ORIGIN + '/api/play/tv/123/2/6'
FASEL_PLAYER = 'https://vidcore.io/tv/123/2/6?sub=ar&theme=FF6A3D'
FASEL_REF = FASEL_PLAYER.replace('vidcore.io', 'vidcore.to')
MOVIE_PAGE = 'https://www.faselhd.si/movie/example-456/'
MOVIE_WATCH = 'https://www.faselhd.si/watch/example-456/'
MOVIE_PLAY = faselhd_si.ORIGIN + '/api/play/movie/456'
MOVIE_PLAYER = 'https://vidcore.io/movie/456?sub=ar&theme=FF6A3D'
MOVIE_REF = MOVIE_PLAYER.replace('vidcore.io', 'vidcore.to')
FASEL_CDN = 'https://moon.goldenkite.top/vd/abcdefghijklmnop/'
FASEL_MASTER = FASEL_CDN + 'master.m3u8?s=temporary'
FASEL_VARIANT = FASEL_CDN + '720.m3u8?s=temporary'


def test_fasel_index_matches_title_year_and_exact_episode(monkeypatch, tmp_path):
    path = tmp_path / 'players.json'
    path.write_text(json.dumps([{
        'title': 'Example', 'year': '2019', 'path': '/series/example-123/',
        'players': {'season-2/episode-6/': FASEL_PLAYER,
                    'season-2/episode-7/': FASEL_PLAYER,
                    'season-2/episode-8/': FASEL_PLAYER.replace('vidcore.io', 'other.example')}
    }]))
    monkeypatch.setattr(faselhd_si, 'INDEX_PATH', path)
    monkeypatch.setattr(faselhd_si, '_series', lambda *args: None)
    faselhd_si._index.cache_clear()
    try:
        detail = {'title': 'مسلسل Example مترجم — الموسم 2 الحلقة 6', 'type': 'episode',
                  'url': 'https://faselhd.online/مسلسل-example-الموسم-2-الحلقة-6-مترجمة/',
                  'year': '2019', 'id': 8, 'servers': [], 'server_status': 'available'}
        add_fasel_player(add_fasel_player(detail))
        assert [s['embed_url'] for s in detail['servers']] == [FASEL_PAGE]
        assert faselhd_si._index()[1] == {FASEL_PAGE: FASEL_PLAYER}
        assert not faselhd_si.find_episode('Example', '2018', 2, 6)
        assert not faselhd_si.find_episode('Example', '2019', 2, 7)
        assert not faselhd_si.find_episode('Other', '2019', 2, 6)
        assert not add_fasel_player(dict(detail, servers=[], server_status='locked'))['servers']
    finally:
        faselhd_si._index.cache_clear()


def test_fasel_series_requires_unique_local_title_and_year(monkeypatch):
    row = {'title': 'مثال', 'en': 'Example', 'type': 'مسلسل', 'year': 2019, 'url': '/series/example-123/'}
    items = [dict(row, year=2020), dict(row, type='فيلم'), dict(row, en='Example 2'),
             dict(row, url='https://evil.example/series/example-123/'), dict(row, url='//host/series/a-123/')]

    def fetch(url, **kwargs):
        assert url == faselhd_si.ORIGIN + '/api/search/suggest'
        assert not kwargs['follow_redirects']
        return httpx.Response(200, json={'items': items}, request=httpx.Request('GET', url))

    monkeypatch.setattr(httpx, 'get', fetch)
    for extra, expected in [(None, None), (row, FASEL_PAGE), (dict(row, url='/series/remake-345/'), None)]:
        if extra:
            items.append(extra)
        faselhd_si._series.cache_clear()
        assert faselhd_si.find_episode('example', '2019', 2, 6) == expected
    faselhd_si._series.cache_clear()
    monkeypatch.setattr(httpx, 'get', lambda *args, **kwargs: (_ for _ in ()).throw(httpx.ReadTimeout('slow')))
    assert faselhd_si.find_episode('example', '2019', 2, 6) is None


@pytest.fixture
def fasel_http(monkeypatch):
    responses = {
        MOVIE_WATCH: f'<link rel="canonical" href="{MOVIE_PAGE}">'
                     '<div id="player" data-type="movie" data-id="456" data-url="/movie/example-456/"></div>',
        MOVIE_PLAY: {'lines': [
            {'configured': True, 'origins': ['https://vidcore.io'], 'url': FASEL_PLAYER},
            {'configured': True, 'origins': ['https://vidcore.io'], 'url': MOVIE_PLAYER},
        ]},
        FASEL_PAGE: f'<link rel="canonical" href="{FASEL_PAGE}">'
                    '<div id="player" data-type="tv" data-id="123" data-s="2" data-e="6"></div>',
        FASEL_PLAY: {'lines': [
            {'configured': True, 'url': 'https://other.example/stream'},
            {'configured': True, 'origins': ['https://vidcore.io'], 'url': FASEL_PLAYER}
        ]},
        FASEL_MASTER: '#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1234567,RESOLUTION=1280x720\n720.m3u8?s=temporary\n',
        FASEL_VARIANT: '#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:6,\npart.m4s\n#EXT-X-ENDLIST\n',
        FASEL_CDN + 'init.mp4': b'\x00\x00\x00\x18ftypisom',
        FASEL_CDN + 'part.m4s': b'\x00\x00\x00\x08moof',
    }

    async def check(request):
        assert str(request.url) in responses

    async def capture(player, page):
        if page == MOVIE_WATCH:
            assert player == MOVIE_PLAYER
            return faselhd_si.Source(FASEL_MASTER, responses[FASEL_MASTER], MOVIE_REF)
        assert page == FASEL_PAGE and player == FASEL_PLAYER
        return faselhd_si.Source(FASEL_MASTER, responses[FASEL_MASTER], FASEL_REF)

    def fetch(request):
        if request.url.path.startswith('/api/'):
            assert request.headers['referer'] == (MOVIE_WATCH if str(request.url) == MOVIE_PLAY else FASEL_PAGE)
        if request.url.host == 'moon.goldenkite.top':
            assert request.headers['referer'] in (FASEL_REF, MOVIE_REF)
        value = responses[str(request.url)]
        if isinstance(value, bytes):
            return httpx.Response(200, content=value, headers={'content-type': 'video/mp4'})
        return httpx.Response(200, json=value) if isinstance(value, dict) else httpx.Response(200, text=value)

    from api import media_files
    original = httpx.AsyncClient
    for module in (index, faselhd_si, media_files):
        monkeypatch.setattr(module, 'check_public_request', check)
    monkeypatch.setattr(faselhd_si, '_capture', capture)
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: original(transport=httpx.MockTransport(fetch), **kw))
    faselhd_si._sources.clear()
    yield responses
    faselhd_si._sources.clear()


@pytest.mark.parametrize('page', [FASEL_PAGE, MOVIE_WATCH])
def test_fasel_direct_returns_only_the_existing_master(fasel_http, monkeypatch, page):
    async def unexpected(*args):
        pytest.fail('Direct playback must not prefetch any rendition or segment')

    monkeypatch.setattr(index, '_fasel_rendition', unexpected)
    response = Response()
    req = index.ResolveEmbedRequest(url=page, direct_first=True, preload_playlists=True)
    data = asyncio.run(index.resolve_embed(req, response))
    assert data['direct_url'] == FASEL_MASTER
    assert data['url'] == data['proxy_url'] == index._fasel_playlist_url(page)
    assert list(data['playlists']) == [data['proxy_url']]
    assert 'temporary' not in data['download_url'] and 'temporary' not in data['proxy_url']
    assert response.headers['cache-control'] == 'private, no-store'


def test_fasel_uses_current_episode_stream(fasel_http):
    result = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=FASEL_PAGE)))
    assert result['ext'] == 'm3u8' and result['url'] == result['proxy_url']
    assert parse_qs(urlsplit(result['proxy_url']).query) == {'page': [FASEL_PAGE], 'height': ['0']}
    assert result['download_url'].startswith('/api/download/faselhd/episode?')
    assert 'temporary' not in str(result)
    assert 'playlists' not in result
    master = asyncio.run(index.faselhd_playlist(FASEL_PAGE))
    assert b'/api/faselhd/playlist?' in master.body and b'height=720' in master.body
    assert b'temporary' not in master.body
    # A different worker must be able to open this rendition independently.
    faselhd_si._sources.clear()
    response = asyncio.run(index.faselhd_playlist(FASEL_PAGE, 720))
    assert response.body.count(b'/api/hls-seg?') == 2
    preload = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=FASEL_PAGE, preload_playlists=True)))
    assert preload['playlists'] == {result['proxy_url']: master.body.decode(),
                                    index._fasel_playlist_url(FASEL_PAGE, 720): response.body.decode()}
    assert 'temporary' not in str(preload)
    with pytest.raises(HTTPException, match='no longer available'):
        asyncio.run(index.faselhd_playlist(FASEL_PAGE, 480))
    request = Request({'type': 'http', 'headers': []})
    url = FASEL_CDN + 'part.m4s'
    response = asyncio.run(index.hls_segment(url, request, FASEL_REF))
    assert response.headers['content-type'] == 'video/mp4'
    assert response.headers['x-content-type-options'] == 'nosniff'
    assert response.body == fasel_http[url]
    fasel_http[url] += b'0' * 64000

    async def stream():
        response = await index.hls_segment(url, request, FASEL_REF)
        assert b''.join([part async for part in response.body_iterator]) == fasel_http[url]

    asyncio.run(stream())
    for invalid in [b'\x00\x00\x15\xef\xbf\xbdmoof', b'<html>gone</html>']:
        fasel_http[url] = invalid
        assert asyncio.run(index.hls_segment(url, request, FASEL_REF)).status_code == 422


@pytest.mark.parametrize('invalid', [b'<html>Offline</html>', b'\x00\x00\x00\x08moof' + b'0' * 65536,
                                    b'#EXTM3U\n#EXTINF:6,\npart.m4s\n'])
def test_fasel_preload_keeps_regular_playlist_url_when_rendition_is_unavailable(fasel_http, invalid):
    fasel_http[FASEL_VARIANT] = invalid
    result = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=FASEL_PAGE, preload_playlists=True)))
    assert list(result['playlists']) == [result['proxy_url']]
    assert index._fasel_playlist_url(FASEL_PAGE, 720) in result['playlists'][result['proxy_url']]


def test_fasel_file_inspects_media_after_init(fasel_http):
    page = 'https://faselhd.online/fixture/'
    groups = file_choices.file_groups({'servers': [FASEL_PAGE, 'https://ok.ru/videoembed/125']}, page)
    assert groups[''][0][0] == FASEL_PAGE
    groups = {'': groups[''][:1]}
    options = asyncio.run(file_choices.inspect_choices('faselhd', page, 12, groups, index._file_source))
    assert len(options) == 1 and options[0]['quality'] == '720p'
    assert 'host=www.faselhd.si' in options[0]['url'] and 'temporary' not in options[0]['url']

    async def download():
        result = await index.faselhd_file(FASEL_PAGE, height=720)
        assert result.headers['content-disposition'].startswith('attachment;')
        assert b''.join([part async for part in result.body_iterator]) == (
            fasel_http[FASEL_CDN + 'init.mp4'] + fasel_http[FASEL_CDN + 'part.m4s'])

    asyncio.run(download())
    fasel_http[FASEL_CDN + 'part.m4s'] = b'<html>Expired file</html>'
    assert asyncio.run(file_choices.inspect_choices('faselhd', page, 12, groups, index._file_source)) == []


@pytest.mark.parametrize('fault', ['wrong_page', 'wrong_episode', 'unlisted', 'origin', 'redirect',
                                   'different_episode', 'extra_query', 'insecure', 'wrong_frame', 'foreign_cdn'])
def test_fasel_rejects_unmatched_or_external_stream(fasel_http, fault, monkeypatch):
    line = fasel_http[FASEL_PLAY]['lines'][1]
    if fault == 'wrong_episode':
        fasel_http[FASEL_PAGE] = fasel_http[FASEL_PAGE].replace('data-e="6"', 'data-e="7"')
    elif fault == 'wrong_page':
        fasel_http[FASEL_PAGE] = fasel_http[FASEL_PAGE].replace(FASEL_PAGE, FASEL_PAGE + '?other')
    elif fault == 'unlisted':
        line['configured'] = False
    elif fault == 'origin':
        line['origins'] = ['https://example.com']
    elif fault == 'redirect':
        line['url'] = FASEL_PLAYER.replace('vidcore.io', 'vidcore.io.evil.example')
    elif fault == 'insecure':
        line['url'] = FASEL_PLAYER.replace('https:', 'http:')
    elif fault == 'extra_query':
        line['url'] += '&url=https://other.example'
    elif fault == 'different_episode':
        line['url'] = FASEL_PLAYER.replace('/2/6?', '/2/7?')
    elif fault == 'foreign_cdn':
        fasel_http[FASEL_MASTER] = fasel_http[FASEL_MASTER].replace('720.m3u8', 'https://other.example/720.m3u8')
    else:
        async def capture(*args):
            return faselhd_si.Source(FASEL_MASTER, fasel_http[FASEL_MASTER], FASEL_REF.replace('/2/6?', '/2/1?'))
        monkeypatch.setattr(faselhd_si, '_capture', capture)
    with pytest.raises(CatalogueUnavailable):
        asyncio.run(faselhd_si.playlist(FASEL_PAGE))


@pytest.mark.parametrize('path', ['embed-abcd.html', 'e/abcd.html', 'e/abcd'])
def test_public_uqload_redirect_and_packed_source(monkeypatch, path):
    src = 'https://uqload.cx/' + path
    final = 'https://uqload.vc/embed-abcd.html'
    called = []

    def get(client, url):
        called.append(url)
        if url == src:
            return httpx.Response(302, headers={'location': final}, request=httpx.Request('GET', url))
        assert url == final
        markup = """<script>eval(function(p,a,c,k,e,d){}('0:[{1:"https://cdn.uqload.vc/master.m3u8"}]',36,2,'sources|file'.split('|'),0,{}))</script>"""
        return httpx.Response(200, text=markup, request=httpx.Request('GET', url))

    monkeypatch.setattr(httpx.Client, 'get', get)
    assert players.uqload_media(src) == ('https://cdn.uqload.vc/master.m3u8', final)
    assert called == [src, final]
    for bad in ('https://example.com/embed-abcd.html', 'https://uqload.vc/embed-other.html'):
        called.clear()
        final = bad
        with pytest.raises(CatalogueUnavailable):
            players.uqload_media(src)
        assert called == [src]


@pytest.mark.parametrize('dest,requested,expected', [
    ('video', 'bytes=50-', 'bytes=50-8388657'), ('video', 'bytes=4-8', 'bytes=4-8'),
    ('video', 'bytes=-32', 'bytes=-32'), ('document', 'bytes=50-', 'bytes=50-'),
])
def test_relay_bounds_only_open_ended_browser_playback(dest, requested, expected):
    request = Request({'type': 'http', 'headers': [(b'sec-fetch-dest', dest.encode()),
                                                  (b'range', requested.encode())]})
    assert index._browser_range(request) == expected


def test_retry_ignored_or_incorrect_range_without_reading_the_whole_movie():
    calls = []
    url = 'https://ednlink.cddn.space/watch/example.mp4'

    def fetch(req):
        calls.append(req.headers['range'])
        if len(calls) == 1:
            return httpx.Response(200, headers={'content-length': '1000000000'})
        value = 'bytes 0-5/16' if len(calls) == 2 else 'bytes 10-15/16'
        return httpx.Response(206, headers={'content-range': value}, content=b'abcdef')

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fetch)) as client:
            response = await index._player_response(client, url, {'Range': 'bytes=10-'})
            assert response.status_code == 206 and await response.aread() == b'abcdef'
            assert calls == ['bytes=10-8388617'] * 3
            with pytest.raises(HTTPException, match='requested range'):
                await index._player_response(client, url, {'Range': 'bytes=6-11'})
            assert calls[3:] == ['bytes=6-11'] * 3
            await index._player_response(client, 'https://cdn.example/movie.mp4', {'Range': 'bytes=10-'})
            assert calls[6:] == ['bytes=10-']

    asyncio.run(check())


@pytest.mark.parametrize('status,headers,expected', [
    (503, {}, 2), (504, {}, 2), (502, {}, 2), (503, {'Retry-After': '60'}, 1), (403, {}, 1), (404, {}, 1)
])
def test_retry_transient_player_errors_only(status, headers, expected):
    calls = []

    def fetch(request):
        calls.append(request.headers['range'])
        if len(calls) == 1:
            return httpx.Response(status, headers=headers)
        return httpx.Response(206, content=b'xyz', headers={'Content-Range': 'bytes 6-8/10'})

    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fetch)) as client:
            response = await index._player_response(
                client, 'https://mycima-my.com/?secure_stream=temporary', {'Range': 'bytes=6-8'})
            assert response.status_code == (206 if expected == 2 else status)
            assert calls == ['bytes=6-8'] * expected

    asyncio.run(check())


def test_fasel_release_identity():
    page = {'title': 'مسلسل Sample مترجم — الموسم 3 الحلقة 5', 'server_status': 'available',
            'type': 'episode', 'year': '2022', 'url': 'https://faselhd.online/مسلسل-sample-الموسم-3-الحلقة-5-13/'}
    assert title_identity(page) == ('Sample', '2022', 3, 5)
    for change in [dict(server_status='locked'), dict(year=''), dict(type='movie'),
                   dict(url=page['url'].replace('-5-', '-15-')), dict(url='https://other.example/movie/'),
                   dict(title=page['title'].replace('مترجم', 'مدبلج'))]:
        assert not title_identity({**page, **change})
    movie = {**page, 'title': 'فيلم Sample 2022 مترجم اون لاين', 'type': 'movie',
             'url': 'https://faselhd.online/فيلم-sample-2022-مترجم-10/'}
    assert title_identity(movie) == ('Sample', '2022', None, None)
    assert not title_identity({**movie, 'year': '2020'})


def test_exact_alternate_checks_title_year_type_and_episode(monkeypatch):
    url = 'https://egydead.ca/titles/100/sample'
    item = dict(type='series', year='2022', name='Sample', url=url)
    matches = [item]
    server = {'url': 'https://egybestvid.com/embed-sample.html'}
    detail = {'title': 'Sample · S3 E5', 'servers': [server, {'url': 'https://other.example/watch'}]}
    calls = []
    monkeypatch.setattr(egydead_index, 'search', lambda _: matches)
    monkeypatch.setattr(egydead_index, 'watch', lambda u: calls.append(u) or detail)
    exact = egydead_index.exact_player
    assert not exact('Sample', '2020', 3, 5)
    assert not exact('Sample', '2022')
    assert not exact('Another Sample', '2022', 3, 5)
    matches.append(item)
    assert not exact('Sample', '2022', 3, 5)
    matches.pop()
    assert not calls
    other = exact('Sample', '2022', 3, 5)
    assert other['source'] == 'egydead' and other['servers'] == [server]
    assert calls == [url + '/season/3/episode/5']
    assert not exact('Sample', '2022', 3, 6)
    assert not exact('Sample', '2022', 4, 5)
    detail['servers'] = [{'url': 'https://other.example/watch'}]
    assert not exact('Sample', '2022', 3, 5)


@pytest.mark.parametrize('status', ['available', 'partial'])
def test_fasel_episodes_stay_on_faselhd_when_every_player_fails(monkeypatch, status):
    page = 'https://faselhd.online/مسلسل-sample-الموسم-3-الحلقة-5-مترجمة/'
    detail = {'url': page, 'title': 'مسلسل Sample مترجم — الموسم 3 الحلقة 5',
              'type': 'episode', 'year': '2022', 'server_status': status,
              'servers': [{'embed_url': 'https://cdn.example/offline.mp4'}]}

    async def get_detail(*args):
        return detail

    async def offline(*args):
        return []

    monkeypatch.setattr(index, 'faselhd_post_detail', get_detail)
    monkeypatch.setattr(file_choices, 'inspect_media', offline)
    monkeypatch.setattr(egydead_index, 'exact_player', lambda *args: pytest.fail('Unexpected EgyDead lookup'))
    req = index.FileRequest(url=page)
    assert asyncio.run(index.download_options('faselhd', req)) == {'qualities': []}
    assert asyncio.run(index.faselhd_alternate(req)) == {'alternate': None}


@pytest.mark.parametrize('status', ['available', 'partial', 'locked'])
def test_fasel_movie_files_never_change_provider(monkeypatch, status):
    page = 'https://faselhd.online/فيلم-sample-2022-مترجم-10/'
    original = 'https://cdn.example/file.mp4'
    native = {'url': page, 'title': 'فيلم Sample 2022 مترجم', 'type': 'movie', 'year': '2022',
              'server_status': status, 'servers': [{'url': original}]}

    async def detail(*args):
        return native

    async def inspect(media, headers, cookies):
        return [{'height': 720}] if media == original else []

    def unexpected(*args):
        pytest.fail('Unexpected EgyDead lookup')

    monkeypatch.setattr(index, 'faselhd_post_detail', detail)
    for name in ('search', 'watch', 'exact_player'):
        monkeypatch.setattr(egydead_index, name, unexpected)
    monkeypatch.setattr(file_choices, 'inspect_media', inspect)
    req = index.FileRequest(url=page)
    if status != 'locked':
        row, = asyncio.run(index.download_options('faselhd', req))['qualities']
        assert row['url'].startswith('/api/download/title/faselhd?')
    native['servers'] = [] if status == 'locked' else [{'url': 'https://cdn.example/removed.mp4'}]
    assert asyncio.run(index.download_options('faselhd', req)) == {'qualities': []}
    assert asyncio.run(index.faselhd_alternate(req)) == {'alternate': None}


def test_fasel_movie_index_is_consistent():
    rows = json.loads(faselhd_si.MOVIE_INDEX.read_text(encoding='utf-8'))
    movies, players = faselhd_si._movie_index()
    assert len(rows) == len(movies) == len(players) > 0
    assert len({(m.title.casefold(), m.year) for m in movies.values()}) == len(rows)
    for movie in movies.values():
        assert faselhd_si.MOVIE.fullmatch(movie.page)
        assert faselhd_si.WATCH.fullmatch(movie.watch)
        assert faselhd_si.find_movie(movie.title, movie.year) == movie.watch
        assert faselhd_si._matching_player(players[movie.watch], faselhd_si._player_key(movie.watch))


def test_fasel_movie_requires_one_matching_release(monkeypatch):
    monkeypatch.setattr(faselhd_archive, '_discover', lambda *args: None)
    row = {'title': 'مثال', 'en': 'Example', 'type': 'فيلم', 'year': 2022, 'url': '/movie/example-456/'}
    items = [dict(row, year=2019, url='/movie/old-321/'), dict(row, en='Example 2'),
             dict(row, type='مسلسل'), dict(row, url='https://elsewhere.example/movie/example-456/'),
             dict(row, url='//external.example/'), dict(row, url='/movie/example-456/?url=x')]
    detail = {'title': 'فيلم Example 2022 مترجم', 'type': 'movie', 'year': '2022', 'id': 7,
              'url': 'https://faselhd.online/فيلم-example-2022-مترجم-7/', 'server_status': 'available'}
    monkeypatch.setattr(faselhd_si, '_suggestions', lambda title: items)
    try:
        for new, expected in [(None, None), (row, MOVIE_WATCH), (dict(row, url='/movie/example-789/'), None)]:
            if new:
                items.append(new)
            faselhd_si._movie_matches.cache_clear()
            assert faselhd_si.find_movie('Example', '2022') == expected
            result = add_fasel_player(add_fasel_player(dict(detail, servers=[])))
            assert [s['embed_url'] for s in result['servers']] == ([expected] if expected else [])
            for changes in [{'server_status': 'locked'}, {'year': '2023'}, {'title': 'فيلم Example 2022 مدبلج'}]:
                assert add_fasel_player(dict(detail, servers=[], **changes))['servers'] == []
    finally:
        faselhd_si._movie_matches.cache_clear()


@pytest.mark.parametrize('fault', ['none', 'series', 'sequel', 'year', 'page', 'watch', 'ambiguous', 'label'])
def test_fasel_anime_alias_requires_a_confirmed_movie_release(monkeypatch, fault):
    title = 'Kidou Example: Senkou'
    suggestion = {'type': 'أنمي', 'title': 'Example Movie', 'year': 2021, 'url': '/movie/example-456/'}
    data = {'@type': 'Movie', 'name': 'Example Movie', 'datePublished': '2021-06-11',
            'url': MOVIE_PAGE, 'alternateName': ['Kidō Example: Senkō', '別名']}
    watch = '/watch/example-456/#play'
    rows = [suggestion, dict(suggestion, year=2026, title='Example Movie 2', url='/movie/sequel-789/')]
    if fault == 'series':
        suggestion['url'] = '/series/example-456/'
    elif fault == 'sequel':
        data['alternateName'] = ['Kidō Example: Senkō 2']
    elif fault == 'year':
        data['datePublished'] = '2026-01-01'
    elif fault == 'page':
        data['url'] = MOVIE_PAGE + '?other=1'
    elif fault == 'watch':
        watch = '/watch/example-789/'
    elif fault == 'ambiguous':
        rows.append(dict(suggestion, url='/movie/other-123/'))
    elif fault == 'label':
        data['@type'] = 'TVSeries'

    def get(url, **kwargs):
        assert url == MOVIE_PAGE and not kwargs['follow_redirects']
        return httpx.Response(200, request=httpx.Request('GET', url), text=f'''
            <link rel="canonical" href="{MOVIE_PAGE}">
            <a class="js-watch" href="{watch}">Play</a>
            <script type="application/ld+json">{json.dumps(data)}</script>''')

    monkeypatch.setattr(faselhd_si, '_suggestions', lambda term: rows)
    monkeypatch.setattr(httpx, 'get', get)
    faselhd_si._movie_matches.cache_clear()
    try:
        expected = MOVIE_WATCH if fault == 'none' else None
        assert faselhd_si.find_movie(title, '2021') == expected
        assert faselhd_si.find_movie(title, '2020') is None
    finally:
        faselhd_si._movie_matches.cache_clear()


def test_fasel_movie_search_and_direct_link(monkeypatch):
    from api import faselhd_api
    movie = faselhd_si.Movie('Example', '2022', MOVIE_PAGE, '')
    monkeypatch.setattr(faselhd_si, '_movie_index', lambda: ({MOVIE_PAGE: movie}, {MOVIE_WATCH: MOVIE_PLAYER}))
    cards = []
    monkeypatch.setattr(faselhd_api, '_matching_cards', lambda term, page: cards)
    api = faselhd_api.FaselhdAPI()
    card, = api.search('example')
    assert card['source'] == 'faselhd' and card['slug'] == MOVIE_PAGE
    assert api.get_post_detail(0, card['slug'])['servers'][0]['embed_url'] == MOVIE_WATCH
    assert api.search(MOVIE_PAGE)[0]['url'] == MOVIE_PAGE
    cards.append({'name': 'فيلم Example 2 2022 مترجم', 'type': 'movie'})
    assert api.search('example') == [card, *cards]
    cards.append({'name': card['name'] + ' اون لاين', 'type': 'movie'})
    assert api.search('example') == [cards[1], cards[0]]
    assert api.search('example', page=2) == cards
    file_choices.check_title('faselhd', MOVIE_PAGE)
    for invalid in (MOVIE_WATCH, MOVIE_PLAYER, MOVIE_PAGE + '?url=bad',
                    MOVIE_PAGE.replace('.si/', '.si.evil.example/')):
        with pytest.raises(HTTPException):
            file_choices.check_title('faselhd', invalid)


@pytest.mark.parametrize('fault', ['canonical', 'type', 'id', 'page', 'player', 'external', 'tv'])
def test_fasel_movie_rejects_a_different_player(fasel_http, fault):
    if fault in ('player', 'external', 'tv'):
        line = fasel_http[MOVIE_PLAY]['lines'][-1]
        line['url'] = {'player': MOVIE_PLAYER.replace('456', '457'), 'tv': FASEL_PLAYER,
                       'external': MOVIE_PLAYER.replace('vidcore.io', 'vidcore.io.evil.example')}[fault]
    else:
        old, new = {'canonical': (MOVIE_PAGE, MOVIE_WATCH), 'type': ('data-type="movie"', 'data-type="tv"'),
                    'id': ('data-id="456"', 'data-id="457"'), 'page': ('data-url="/movie/', 'data-url="/bogus/')}[fault]
        fasel_http[MOVIE_WATCH] = fasel_http[MOVIE_WATCH].replace(old, new)
    with pytest.raises(CatalogueUnavailable):
        asyncio.run(faselhd_si.playlist(MOVIE_WATCH))


def test_fasel_movie_uses_movie_routes_and_downloads(fasel_http):
    req = index.ResolveEmbedRequest(url=MOVIE_WATCH, referer=MOVIE_PAGE, preload_playlists=True)
    result = asyncio.run(index.resolve_embed(req))
    assert result['proxy_url'] == index._fasel_playlist_url(MOVIE_WATCH, 0)
    assert index._fasel_playlist_url(MOVIE_WATCH, 720) in result['playlists']
    assert result['download_url'].startswith('/api/download/faselhd/movie?')
    assert parse_qs(urlsplit(result['download_url']).query)['page'] == [MOVIE_WATCH]

    async def download():
        response = await index.faselhd_movie_file(MOVIE_WATCH, height=720)
        assert response.headers['content-disposition'].startswith('attachment;')
        assert b''.join([chunk async for chunk in response.body_iterator]) == (
            fasel_http[FASEL_CDN + 'init.mp4'] + fasel_http[FASEL_CDN + 'part.m4s'])

    asyncio.run(download())
    for endpoint, value in [(index.faselhd_file, MOVIE_WATCH), (index.faselhd_movie_file, FASEL_PAGE),
                            (index.faselhd_movie_file, MOVIE_PAGE), (index.faselhd_movie_file, MOVIE_PLAYER)]:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(endpoint(value))
        assert exc.value.status_code == 400


@pytest.mark.parametrize('failure', ['expired', 'unavailable', 'removed_quality'])
def test_fasel_movie_download_refresh_is_bounded_and_preserves_quality(fasel_http, monkeypatch, failure):
    sessions = []
    capture = faselhd_si._capture

    async def record(player, page):
        sessions.append((player, page))
        return await capture(player, page)

    async def download(media, filename, headers, cookies, *, height):
        assert media == FASEL_MASTER and filename == 'Example' and height == 720
        if failure == 'removed_quality':
            raise HTTPException(422, 'This quality is no longer available')
        if failure == 'unavailable' or len(sessions) == 1:
            raise HTTPException(502, 'Media host rejected the file request')
        return 'attachment'

    monkeypatch.setattr(faselhd_si, '_capture', record)
    monkeypatch.setattr(index, 'download_media', download)
    result = index.faselhd_movie_file(MOVIE_WATCH, 'Example', 720)
    if failure == 'expired':
        assert asyncio.run(result) == 'attachment'
    else:
        with pytest.raises(HTTPException) as error:
            asyncio.run(result)
        assert error.value.status_code == (422 if failure == 'removed_quality' else 502)
    assert sessions == [(MOVIE_PLAYER, MOVIE_WATCH)] * (1 if failure == 'removed_quality' else 2)


def test_fasel_archive_only_adds_checked_embeds(monkeypatch):
    rows = json.loads(faselhd_archive.INDEX.read_text(encoding='utf-8'))
    index_rows = faselhd_archive._index()
    assert 0 < len(rows) == len(index_rows)
    for row in rows:
        assert faselhd_archive.find_movie(row['title'], row['year']) == row['mirror']
    row = rows[0]
    item = dict(title=f"فيلم {row['title']} {row['year']} مترجم", year=row['year'], type='movie',
                url='https://faselhd.online/فيلم-sample-1/', server_status='available', id=1)
    monkeypatch.setattr(faselhd_si, 'find_movie', lambda *args: None)
    monkeypatch.setattr(faselhd_archive, '_discover', lambda *args: None)
    detail = add_fasel_player(add_fasel_player(dict(item, servers=[])))
    assert [s['embed_url'] for s in detail['servers']] == [row['mirror']]
    for changed in [dict(title=item['title'].replace(row['title'], row['title'] + ' 2')),
                    dict(title=item['title'].replace('مترجم', 'مدبلج')),
                    dict(year='1990'), dict(server_status='locked')]:
        assert not add_fasel_player(dict(item, servers=[], **changed))['servers']


def test_fasel_archive_opens_only_its_verified_public_movie(monkeypatch):
    from api import faselhd_api
    row = json.loads(faselhd_archive.INDEX.read_text(encoding='utf-8'))[0]
    page = row['page']
    monkeypatch.setattr(faselhd_api, '_matching_cards', lambda *args: [])
    monkeypatch.setattr(faselhd_si, 'movies', lambda *args, **kwargs: [])
    api = index.faselhd
    assert faselhd_archive.public_listing(row['title'], row['year']) == page
    assert faselhd_archive.public_listing(row['title'], '1800') is None
    card, = api.search(row['title'])
    assert card['url'] == page and card['source'] == 'faselhd'
    assert not api.search(row['title'] + ' Part 2')
    assert not api.search(row['title'], page=2)
    detail, = api.search(page)
    assert detail == api.get_post_detail(0, page)
    assert detail['title'] == card['name'] and detail['url'] == card['slug']
    assert [s['embed_url'] for s in detail['servers']] == [row['mirror']]
    assert asyncio.run(index._published_files('faselhd', page, 0)) == (page, {'': [(row['mirror'], '')]})
    missing = faselhd_archive.ORIGIN + '/video/watch-not-listed-2025-translated/'
    assert not api.search(missing) and api.get_post_detail(0, missing) is None
    with pytest.raises(HTTPException) as error:
        asyncio.run(index._published_files('faselhd', missing, 0))
    assert error.value.status_code == 404
    for invalid in [row['embed'], row['mirror'], page + '?v=other', page.replace('.com/', '.com.evil.example/')]:
        with pytest.raises(HTTPException):
            file_choices.check_title('faselhd', invalid)


def test_fasel_locked_page_remains_closed_and_links_only_to_a_separate_public_release(monkeypatch):
    from api import faselhd_api
    from faselhd_api_regression_check import response

    row = json.loads(faselhd_archive.INDEX.read_text(encoding='utf-8'))[0]
    slug = 'فيلم-example-1-مترجم'
    title = f"فيلم {row['title']} {row['year']} مترجم"

    def get(url, **kwargs):
        return response(f'''<meta property="og:url" content="{url}">
            <h1>{title}</h1>
            <div class="video-attr"><span class="attr">تاريخ الإصدار</span>
            <span class="text">{row['year']}</span></div>
            <section data-watch-player data-player-locked="true">
            <button class="cinema-server" data-embed="100"></button></section>''', url)

    def unexpected(*args, **kwargs):
        pytest.fail('The locked page must not make any player or discovery request')

    monkeypatch.setattr(faselhd_api, 'safe_get', get)
    monkeypatch.setattr(faselhd_api, 'safe_post', unexpected)
    monkeypatch.setattr(faselhd_archive, '_discover', unexpected)
    monkeypatch.setattr(faselhd_si, 'find_movie', unexpected)
    detail = index.faselhd.get_post_detail(0, slug)
    assert detail['server_status'] == 'locked' and not detail['servers'] and not detail['downloads']
    assert detail['public_listing'] == row['page'] != detail['url']
    title = title.replace('مترجم', 'مدبلج')
    assert 'public_listing' not in index.faselhd.get_post_detail(0, slug)


def test_fasel_archive_discovery_rechecks_new_public_titles_only(monkeypatch):
    calls = []
    mirror = 'https://mp4plus.space/embed-123456789abc.html'

    def verify(title, year, client, *, deadline):
        assert not client.follow_redirects and deadline > 0
        calls.append((title, year))
        if year != '2025':
            raise TimeoutError()
        return {'mirror': mirror}

    monkeypatch.setattr(faselhd_archive, 'verify', verify)
    monkeypatch.setattr(faselhd_si, 'find_movie', lambda *args: None)
    faselhd_archive._discover.cache_clear()
    item = dict(title='فيلم New Release 2025 مترجم', year='2025', type='movie',
                url='https://faselhd.online/فيلم-sample-1/', server_status='available', id=1)
    try:
        for changed in [dict(server_status='locked'), dict(year='2024'),
                        dict(title='فيلم New Release 2025 مدبلج')]:
            assert not add_fasel_player(dict(item, servers=[], **changed))['servers']
        assert not calls
        for _ in range(2):
            detail = add_fasel_player(dict(item, servers=[]))
            assert [s['embed_url'] for s in detail['servers']] == [mirror]
        assert calls == [('New Release', '2025')]
        assert faselhd_archive.find_movie('New Release', '2024', discover=True) is None
        assert calls[-1] == ('New Release', '2024')
    finally:
        faselhd_archive._discover.cache_clear()


@pytest.mark.parametrize('fault', ['missing', 'ambiguous', 'wrong_title', 'wrong_page', 'wrong_embed', 'wrong_host'])
def test_fasel_archive_rejects_other_releases(fault):
    from api.faselhd_archive import verify
    page = faselhd_archive.ORIGIN + '/video/watch-example-2022-faselplus-1080p-translated/'
    frame = faselhd_archive.ORIGIN + '/embed/123/'
    player = 'https://w.aflamy.pro/albaplayer/example-2022'
    mirror = 'https://mp4plus.space/embed-123456789abc.html'
    title = 'فيلم Example 2022 مترجم'
    canonical = f'<link rel="canonical" href="{page}">'
    mock = {
        '/': f'<a href="{page}">{title}</a>',
        page: canonical + f'<h1>{title}</h1><iframe src="{frame}"></iframe>',
        frame: canonical + f'<title>{title}</title><iframe src="{player}"></iframe>',
        player: f'<title>{title} – جودة WEB-DL</title><iframe src="{mirror}"></iframe>',
    }

    def fetch(request):
        key = '/' if request.url.path == '/' else str(request.url)
        return httpx.Response(200, text=mock[key])

    with httpx.Client(transport=httpx.MockTransport(fetch)) as client:
        assert verify('Example', '2022', client)['mirror'] == mirror
        if fault == 'missing':
            mock['/'] = ''
        elif fault == 'ambiguous':
            mock['/'] += mock['/'].replace('1080p', '720p')
        elif fault == 'wrong_title':
            mock[player] = mock[player].replace('2022', '2023')
        elif fault == 'wrong_page':
            mock[frame] = mock[frame].replace(page, page + 'another/')
        elif fault == 'wrong_embed':
            mock[page] = mock[page].replace(frame, 'https://evil.example/embed/123/')
        else:
            mock[player] = mock[player].replace('mp4plus.space', 'mp4plus.space.evil.example')
        with pytest.raises(ValueError):
            verify('Example', '2022', client)


def test_streamtape_browser_uses_matching_redirect_without_opening_video(monkeypatch):
    page = 'https://streamtape.cc/e/fixture123'
    player_file = 'https://streamtape.cc/get_video?id=fixture123&key=a%26b'
    req = index.ResolveEmbedRequest(url=page, direct_first=True)

    async def source(url):
        assert url == page
        return target

    async def unexpected(*args):
        pytest.fail('The server must not open a video during direct resolution')

    monkeypatch.setattr(streamtape, '_source', source)
    monkeypatch.setattr(streamtape, '_video_url', unexpected)
    target = player_file
    data = asyncio.run(index.resolve_embed(req))
    assert data.pop('direct_url') == player_file
    assert data == asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=page)))
    for target in (player_file.replace('fixture123', 'fixture999'), player_file + '&id=other',
                   player_file.replace('streamtape.cc', 'other.example')):
        # Invalid browser targets keep the original same-file relay available.
        assert asyncio.run(index.resolve_embed(req)) == data


def test_streamtape_requires_matching_player_and_media(monkeypatch):
    monkeypatch.setattr(streamtape, '_sources', streamtape.OrderedDict())
    file_id = 'example123456'
    embed = 'https://streamtape.cc/e/' + file_id
    source = 'https://123.tapecontent.net/radosgw/' + file_id + '/media'
    link = 'https://streamtape.cc/get_video?id=' + file_id
    redirect = source
    content = b'\x00\x00\x00\x18ftypisom'
    opened = []

    async def read(url):
        assert url == embed
        opened.append(url)
        await asyncio.sleep(0)
        return link

    async def check(request):
        assert str(request.url) in (link, source)

    def fetch(request):
        assert request.headers['referer'] == embed and request.headers['range'] == 'bytes=0-65535'
        if str(request.url) == link:
            return httpx.Response(302, headers={'location': redirect})
        return httpx.Response(206, content=content, headers={'content-type': 'video/mp4'})

    original = httpx.AsyncClient
    monkeypatch.setattr(streamtape, '_source', read)
    monkeypatch.setattr(streamtape, 'check_public_request', check)
    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: original(transport=httpx.MockTransport(fetch), **kw))
    decoded = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=embed)))
    assert decoded['ext'] == 'mp4'
    assert decoded['url'] == decoded['proxy_url'] and source not in str(decoded)
    assert parse_qs(urlsplit(decoded['proxy_url']).query) == {'url': [embed]}
    assert decoded['download_url'].startswith('/api/download/faselhd/streamtape?')
    assert parse_qs(urlsplit(decoded['download_url']).query) == {'page': [embed]}
    assert not opened

    async def simultaneous():
        return await asyncio.gather(streamtape.media(embed), streamtape.media(embed))

    assert asyncio.run(simultaneous()) == [source, source]
    assert opened == [embed]
    streamtape.expire(embed, 'older')
    assert asyncio.run(streamtape.media(embed)) == source and opened == [embed]
    streamtape.expire(embed, source)
    assert embed not in streamtape._sources
    streamtape._sources.clear()
    for invalid in (source.replace('123.', 'bad.'), source.replace('.net', '.net.other.example'),
                    source.replace('https:', 'http:'), source.replace(file_id, 'another')):
        redirect = invalid
        with pytest.raises(CatalogueUnavailable):
            asyncio.run(streamtape.media(embed))
    redirect = source
    content = b'<html>Not available</html>'
    with pytest.raises(CatalogueUnavailable):
        asyncio.run(streamtape.media(embed))
    with pytest.raises(CatalogueUnavailable):
        asyncio.run(streamtape.media(embed + '?url=bad'))
    with pytest.raises(CatalogueUnavailable):
        asyncio.run(streamtape._video_url(embed, file_id, link + 'wrong'))


@pytest.mark.parametrize('host', ['vidara.so', 'vidaraa.cc', 'vidara.to'])
def test_fasel_vidara_published_embed_uses_its_own_origin(host, monkeypatch):
    from curl_cffi import requests as cffi_requests
    from api.video_resolver import VideoResolver
    page = f'https://{host}/e/abc123abcd45'
    media = 'https://media.example/video/master.m3u8'
    calls = []

    def post(url, **kwargs):
        calls.append(url)
        assert kwargs['headers']['Referer'] == page
        assert kwargs['json']['filecode'] == 'abc123abcd45'
        assert not kwargs['allow_redirects']
        return httpx.Response(200, json={'streaming_url': media})

    monkeypatch.setattr(cffi_requests, 'post', post)
    resolver = VideoResolver()
    assert resolver._resolve_vidara(page).url == media
    assert resolver._resolve_vidara(page.replace(host, host + '.other.example')) is None
    if host != 'vidara.to':
        for invalid in (page + '?file=123', page + '/more', page.replace('https:', 'http:')):
            assert resolver._resolve_vidara(invalid) is None
    assert calls == [f'https://{host}/api/stream']


@pytest.mark.parametrize('problem', ['initial_timeout', 'expired', 'still_offline'])
def test_streamtape_download_renews_before_starting_an_attachment(monkeypatch, problem):
    page = 'https://streamtape.cc/e/example123456'
    opened = []
    monkeypatch.setattr(streamtape, '_sources', streamtape.OrderedDict())

    async def resolve(player):
        opened.append(player)
        if problem == 'still_offline' or (problem == 'initial_timeout' and len(opened) == 1):
            raise TimeoutError()
        return 'media-' + str(len(opened))

    async def validate(player, file_id, link):
        assert player == page and file_id == 'example123456'
        return 'https://cdn.example/' + link

    async def download(media, filename, headers, cookies, *, height=None):
        assert headers['Referer'] == page and not height and filename == 'Movie'
        if media.endswith('media-1'):
            raise HTTPException(502, 'Expired file')
        return media

    monkeypatch.setattr(streamtape, '_source', resolve)
    monkeypatch.setattr(streamtape, '_video_url', validate)
    monkeypatch.setattr(index, 'download_media', download)
    result = index.faselhd_streamtape_file(page, 'Movie')
    if problem == 'still_offline':
        with pytest.raises(HTTPException) as error:
            asyncio.run(result)
        assert error.value.status_code == 504
    else:
        assert asyncio.run(result) == 'https://cdn.example/media-2'
    assert opened == [page, page]


def test_streamtape_seek_reopens_the_same_file_on_expiry(monkeypatch):
    page = 'https://streamtape.cc/e/example123456'
    base = 'https://123.tapecontent.net/radosgw/example123456/'
    links = [base + 'original', base + 'fresh']
    visits = []

    async def media(url, expired=None):
        assert url == page
        assert expired == (links[0] if visits else None)
        return links[len(visits)]

    def serve(request):
        assert request.headers['referer'] == page and request.headers['origin'] == 'https://streamtape.cc'
        assert request.headers['range'] == 'bytes=65000-65535'
        visits.append(str(request.url))
        if len(visits) == 1:
            return httpx.Response(403)
        return httpx.Response(206, content=b'x' * 536, headers={'content-range': 'bytes 65000-65535/90000',
                                                                 'content-type': 'video/mp4'})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
            response = await index._player_response(client, page, {'Range': 'bytes=65000-65535'})
            assert response.status_code == 206 and await response.aread() == b'x' * 536

    monkeypatch.setattr(streamtape, 'media', media)
    asyncio.run(run())
    assert visits == links


def test_fasel_movie_title_separators_preserve_subtitles_and_numbers(monkeypatch):
    movie = faselhd_si.Movie('Example: Two', '2022', MOVIE_PAGE, '')
    monkeypatch.setattr(faselhd_si, '_movie_index', lambda: ({MOVIE_PAGE: movie}, {MOVIE_WATCH: MOVIE_PLAYER}))
    monkeypatch.setattr(faselhd_si, '_movie_matches', lambda *args: ())
    assert faselhd_si.find_movie('Example Two', '2022') == MOVIE_WATCH
    assert faselhd_si.find_movie('Example – Two', '2022') == MOVIE_WATCH
    for other in ('Example', 'Example 2', 'Example Two: Encore'):
        assert not faselhd_si.find_movie(other, '2022')
