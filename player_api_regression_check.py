"""Offline player checks for the public page layouts and CDN range handling."""
import asyncio
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import HTTPException

from api import catalogue_players as players, file_choices, index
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


def test_public_uqload_redirect_and_packed_source(monkeypatch):
    src = 'https://uqload.cx/embed-abcd.html'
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
