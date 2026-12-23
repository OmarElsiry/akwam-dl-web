"""Offline checks for downloadable editions. Replace the provider or HTTP transport only."""
import asyncio
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import HTTPException

from api import file_choices as files, index, media_files, mywecima


TITLE = "https://w13.royal-drama.com/watch.php?vid=show1"
BASE = "https://cdn.example/v/"
TEST_MP4 = b"\0\0\0\x18ftypisom" + b"\0" * 40
PACKET = b"\x47" + b"x" * 187
MASTER = b"""#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="external",NAME="audio",URI="audio.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=1920x1080,AUDIO="external"
separate.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=1280x720
high.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=400000,RESOLUTION=854x480
low.m3u8
"""
VOD = b"#EXTM3U\n#EXTINF:5,\nclip.ts\n#EXT-X-ENDLIST\n"


@pytest.fixture
def cdn(monkeypatch):
    content = {"master.m3u8": MASTER, "high.m3u8": VOD.replace(b"clip.ts", b"hd.ts"),
               "low.m3u8": VOD, "hd.ts": PACKET * 5, "clip.ts": PACKET * 3,
               "bad.mp4": b"<html>File not found</html>"}

    def fetch(request):
        assert request.url.host == "cdn.example"
        name = request.url.path.removeprefix("/v/")
        assert name in content, name
        return httpx.Response(200, content=content[name])

    monkeypatch.setattr(media_files, "media_client", lambda *_: httpx.AsyncClient(
        transport=httpx.MockTransport(fetch)))
    return content


def read(response):
    async def collect():
        return b"".join([part async for part in response.body_iterator])
    return asyncio.run(collect())


def test_check_resolutions_and_reject_unavailable_rendition(cdn):
    options = asyncio.run(media_files.inspect_media(BASE + "master.m3u8", {}))
    assert [f["variant"] for f in options] == [720, 480]
    response = asyncio.run(media_files.download_media(BASE + "master.m3u8", "Episode", {}, height=480))
    assert response.headers["content-type"] == "video/mp2t"
    assert read(response) == cdn["clip.ts"]
    for unavailable in (1080, 360):
        with pytest.raises(HTTPException, match="quality"):
            asyncio.run(media_files.download_media(BASE + "master.m3u8", "Episode", {}, height=unavailable))


@pytest.mark.parametrize("bad", [
    b"<html>Sign in</html>", VOD.replace(b"#EXT-X-ENDLIST", b""),
    VOD.replace(b"#EXTINF", b'#EXT-X-KEY:METHOD=AES-128,URI="private.key"\n#EXTINF'),
    VOD.replace(b"clip.ts", b"bad.mp4"),
])
def test_never_advertise_a_non_downloadable_variant(cdn, bad):
    cdn["low.m3u8"] = bad
    options = asyncio.run(media_files.inspect_media(BASE + "master.m3u8", {}))
    assert [f["height"] for f in options] == [720]
    with pytest.raises(HTTPException):
        asyncio.run(media_files.download_media(BASE + "master.m3u8", "Test", {}, height=480))


def test_download_choice_refreshes_title_retries_only_matching_resolution(cdn, monkeypatch):
    calls = []

    async def detail(url):
        assert url == TITLE
        calls.append(url)
        players = [BASE + "one.mp4", BASE + "two.mp4"]
        return {"servers": [
            {"url": u + "?session=" + str(len(calls)), "quality": "720p"} for u in players
        ] + [{"url": BASE + "three.mp4", "name": "Server · 480p"}]}

    monkeypatch.setattr(index, "royaldrama_detail_ep", detail)
    cdn.update({"one.mp4": TEST_MP4, "two.mp4": TEST_MP4 + b"two", "three.mp4": TEST_MP4 + b"three"})
    result = asyncio.run(index.download_options("royaldrama", index.FileRequest(url=TITLE)))
    hd, sd = result["qualities"]
    assert hd["quality"] == "720p" and sd["quality"] == "480p"
    assert "session" not in hd["url"] and "cdn.example%2F" not in hd["url"]
    url = urlsplit(hd["url"])
    assert url.path == "/api/download/title/royaldrama"
    params = {k: v[0] for k, v in parse_qs(url.query).items()}
    monkeypatch.setattr(index, "SESSION_STORE", {})
    cdn["one.mp4"] = b"<html>expired</html>"
    response = asyncio.run(index.download_title("royaldrama", **params, filename="فيلم / Title"))
    assert len(calls) == 2
    assert "attachment;" in response.headers["content-disposition"]
    assert "%D9" in response.headers["content-disposition"]
    assert read(response) == cdn["two.mp4"]
    cdn["two.mp4"] = b"{}"
    with pytest.raises(HTTPException, match="No file"):
        asyncio.run(index.download_title("royaldrama", **params))


def test_unlabelled_hosts_are_checked_separately_and_never_swapped(cdn, monkeypatch):
    mirrors = ["https://movies.example/embed/" + str(n) for n in range(6)]
    mirrors.extend(["https://mp4plus.org/a", "https://www.mp4upload.com/b"])

    async def detail(url):
        return {"servers": mirrors}

    async def resolve(target, page):
        assert page == TITLE
        name = {"mp4plus.org": "small", "www.mp4upload.com": "large"}[urlsplit(target).hostname]
        return BASE + name + ".mp4", {}, [], "480p" if name == "small" else "720p"

    monkeypatch.setattr(index, "royaldrama_detail_ep", detail)
    monkeypatch.setattr(index, "_file_source", resolve)
    cdn.update({"large.mp4": TEST_MP4 + b"large", "small.mp4": TEST_MP4 + b"small"})
    result = asyncio.run(index.download_options("royaldrama", index.FileRequest(url=TITLE)))
    assert [file["quality"] for file in result["qualities"]] == ["720p", "480p"]
    link = urlsplit(result["qualities"][0]["url"])
    params = {k: v[0] for k, v in parse_qs(link.query).items()}
    assert read(asyncio.run(index.download_title("royaldrama", **params))) == cdn["large.mp4"]
    mirrors.pop()
    with pytest.raises(HTTPException, match="no longer available"):
        asyncio.run(index.download_title("royaldrama", **params))


def test_copied_playlist_uses_exact_variant(cdn, monkeypatch):
    async def detail(url):
        return {"direct_urls": [BASE + "master.m3u8?temporary=sensitive"]}

    monkeypatch.setattr(index, "royaldrama_detail_ep", detail)
    result = asyncio.run(index.download_options("royaldrama", index.FileRequest(url=TITLE)))
    assert [r["quality"] for r in result["qualities"]] == ["720p", "480p"]
    path = result["qualities"][1]["url"]
    assert "sensitive" not in path
    params = {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
    params["height"] = int(params["height"])
    assert params["height"] == 480
    assert read(asyncio.run(index.download_title("royaldrama", **params))) == cdn["clip.ts"]


def test_mp4_uses_real_track_or_leaves_quality_unlisted(cdn):
    tkhd = bytearray(92)
    tkhd[:8] = b"\x00\x00\x00\x5ctkhd"
    tkhd[-8:-6] = (1280).to_bytes(2, "big")
    tkhd[-4:-2] = (536).to_bytes(2, "big")
    cdn["file.mp4"] = TEST_MP4 + tkhd
    assert asyncio.run(media_files.inspect_media(BASE + "file.mp4", {}))[0]["height"] == 536
    cdn["file.mp4"] = TEST_MP4
    assert asyncio.run(media_files.inspect_media(BASE + "file.mp4", {}))[0]["height"] is None
    with pytest.raises(HTTPException):
        asyncio.run(media_files.inspect_media(BASE + "bad.mp4", {}))


@pytest.mark.parametrize("provider,url", [
    ("akwam", "https://akwam.ss.example.com/movie/1/test"),
    ("akwam", "https://akwam.ss:8000/episode/1"),
    ("egydead", "https://egg.example/video/1"),
    ("sahid4u", "https://127.0.0.1/film/title"),
    ("royaldrama", "https://w13.royal-drama.com/watch.php?vid=a&next=http://example.com"),
    ("wecima", "https://myweciima.cam@other.example/watch.php?vid=1"),
    ("faselhd", "https://faselhd.online/%00?redirect=other"),
    ("other", TITLE),
])
def test_reject_non_catalogue_input(provider, url):
    with pytest.raises(HTTPException) as invalid:
        asyncio.run(index.download_options(provider, index.FileRequest(url=url)))
    assert invalid.value.status_code == 400


def test_akwam_links_never_export_an_intermediate_page_and_keep_gaps(monkeypatch):
    def get_qualities(url):
        if url.endswith("/2"):
            raise ValueError("no files")
        return [
            {"quality": "1080p", "download_url": "https://akwam.ss/download/8/title", "size": "1 GB"},
            {"quality": "720p", "watch_url": "https://akwam.ss/watch/9/title"},
            {"quality": "480p", "link_id": "https://ads.example/download/8/title"},
        ]

    monkeypatch.setattr(index.akwam, "get_qualities", get_qualities)
    episodes = [{"url": "https://akwam.ss/episode/" + str(n), "name": "E" + str(n)} for n in range(1, 4)]
    result = asyncio.run(index.bulk_resolve(index.BulkResolveRequest(urls=episodes)))["results"]
    assert [r["available"] for r in result] == [True, False, True]
    assert result[0]["quality"] == "720p" and len(result[0]["qualities"]) == 2
    assert all(link.startswith("/api/akwam-stream?url=") and "&download=" in link
               for row in result for link in row["download_links"])


def test_prior_wecima_titles_keep_video_id():
    for old, new in mywecima.PREVIOUS.items():
        url = old + "/watch.php?vid=x34"
        files.check_title("wecima", url)
        assert mywecima.owns(url)
        assert mywecima._watch_link(url, url) == new + "/watch.php?vid=x34"
