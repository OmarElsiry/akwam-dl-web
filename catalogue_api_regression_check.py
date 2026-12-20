"""Offline public catalogue coverage. Only the upstream HTTP transport is replaced."""
import asyncio
import json
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from api import egydead_ca as egy, egydead_index, index, mywecima as we, public_catalogue as catalog
from api import shahid4u_catalogue as sh


@pytest.fixture
def pages(monkeypatch):
    answers = {}

    def fetch(url, **kwargs):
        assert kwargs["follow_redirects"] is False
        answer = answers[url]
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, text=answer)

    monkeypatch.setattr(httpx, "get", fetch)
    return answers


def bootstrap(key, **fields):
    data = {"loaders": {key + "Page": fields}}
    return f"<script>window.bootstrapData = {json.dumps(data)};</script>"


def test_egydead_search_and_watch(pages):
    movie = {"id": 10, "name": "HD - مترجم Movie 2026 فيلم", "model_type": "title",
             "poster": "https://image.tmdb.org/t/p/original/test.jpg", "year": 2026}
    pages[egy.BASE + "/search/A%20%26%20B"] = bootstrap("search", results=[
        {"model_type": "person", "id": 9}, movie, movie,
        {**movie, "id": 11, "is_series": True, "type": "movie", "name": "HD - مترجم Series 2026 مسلسل"},
    ])
    result = asyncio.run(index.egydead_search("A & B"))["results"]
    assert [a["type"] for a in result] == ["movie", "series"]
    assert result[0]["name"] == "Movie" and result[0]["poster"].endswith("/w342/test.jpg")
    video = {"title_id": 10, "category": "full", "approved": True,
             "src": "https://egybestvid.com/embed-abcd.html"}
    pages[result[0]["url"]] = bootstrap("title", title={**movie, "videos": [
        {**video, "category": "trailer"}, {**video, "approved": False}, {**video, "title_id": 22},
        {**video, "src": "javascript:void(0)"}, video, video,
    ]})
    watch = asyncio.run(index.egydead_watch(index.LinkRequest(url=result[0]["url"])))
    assert watch["servers"] == [{"name": "egybestvid.com", "url": video["src"]}]
    pages[video["src"]] = """<script>player.setup({sources: [{file:"https://s1.egybestvid.com/id/master.m3u8?x=2&y=3"}]})</script>"""
    resolved = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=video["src"])))
    assert resolved["ext"] == "m3u8" and resolved["url"].endswith("?x=2&y=3")
    assert resolved["proxy_url"].startswith("/api/hls-seg?")
    assert "%3Fx%3D2%26y%3D3" in resolved["proxy_url"]
    assert resolved["download_url"] == "/api/download/egybestvid/abcd"


def test_egydead_download_resolves_fresh_playlist_on_another_worker(pages, monkeypatch):
    embed = "https://egybestvid.com/embed-abc_123.html"
    pages[embed] = '''<script>player.setup({sources: [{file:"https://s1.egybestvid.com/1/master.m3u8"}]})</script>'''
    monkeypatch.setattr(index, "_store_session", Mock(side_effect=AssertionError("unexpected session")))
    resolved = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=embed)))
    assert resolved["download_url"] == "/api/download/egybestvid/abc_123"
    pages[embed] = pages[embed].replace("/1/", "/2/")
    download = AsyncMock(return_value="stream")
    monkeypatch.setattr(index, "download_media", download)
    assert asyncio.run(index.download_egybestvid("abc_123", "Film")) == "stream"
    download.assert_awaited_once_with("https://s1.egybestvid.com/2/master.m3u8", "Film", {}, [])
    download.reset_mock()
    assert asyncio.run(index.egydead_download(index.DownloadRequest(url=embed, filename="Film"))) == "stream"
    download.assert_awaited_once_with("https://s1.egybestvid.com/2/master.m3u8", "Film", {}, [])
    for invalid in ("../other", "id?query", "http://other.example", "id.html", "a" * 129):
        with pytest.raises(index.HTTPException) as exc:
            asyncio.run(index.download_egybestvid(invalid))
        assert exc.value.status_code == 400


def test_egydead_relative_poster_and_title_cleanup():
    item, = egy.cards([{"id": 13, "name": "4K - مترجم Example 2011 مسلسل", "model_type": "title",
                        "is_series": True, "release_date": "2011-04-17", "poster": "storage/title-posters/13.jpg"}])
    assert (item["name"], item["year"]) == ("Example", "2011")
    assert item["poster"] == egy.BASE + "/storage/title-posters/13.jpg"
    assert not egy._poster({"poster": "storage/title-posters/../other.jpg"})


def test_egydead_season_and_episode_identity(pages):
    link = egy.BASE + "/titles/56/series"
    title = {"name": "Series", "id": 56}
    pages[link] = bootstrap("title", title=title, seasons={"data": [{"number": 3}, {"number": 1}]})
    seasons = asyncio.run(index.egydead_seasons(index.LinkRequest(url=link)))["seasons"]
    assert [s["season_number"] for s in seasons] == [1, 3]
    season = seasons[0]["url"]
    ep = {"id": 13, "season_number": 1, "episode_number": 2}
    pages[season] = bootstrap("season", title=title, season={"number": 1},
                              episodes={"data": [ep, {**ep, "season_number": 3}]})
    result = asyncio.run(index.egydead_episodes(index.LinkRequest(url=season)))["episodes"]
    assert len(result) == 1 and result[0]["url"] == season + "/episode/2"
    url = result[0]["url"]
    src = "https://video.example/episode-2"
    video = {"src": src, "title_id": 56, "episode_id": 13, "approved": True, "category": "full"}
    pages[url] = bootstrap("episode", title=title, episode={**ep, "videos": [
        {**video, "src": src + "-wrong", "episode_id": 99}, video]})
    assert [s["url"] for s in egy.watch(url)["servers"]] == [src]
    pages[url] = bootstrap("episode", title=title, episode={**ep, "episode_number": 3})
    with pytest.raises(catalog.CatalogueUnavailable):
        egy.watch(url)


def test_wecima_seasons_and_servers(pages):
    base, backup = we.ORIGINS
    pages[base + "/search.php?keywords=A+%26+B"] = httpx.Response(503)
    pages[backup + "/search.php?keywords=A+%26+B"] = """
        <h1><mark>A &amp; B</mark></h1><ul id="pm-grid">
        <li class="pm-video-thumb"><a title="انمي Example الموسم الثاني" href="/watch.php?vid=ab">
         <img data-src="/poster.jpg"></a></li>
        <li class="pm-video-thumb"><a title="Wrong" href="https://other.example/watch.php?vid=7"></a></li></ul>"""
    items = asyncio.run(index.wecima_search_ep("A & B"))["results"]
    assert len(items) == 1 and items[0]["type"] == "series"
    assert items[0]["poster"] == backup + "/poster.jpg"
    url = items[0]["url"]
    pages[url] = """<button class="tablinks" onclick="openCity(event, 'Season1')">الموسم 2</button>
        <div class="tabcontent" id="Season1">
        <a href="/watch.php?vid=two">الحلقة 2</a><a href="/watch.php?vid=one">الحلقة 1</a>
        <a href="javascript:void()">3</a></div>"""
    show = asyncio.run(index.wecima_series_detail(index.LinkRequest(url=url)))
    assert show["seasons"][0]["season_number"] == 2
    assert [ep["episode"] for ep in show["episodes"]] == [1, 2]
    request = index.WecimaSeasonRequest(post_id=show["post_id"], season=2)
    assert asyncio.run(index.wecima_season_episodes(request))["episodes"] == show["episodes"]
    pages[backup + "/play.php?vid=one"] = """
        <meta property="og:title" content="Example 1"><ul class="list_servers">
        <li data-embed="&lt;iframe src='https://video.example/e/first'&gt;&lt;/iframe&gt;">Video</li>
        <li data-embed="javascript:void()">Ad</li></ul>
        <a href="/downloads.php?vid=one">Download</a>"""
    pages[backup + "/downloads.php?vid=one"] = httpx.Response(503)
    request = index.LinkRequest(url=show["episodes"][0]["url"])
    data = asyncio.run(index.wecima_content_detail(request))
    assert data["servers"] == [{"name": "Video", "url": "https://video.example/e/first"}]
    assert data["downloads"][0]["url"].endswith("/downloads.php?vid=one")


def test_wecima_browse_pagination_and_empty_category(pages):
    base = we.ORIGINS[0]
    grid = """<ul id="pm-grid"><li class="pm-video-thumb">
        <a title="Example" href="/watch.php?vid=a1"></a></li></ul>"""
    pages[base + "/all-series.php"] = grid
    pages[base + "/topvideos.php"] = grid
    pages[base + "/category.php?cat=foreign-films&page=2&order=DESC"] = grid
    pages[base + "/category.php?cat=tv-programs"] = "<h1>TV</h1><p>عذراً- لا توجد اى ملفات بهذا التصنيف حالياً</p>"
    categories = asyncio.run(index.wecima_list_categories())["categories"]
    assert {c["slug"] for c in categories} == set(we.CATEGORIES)
    assert asyncio.run(index.wecima_homepage_ep("series"))["items"][0]["type"] == "series"
    assert asyncio.run(index.wecima_trends_ep())["items"][0]["name"] == "Example"
    films = index.WecimaSlugRequest(slug="foreign-movies", page=2)
    assert asyncio.run(index.wecima_category(films))["items"][0]["url"] == base + "/watch.php?vid=a1"
    assert asyncio.run(index.wecima_category(index.WecimaSlugRequest(slug="tv-shows")))["items"] == []


def test_shahid4u_result_quality_and_download_mapping(pages):
    pages[sh.BASE + "/?s=A+%26+B"] = """<main><div data-archive-grid>
        <a class="ay-card-media" href="/episode-example-s1-e2/" aria-label="Example الحلقة 2">
        <img src="/poster.webp"></a></div></main>"""
    item, = asyncio.run(index.sahid4u_search_ep("A & B"))["results"]
    assert item["type"] == "episode" and item["poster"] == sh.BASE + "/poster.webp"
    pages[sh.BASE + "/watch/episode-example-s1-e2/servers/"] = """
        <main><section class="shahid4u-watch-grid"><iframe src="https://uqload.vc/embed-a.html"></iframe>
        <div id="ayWatchServers"><button data-server-url="https://uqload.vc/embed-a.html"></button>
        <button data-server-url="https://uqload.vc/embed-b.html"></button>
        <button data-server-url="javascript:alert(1)"></button></div></section>
        <a href="/download/episode-example-s1-e2/">Download</a></main>"""
    pages[sh.BASE + "/download/episode-example-s1-e2/"] = """
        <a class="shahid4u-download-server-card" href="https://uqload.vc/d/b.html">
        <span class="shahid4u-download-server-quality"><b>720</b></span></a>
        <a class="shahid4u-download-server-card" href="https://uqload.vc/d/a.html">
        <span class="shahid4u-download-server-quality">1080p</span></a>"""
    data = asyncio.run(index.sahid4u_watch_ep(index.LinkRequest(url=item["url"])))
    assert [s["name"] for s in data["servers"]] == ["Uqload · 1080p", "Uqload · 720p"]
    assert [d["quality"] for d in data["downloads"]] == ["720p", "1080p"]
    request = index.LinkRequest(url=item["url"])
    assert asyncio.run(index.sahid4u_servers_ep(request))["servers"] == data["servers"]


def test_shahid4u_episode_metadata_and_series_navigation(pages):
    episode = sh.BASE + "/episode-example-s1-e2/"
    series = sh.BASE + "/series/example/"
    pages[episode] = """<title>Example 2</title>
        <a class="shahid4u-watch-action"></a><a class="shahid4u-download-action"></a>
        <section id="ay-episodes-list"><h2><small>Example</small></h2></section>
        <div class="shahid4u-single-seasons"><a href="/series/example/" class="is-current">S1</a></div>"""
    pages[series] = """<div class="shahid4u-series-seasons">
        <a href="/series/example/"><strong>1</strong></a></div>
        <div class="shahid4u-series-episodes-panel">
        <a href="/episode-example-s1-e2/"><strong>2</strong></a>
        <a href="/episode-example-s1-e1/"><strong>1</strong></a>
        <a href="https://other.example/episode-example-s1-e3/"><strong>3</strong></a></div>"""
    request = index.LinkRequest(url=episode)
    assert asyncio.run(index.sahid4u_info_ep(request)) == {
        "title": "Example 2", "watch_url": sh.BASE + "/watch/episode-example-s1-e2/servers/",
        "download_url": sh.BASE + "/download/episode-example-s1-e2/"}
    metadata = asyncio.run(index.sahid4u_episode_series_info_ep(request))
    assert metadata["series"] == {"name": "Example", "url": series}
    season, = asyncio.run(index.sahid4u_seasons_ep(index.LinkRequest(url=series)))["seasons"]
    assert season["season_number"] == 1
    episodes = asyncio.run(index.sahid4u_episodes_ep(index.LinkRequest(url=season["url"])))["episodes"]
    assert [ep["episode"] for ep in episodes] == [1, 2]
    assert episodes[-1]["url"] == episode


def test_empty_results_are_distinct_from_unavailable(pages):
    legacy = Mock(return_value=[{"name": "Legacy"}])
    pages[sh.BASE + "/?s=empty"] = '<main><div class="ay-empty-state"></div></main>'
    assert catalog.search("empty", sh.search, legacy) == []
    legacy.assert_not_called()
    pages[sh.BASE + "/?s=blocked"] = httpx.Response(403)
    assert catalog.search("blocked", sh.search, legacy) == legacy.return_value
    legacy.assert_called_once_with("blocked")


def test_reject_unknown_redirects_and_non_title_paths(pages):
    pages[egy.BASE + "/search/Movie"] = httpx.Response(302, headers={"location": "https://other.example/"})
    with pytest.raises(catalog.CatalogueUnavailable):
        egy.search("Movie")
    for fn, url in [(we.watch, we.ORIGINS[0] + "/watch.php?vid=2&other=3"),
                    (sh.watch, sh.BASE + "/wp-admin/"), (egy.watch, egy.BASE + "/search/abc"),
                    (egy.public_playlist, "https://egybestvid.com.example/embed-abcd.html")]:
        with pytest.raises(catalog.CatalogueUnavailable):
            fn(url)
    assert not egy.is_playlist_host("https://s1.egybestvid.com.example/foo")


def test_verification_uses_dated_titles_without_repeated_page_requests(pages, monkeypatch):
    movie = {"name": "Example", "year": "2026", "poster": "https://img.example/p",
             "type": "movie", "source": "egydead", "url": egy.BASE + "/titles/10/example", "video": "film"}
    show = {**movie, "url": egy.BASE + "/titles/11/example", "type": "series",
            "seasons": {"2": {"10": "last", "2": "second"}}}
    del show["video"]
    records = {"/titles/10/example": movie, "/titles/11/example": show}
    monkeypatch.setattr(egydead_index, "read", lambda: ("2026-12-20", records))
    monkeypatch.setattr(egydead_index, "_retry_after", 0)
    pages[egy.BASE + "/search/Example"] = httpx.Response(403, headers={"cf-mitigated": "challenge"})
    movies = asyncio.run(index.egydead_search("Example"))["results"]
    assert len(movies) == 2
    assert all(t["catalogue_date"] == "2026-12-20" and "video" not in t and "seasons" not in t for t in movies)
    # Any further fetch would fail the fixture. Only permanent embed IDs may
    # survive a catalogue outage, never a previous user's playlist or cookies.
    pages.clear()
    data = asyncio.run(index.egydead_watch(index.LinkRequest(url=movie["url"])))
    assert data["servers"][0]["url"] == "https://egybestvid.com/embed-film.html"
    season, = asyncio.run(index.egydead_seasons(index.LinkRequest(url=show["url"])))["seasons"]
    episodes = asyncio.run(index.egydead_episodes(index.LinkRequest(url=season["url"])))["episodes"]
    assert [ep["episode"] for ep in episodes] == [2, 10]
    assert egydead_index.watch(episodes[0]["url"])["servers"][0]["url"].endswith("embed-second.html")
    with pytest.raises(catalog.CatalogueUnavailable):
        egydead_index.watch(season["url"] + "/episode/3")
    with pytest.raises(catalog.CatalogueUnavailable):
        egydead_index.watch("https://other.example/titles/10/example")
    monkeypatch.setattr(egydead_index, "monotonic", lambda: egydead_index._retry_after + 1)
    pages[egy.BASE + "/search/Example"] = bootstrap("search", results=[])
    assert egydead_index.search("Example") == []


def test_egydead_saved_search_normalizes_accents_and_arabic_diacritics():
    assert egydead_index._words("Shōgun") == egydead_index._words("shogun")
    assert egydead_index._words("إِنتَاج") == egydead_index._words("انتاج")


def test_saved_search_prefers_exact_title_then_prefix_then_substring(monkeypatch):
    entries = [("Return to Example", "2026"), ("Example Two", "2024"), ("Example", "2018")]
    records = {name: dict(name=name, year=year, poster="", url="", source="egydead", type="movie")
               for name, year in entries}
    monkeypatch.setattr(egydead_index, "read", lambda: ("2026-12-20", records))
    assert [item["name"] for item in egydead_index._saved_search("example")] == [
        "Example", "Example Two", "Return to Example"]
    assert [item["name"] for item in egydead_index._saved_search("example 2024")] == ["Example Two"]


def test_release_index_only_contains_publishable_metadata():
    date, titles = egydead_index.read()
    assert date and titles
    ids = set()
    for path, item in titles.items():
        assert egy.owns(item["url"]) and egy.TITLE_PATH.fullmatch(path)
        title_id = path.split("/")[2]
        assert title_id not in ids
        ids.add(title_id)
        assert set(item) == {"name", "poster", "type", "source", "year", "url",
                             "video" if item["type"] == "movie" else "seasons"}
        assert item["source"] == "egydead" and item["name"]
        if item["type"] == "movie":
            assert egydead_index._saved_watch(item["url"])["servers"]
        else:
            assert item["seasons"]
            for season in egydead_index._saved_seasons(item["url"]):
                episodes = egydead_index._saved_episodes(season["url"])
                assert episodes
                for episode in episodes:
                    assert egydead_index._saved_watch(episode["url"])["servers"]
