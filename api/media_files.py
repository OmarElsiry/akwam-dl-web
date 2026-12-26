"""Stream video attachments without saving a whole movie in memory or on disk."""
import asyncio
import ipaddress
import re
import socket
from urllib.parse import quote, urlsplit

import httpx
import m3u8
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

CHUNK = 64 * 1024
MAX_PLAYLIST = 4 * 1024 * 1024
MIME = {'mp4': 'video/mp4', 'webm': 'video/webm', 'mkv': 'video/x-matroska', 'ts': 'video/mp2t'}


def attachment(title, extension):
    """RFC 5987 filename with a safe ASCII fallback for Arabic titles."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', '_', title or '').strip('. ')
    name = re.sub(r'\.(mp4|mkv|webm|ts|m3u8)$', '', name, flags=re.I)
    name = name.encode('utf-8')[:200].decode('utf-8', 'ignore') or 'video'
    return f"""attachment; filename="video.{extension}"; filename*=UTF-8''{quote(name, safe='')}.{extension}"""


async def check_public_request(request):
    """Check each outbound request including redirects and playlist children."""
    url = request.url
    if url.scheme not in ('http', 'https') or url.userinfo or not url.host:
        raise HTTPException(400, 'Invalid media URL')
    try:
        addresses = await asyncio.get_running_loop().getaddrinfo(
            url.host, url.port or 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise HTTPException(502, 'Media server is unreachable') from exc
    ips = [ipaddress.ip_address(entry[4][0]) for entry in addresses]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise HTTPException(403, 'Private media addresses are not allowed')


def media_client(headers, cookies):
    jar = httpx.Cookies()
    for cookie in cookies or []:
        domain = cookie.get('domain') or cookie.get('host')
        if domain and cookie.get('name'):
            jar.set(cookie['name'], str(cookie.get('value', '')), domain=domain,
                    path=cookie.get('path') or '/')
    return httpx.AsyncClient(
        follow_redirects=True, max_redirects=5, cookies=jar,
        headers={**headers, 'Accept-Encoding': 'identity'},
        timeout=httpx.Timeout(15, read=45),
        event_hooks={'request': [check_public_request]},
    )


def file_type(chunk, url=''):
    if chunk[4:8] in (b'ftyp', b'styp', b'moof', b'moov', b'mdat', b'free'):
        return 'mp4'
    if chunk.startswith(b'\x1aE\xdf\xa3'):
        return 'webm' if b'webm' in chunk[:128] or urlsplit(url).path.lower().endswith('.webm') else 'mkv'
    if len(chunk) > 376 and chunk[0] == chunk[188] == chunk[376] == 0x47:
        return 'ts'
    return None


def mp4_fragment(chunk):
    # In a single-file fMP4 playlist the first byte range after the init
    # box can begin with a segment index, before the movie fragment box.
    return chunk[4:8] in (b'styp', b'sidx', b'moof', b'emsg', b'prft')


async def _open(client, url, range_value=None):
    if urlsplit(url).scheme not in ('http', 'https'):
        raise HTTPException(502, 'Unsupported media location')
    headers = {'Range': range_value} if range_value else {}
    response = await client.send(client.build_request('GET', url, headers=headers), stream=True)
    error = None
    if response.status_code not in (200, 206):
        error = 'Media host rejected the file request'
    elif response.status_code == 206:
        match = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+|\*)', response.headers.get('content-range', ''), re.I)
        if not match:
            error = 'Missing or invalid media range'
        else:
            start, end, size = match.groups()
            length = response.headers.get('content-length')
            if (int(end) < int(start) or (size != '*' and int(end) >= int(size))
                    or (length and length != str(int(end) - int(start) + 1))
                    or (range_value and range_value != f'bytes={start}-{end}')
                    or (not range_value and (start != '0' or size != str(int(end) + 1)))):
                error = 'Host only returned part of the video'
    elif range_value:
        error = 'Media host ignored the requested range'
    if error:
        await response.aclose()
        raise HTTPException(502, error)
    return response


async def _read_chunks(response):
    """Signal a broken transfer if the host stops short of the advertised bytes."""
    expected = response.headers.get('content-length')
    if response.status_code == 206:
        start, end = response.headers['content-range'].split(' ')[1].split('/')[0].split('-')
        expected = int(end) - int(start) + 1
    total = 0
    async for block in response.aiter_bytes(CHUNK):
        total += len(block)
        yield block
    if expected is not None and not response.headers.get('content-encoding') and total != int(expected):
        raise httpx.RemoteProtocolError('Incomplete media transfer')


async def _playlist(response, first, chunks):
    body = bytearray(first)
    async for part in chunks:
        body.extend(part)
        if len(body) > MAX_PLAYLIST:
            raise HTTPException(502, 'Playlist is too large')
    text = body.decode('utf-8-sig', errors='replace').lstrip()
    if not text.startswith('#EXTM3U'):
        raise HTTPException(502, 'Expected a video playlist')
    try:
        return m3u8.loads(text, uri=str(response.url))
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise HTTPException(502, 'Invalid video playlist') from exc


def _variants(playlist):
    # Separate audio tracks would produce a silent download.
    external = {m.group_id for m in playlist.media if m.type == 'AUDIO' and m.uri}
    variants = [v for v in playlist.playlists if v.stream_info.audio not in external]
    if not variants:
        raise HTTPException(422, 'This stream has separate audio tracks')
    return variants


def _height(variant):
    dimensions = variant.stream_info.resolution
    return dimensions[1] if dimensions else None


async def _vod_parts(client, playlist, height=None):
    # Follow a bounded number of nested masters. Only use variants with
    # embedded audio, since concatenating a video-only track loses sound.
    for _ in range(3):
        if not playlist.is_variant:
            break
        variants = _variants(playlist)
        if height:
            variants = [v for v in variants if _height(v) == height]
            if not variants:
                raise HTTPException(422, 'This quality is no longer available')
            height = None
        best = max(variants, key=lambda v: v.stream_info.bandwidth or 0)
        response = await _open(client, best.absolute_uri)
        try:
            playlist = await _playlist(response, b'', _read_chunks(response))
        finally:
            await response.aclose()
    if height:
        raise HTTPException(422, 'This quality is no longer available')
    if not playlist.is_endlist or not playlist.segments or len(playlist.segments) > 20000:
        raise HTTPException(422, 'Only complete on-demand playlists can be saved')
    if any(key and key.method != 'NONE' for key in playlist.keys):
        raise HTTPException(422, 'This stream is available for playback only')
    init = playlist.segments[0].init_section
    resources = [init] if init else []
    for segment in playlist.segments:
        if segment.discontinuity or segment.gap_tag or segment.init_section != init:
            raise HTTPException(422, 'This playlist cannot be joined into a single file')
        resources.append(segment)
    parts = []
    previous_end = None
    for resource in resources:
        url = resource.absolute_uri
        byte_range = None
        if resource.byterange:
            match = re.fullmatch(r'(\d{1,18})(?:@(\d{1,18}))?', resource.byterange)
            if not match or int(match[1]) < 1:
                raise HTTPException(502, 'Invalid playlist range')
            length, offset = match.groups()
            start = int(offset) if offset else previous_end
            if start is None or (not offset and parts[-1][0] != url):
                raise HTTPException(502, 'Incomplete playlist range')
            previous_end = start + int(length)
            byte_range = f'bytes={start}-{previous_end - 1}'
        else:
            previous_end = None
        parts.append((url, byte_range))
    return parts, init is not None


def _mp4_height(first):
    """Read only complete track headers in the first chunk. Some files store them at the end."""
    for match in re.finditer(b'tkhd', first):
        start = match.start() - 4
        if start < 0 or start + 92 > len(first):
            continue
        length = int.from_bytes(first[start:start + 4], 'big')
        if length != {0: 92, 1: 104}.get(first[start + 8]) or start + length > len(first):
            continue
        end = start + length
        width = int.from_bytes(first[end - 8:end - 6], 'big')
        height = int.from_bytes(first[end - 4:end - 2], 'big')
        if 100 <= width <= 16384 and 100 <= height <= 8640:
            return height
    return None


async def _check_variant(client, playlist, height):
    """A master alone does not guarantee a complete, downloadable rendition."""
    try:
        parts, has_init = await _vod_parts(client, playlist, height)
        # The fMP4 init box can survive after media fragments have expired.
        result = {}
        for index, part in enumerate(parts[:2 if has_init else 1]):
            response = await _open(client, *part)
            try:
                block = await anext(_read_chunks(response), b'')
                kind = file_type(block, str(response.url))
                if index == 1:
                    if not mp4_fragment(block):
                        return None
                elif not kind:
                    return None
                elif kind == 'mp4' and not height:
                    result['height'] = _mp4_height(block)
            finally:
                await response.aclose()
        return {'height': height, 'variant': height} if height else result
    except (HTTPException, httpx.HTTPError, ValueError):
        return None


async def inspect_media(url, headers, cookies=None):
    """Find file dimensions or selectable HLS variants without downloading a movie."""
    async with media_client(headers, cookies) as client:
        response = await _open(client, url)
        try:
            chunks = _read_chunks(response)
            first = await anext(chunks, b'')
            if first.lstrip(b'\xef\xbb\xbf \t\r\n').startswith(b'#EXTM3U'):
                playlist = await _playlist(response, first, chunks)
                heights = set()
                if playlist.is_variant:
                    heights = {_height(v) for v in _variants(playlist) if 0 < (_height(v) or 0) <= 8640}
                candidates = sorted(heights, reverse=True)[:10] or [None]
                files = []
                for i in range(0, len(candidates), 2):
                    checked = await asyncio.gather(*(
                        _check_variant(client, playlist, h) for h in candidates[i:i+2]))
                    files.extend(x for x in checked if x is not None)
                if not files:
                    raise HTTPException(422, 'No downloadable quality on this host')
                return files
            kind = file_type(first, str(response.url))
            if not kind:
                raise HTTPException(502, 'No downloadable video on this host')
            return [{'height': _mp4_height(first) if kind == 'mp4' else None,
                     'bytes': response.headers.get('content-length')}]
        finally:
            await response.aclose()


async def download_media(url, title, headers, cookies=None, *, height=None):
    """Validate the first bytes before committing a successful file response."""
    client = media_client(headers, cookies)
    response = None
    try:
        response = await _open(client, url)
        chunks = _read_chunks(response)
        first = await anext(chunks, b'')
        parts = []
        if first.lstrip(b'\xef\xbb\xbf \t\r\n').startswith(b'#EXTM3U'):
            playlist = await _playlist(response, first, chunks)
            await response.aclose()
            parts, _ = await _vod_parts(client, playlist, height)
            response = await _open(client, *parts[0])
            chunks = _read_chunks(response)
            first = await anext(chunks, b'')
        elif height:
            raise HTTPException(422, 'This stream quality is no longer available')
        ext = file_type(first, str(response.url))
        if not ext:
            raise HTTPException(502, 'Host returned a page or unsupported file instead of video')
    except BaseException as exc:
        if response is not None:
            await response.aclose()
        await client.aclose()
        if isinstance(exc, (httpx.HTTPError, httpx.InvalidURL, ValueError)):
            raise HTTPException(502, 'Could not fetch video from the media host') from exc
        raise

    async def body():
        try:
            yield first
            async for block in chunks:
                yield block
            for target, byte_range in parts[1:]:
                segment = await _open(client, target, byte_range)
                try:
                    iterator = _read_chunks(segment)
                    head = await anext(iterator, b'')
                    if not head or head.lstrip(b'\xef\xbb\xbf \t\r\n').startswith((b'<', b'{', b'#EXTM3U')):
                        raise IOError('Invalid media segment')
                    yield head
                    async for block in iterator:
                        yield block
                finally:
                    await segment.aclose()
        finally:
            await response.aclose()
            await client.aclose()

    out = {'Content-Disposition': attachment(title, ext), 'Cache-Control': 'no-store',
           'X-Content-Type-Options': 'nosniff'}
    if not parts and 'content-length' in response.headers and not response.headers.get('content-encoding'):
        out['Content-Length'] = response.headers['content-length']
    return StreamingResponse(body(), media_type=MIME[ext], headers=out)
