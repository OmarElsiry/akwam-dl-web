"""Offline player checks for the public page layouts and CDN range handling."""
import asyncio
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import HTTPException

from api import catalogue_players as players, egydead_index, file_choices, index
from api.faselhd_api import title_identity
from api.public_catalogue import CatalogueUnavailable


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
        return page, groups, {}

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


def test_hgcloud_same_id_and_published_source(monkeypatch):
    path = '/e/abc123abcd45'
    src = 'https://hgcloud.to' + path
    calls = []

    def fetch(url, **kwargs):
        calls.append(url)
        assert not kwargs['follow_redirects']
        if len(calls) == 1:
            return httpx.Response(404)
        return httpx.Response(200, text="""
            <script>var links = null</script>
            <script>var links={"hls3":"https://media.example/hls3/a/master.txt"};</script>""")

    monkeypatch.setattr(httpx, 'get', fetch)
    result = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=src)))
    assert calls == [origin + path for origin in players.HG_PLAYERS]
    assert result['ext'] == 'm3u8' and result['proxy_url'].startswith('/api/hls-seg?')
    assert parse_qs(urlsplit(result['proxy_url']).query)['ref'] == [calls[-1]]
    with pytest.raises(CatalogueUnavailable):
        players.hg_media(src + '/more')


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


def test_fasel_native_download_wins_and_backup_reports_real_origin(monkeypatch):
    page = 'https://faselhd.online/فيلم-sample-2022-مترجم-10/'
    other = 'https://egydead.ca/titles/100/sample'
    original = 'https://cdn.example/file.mp4'
    native = {'url': page, 'title': 'فيلم Sample 2022 مترجم', 'type': 'movie', 'year': '2022',
              'server_status': 'available', 'servers': [{'url': original}]}
    calls = []

    async def detail(*args):
        return native

    def backup(*args):
        calls.append(args)
        return {'source': 'egydead', 'url': other, 'servers': [{'url': 'https://egybestvid.com/embed-sample.html'}]}

    async def inspect(media, headers, cookies):
        return [{'height': 720}] if media == original or 'playlist' in media else []

    async def resolve(url, page):
        if page == other:
            return 'https://cdn.example/playlist.m3u8', {}, [], None
        return url, {}, [], None

    monkeypatch.setattr(index, 'faselhd_post_detail', detail)
    monkeypatch.setattr(index, '_file_source', resolve)
    monkeypatch.setattr(egydead_index, 'exact_player', backup)
    monkeypatch.setattr(file_choices, 'inspect_media', inspect)
    req = index.FileRequest(url=page)
    row, = asyncio.run(index.download_options('faselhd', req))['qualities']
    assert row['url'].startswith('/api/download/title/faselhd?') and not calls
    native['servers'] = [{'url': 'https://cdn.example/removed.mp4'}]
    row, = asyncio.run(index.download_options('faselhd', req))['qualities']
    assert calls == [('Sample', '2022', None, None)]
    assert row['source'] == 'egydead' and row['url'].startswith('/api/download/title/egydead?')
    assert parse_qs(urlsplit(row['url']).query)['url'] == [other]
    native['server_status'] = 'locked'
    assert asyncio.run(index.faselhd_alternate(req)) == {'alternate': None}
    assert len(calls) == 1
