"""Offline public catalogue coverage. Only the upstream HTTP transport is replaced."""
import asyncio
import json
from unittest.mock import AsyncMock, Mock
from urllib.parse import quote

import httpx
import pytest

from api import egydead_ca as egy, egydead_index, index, mywecima as we, public_catalogue as catalog
from api import shahid4u_catalogue as sh, shahid4u_fans as fans


@pytest.fixture
def pages(monkeypatch):
    fans._public_page.cache_clear()
    monkeypatch.delenv("EGYDEAD_CATALOGUE_URL", raising=False)
    monkeypatch.delenv("EGYDEAD_CATALOGUE_TOKEN", raising=False)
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


@pytest.fixture
def live_service(monkeypatch):
    endpoint = "https://lazyus-egydead-catalogue.example.workers.dev"
    monkeypatch.setenv("EGYDEAD_CATALOGUE_URL", endpoint + "/")
    monkeypatch.setenv("EGYDEAD_CATALOGUE_TOKEN", "fixture")
    monkeypatch.setattr(egydead_index, "_retry_after", 0)
    monkeypatch.setattr(egydead_index, "read", lambda: pytest.fail("Unexpected saved index read"))
    monkeypatch.setattr(index.egydead, "search", lambda q: pytest.fail("Unexpected legacy search"))
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: pytest.fail("Unexpected direct request"))
    answers = {}

    def request(url, *, json, headers, follow_redirects, timeout):
        assert url == endpoint + "/v1/catalogue" and not follow_redirects
        assert headers == {"Authorization": "Bearer fixture"}
        assert set(json) == {"path"}
        answer = answers[json["path"]]
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer) if isinstance(answer, int) else httpx.Response(200, json=answer)

    monkeypatch.setattr(httpx, "post", request)
    return answers


def test_live_service_search_watch_and_pasted_links_without_index(live_service):
    movie = {"name": "New Film", "year": 2026, "id": 73, "model_type": "title"}
    series = {**movie, "id": 74, "name": "New Series", "is_series": True}
    live_service["/search/New%20%26%20Now"] = [httpx.ConnectError("transient"), {"results": [movie, series]}]
    film, show = asyncio.run(index.egydead_search("New & Now"))["results"]
    assert film["type"] == "movie" and show["type"] == "series"
    assert "catalogue_date" not in film and "catalogue_date" not in show
    video = {"category": "full", "approved": True, "title_id": 73, "src": "https://video.example/film"}
    live_service["/titles/73/new-film"] = {"title": {**movie, "videos": [
        {**video, "episode_id": 2, "src": "https://video.example/wrong"}, video]}}
    assert asyncio.run(index.egydead_search(film["url"] + "?ref=private#fragment"))["results"] == [film]
    assert asyncio.run(index.egydead_watch(index.LinkRequest(url=film["url"])))["servers"] == [
        {"name": "video.example", "url": video["src"]}]
    path = "/titles/74/new-series"
    live_service[path] = {"title": series, "seasons": {"data": [{"number": 1, "title_id": 74}]}}
    season, = asyncio.run(index.egydead_seasons(index.LinkRequest(url=show["url"])))["seasons"]
    path += "/season/1"
    ep = {"id": 80, "season_number": 1, "title_id": 74, "episode_number": 3}
    live_service[path] = {"title": series, "season": {"number": 1}, "episodes": {"data": [ep]}}
    assert egy.search(season["url"])[0]["type"] == "season"
    item, = asyncio.run(index.egydead_episodes(index.LinkRequest(url=season["url"])))["episodes"]
    path += "/episode/3"
    stream = {**video, "episode_id": 80, "title_id": 74, "src": "https://video.example/episode"}
    live_service[path] = {"title": series, "episode": {**ep, "videos": [stream]}}
    linked, = asyncio.run(index.egydead_search(item["url"] + "?tracking=unneeded"))["results"]
    assert linked["type"] == "episode" and linked["url"] == egy.BASE + path
    watch = asyncio.run(index.egydead_watch(index.LinkRequest(url=linked["url"])))
    assert watch["title"] == "New Series · S1 E3" and watch["servers"][0]["url"] == stream["src"]
    for invalid in ["https://other.example" + path, "https://egydead.ca@other.example" + path,
                    "https://egydead.ca.evil.example" + path, egy.BASE + "/titles/1/%2E%2E"]:
        assert asyncio.run(index.egydead_search(invalid)) == {"results": []}
    live_service[path] = 410
    assert asyncio.run(index.egydead_search(item["url"])) == {"results": []}
    with pytest.raises(catalog.CatalogueNotFound):
        egydead_index.watch(item["url"])


def test_live_service_pagination_only_adds_verified_pages(live_service):
    title = {"id": 100, "name": "Long Series", "is_series": True, "model_type": "title"}
    path = "/titles/100/long-series"
    live_service[path] = {"title": title, "seasons": {
        "next_page": 2, "total": 11, "data": [{"number": n} for n in range(11, 3, -1)]}}
    for n in range(1, 4):
        live_service[f"{path}/season/{n}"] = {"title": title, "season": {"title_id": 100, "number": n}}
    seasons = asyncio.run(index.egydead_seasons(index.LinkRequest(url=egy.BASE + path)))["seasons"]
    assert [s["season_number"] for s in seasons] == list(range(1, 12))
    path += "/season/1"
    req = index.LinkRequest(url=seasons[0]["url"])
    ep = {"title_id": 100, "season_number": 1}
    live_service[path].update(season={"number": 1, "episodes_count": 40}, episodes={
        "next_page": 2, "data": [{**ep, "episode_number": n} for n in range(1, 31)]})
    for n in range(31, 41):
        video = {"title_id": 100, "episode_id": n, "category": "full", "approved": True,
                 "src": f"https://video.example/{n}"}
        live_service[f"{path}/episode/{n}"] = {"title": title, "episode": {
            **ep, "episode_number": n, "id": n, "videos": [video] if n < 39 else []}}
    live_service[path + "/episode/40"] = 410
    first = asyncio.run(index.egydead_episodes(req))
    assert [e["episode"] for e in first["episodes"]] == list(range(1, 37))
    assert first["next_offset"] == 6
    live_service[path + "/episode/37"] = [503, live_service[path + "/episode/37"]]
    partial = asyncio.run(index.egydead_episodes(req, first["next_offset"]))
    assert partial["partial"] and partial["next_offset"] == 6
    assert [e["episode"] for e in partial["episodes"]] == [38]
    last = asyncio.run(index.egydead_episodes(req, partial["next_offset"]))
    assert "next_offset" not in last
    assert [e["episode"] for e in last["episodes"]] == [37, 38]
    for offset in (-1, 3, 120):
        with pytest.raises(catalog.CatalogueUnavailable):
            egy.listing(req.url, "episodes", offset)


def test_live_service_search_by_season_and_episode(live_service):
    movie = {"name": "Example", "year": 2026, "id": 73, "model_type": "title"}
    series = {**movie, "id": 74, "is_series": True}
    live_service["/search/Example"] = {"results": [movie, series]}
    path = "/titles/74/example/season/2"
    live_service[path] = {"title": series, "season": {"title_id": 74, "number": 2}}
    live_service[path + "/episode/3"] = {
        "title": series, "episode": {"id": 80, "season_number": 2, "title_id": 74, "episode_number": 3}}
    for query, types in [
        ("فيلم Example", ["movie"]), ("مسلسل Example", ["series"]), ("Example Season 2", ["season", "series"]),
        ("Example S02E03", ["episode", "series"]), ("Example Season 2 Episode 3", ["episode", "series"]),
        ("مسلسل Example الموسم الثاني الحلقة 3", ["episode", "series"]),
        ("مسلسل Example الموسم ٢ الحلقة ٣", ["episode", "series"]), ("Example الحلقة 3", ["series"]),
    ]:
        live_service["/search/" + quote(query, safe="")] = {"results": []}
        results = asyncio.run(index.egydead_search(query))["results"]
        assert [item["type"] for item in results] == types
        if types[0] == "episode":
            assert results[0]["url"] == egy.BASE + path + "/episode/3"
    spin_off = {**series, "name": "Example Next", "id": 75}
    live_service["/search/Example"] = {"results": [spin_off, series]}
    assert egy.search("Example S02E03")[0]["url"] == egy.BASE + path + "/episode/3"
    live_service["/search/Example"] = {"results": [series, {**series, "id": 76}]}
    assert [item["type"] for item in egy.search("Example S02E03")] == ["series", "series"]
    live_service["/search/Example"] = {"results": [series]}
    live_service[path + "/episode/3"] = 410
    assert [item["type"] for item in egy.search("Example S02E03")] == ["series"]
    # A real title that happens to end in a season marker takes precedence.
    live_service["/search/Example%20S02E03"] = {"results": [{**movie, "name": "Example S02E03"}]}
    assert egy.search("Example S02E03")[0]["type"] == "movie"


def test_service_outage_uses_saved_results_only_until_next_live_response(live_service, monkeypatch):
    movie = {"name": "Example", "year": "2026", "poster": "", "type": "movie", "source": "egydead",
             "url": egy.BASE + "/titles/10/example"}
    monkeypatch.setattr(egydead_index, "read", lambda: ("2026-12-20", {"/titles/10/example": movie}))
    live_service["/search/Example"] = [503, {"results": []}]
    assert egydead_index.search("Example")[0]["catalogue_date"] == "2026-12-20"
    assert egydead_index.search("Example") == []
    monkeypatch.setenv("EGYDEAD_CATALOGUE_URL", "https://other.example")
    with pytest.raises(catalog.CatalogueUnavailable, match="configuration"):
        egy.search("Example")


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
    pages[fans.BASE + "/filtering/?keywords=blocked"] = httpx.Response(503)
    assert catalog.search("blocked", sh.search, legacy) == legacy.return_value
    legacy.assert_called_once_with("blocked")


def test_shahid4u_live_fallback_groups_episodes_and_opens_exact_season(pages, monkeypatch):
    for query in ("Example", "Example+S02E03"):
        pages[sh.BASE + "/?s=" + query] = httpx.Response(403, headers={"cf-mitigated": "challenge"})
    pages[fans.BASE + "/filtering/?keywords=Example"] = """
        <div id="MainFiltar"><div class="Thumb--GridItem">
        <a href="/مشاهدة-episode-1/" title="مسلسل Example الموسم الأول الحلقة 1">
            <div data-lazy-style="background-image:url('/poster.jpg')"></div></a>
        <a href="/مشاهدة-episode-2/" title="مسلسل Example الموسم الأول الحلقة 2"></a>
        <a href="/فيلم-example/" title="فيلم Example 2025"></a>
        <a href="https://other.example/فيلم-fake/" title="Wrong"></a></div></div>"""
    series, film = asyncio.run(index.sahid4u_search_ep("Example"))["results"]
    assert series["type"] == "series" and series["name"] == "Example"
    assert series["poster"] == fans.BASE + "/poster.jpg"
    assert film["type"] == "movie" and film["name"] == "Example 2025"
    pages[series["url"]] = """
        <div class="SeasonsList"><li><a data-season="42">الموسم الثاني</a></li>
        <li class="active"><a data-season="17">الموسم الأول</a></li></div>
        <section class="EpisodesList"><a href="/مشاهدة-episode-2/">الحلقة 2</a>
        <a href="/مشاهدة-episode-1/">الحلقة 1</a></section>
        <script>var args = {season: $(this).data('season'), post_id: '9'};</script>"""
    first, second = asyncio.run(index.sahid4u_seasons_ep(index.LinkRequest(url=series["url"])))["seasons"]
    assert [first["season_number"], second["season_number"]] == [1, 2]
    assert [e["episode"] for e in first["episodes"]] == [1, 2]
    assert "episodes" not in second
    assert [e["episode"] for e in sh.episodes(first["url"])] == [1, 2]
    with pytest.raises(catalog.CatalogueUnavailable):
        sh.episodes(series["url"] + "#season-43")

    def select(url, **kwargs):
        assert url == fans.SEASON_PAGE and not kwargs["follow_redirects"]
        assert kwargs["data"] == {"season": "42", "post_id": "9"}
        return httpx.Response(200, text='<a href="/مشاهدة-season-2-ep-3/">الحلقة 3</a>',
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", select)
    ep, = asyncio.run(index.sahid4u_search_ep("Example S02E03"))["results"]
    assert ep["name"] == "Example · S2 E3" and ep["episode"] == 3
    assert ep["url"] == fans.BASE + "/مشاهدة-season-2-ep-3/"
    pages[ep["url"]] = """
        <meta property="og:title" content="مسلسل Example الموسم الثاني الحلقة 3">
        <div class="WatchServersList"><li data-watch="https://mycima-my.com/?edn_player=video"></li>
        <iframe src="https://mycima-my.com/?edn_player=video"></iframe><li data-watch="javascript:x"></li></div>
        <div class="List--Download--Wecima--Single"><a href="https://mycima-my.com/?secure_stream=file">
        Download 720p</a></div>"""
    assert sh.search(ep["url"] + "?tracking=x")[0]["type"] == "episode"
    result = asyncio.run(index.sahid4u_watch_ep(index.LinkRequest(url=ep["url"])))
    assert result["servers"] == [{"name": "Server 1", "url": "https://mycima-my.com/?edn_player=video"}]
    assert result["downloads"][0]["quality"] == "720p"
    assert result["direct_urls"] == [{"name": "Direct 720p", "quality": "720p",
                                      "url": "https://mycima-my.com/?secure_stream=file"}]
    for path in ("/series/..", "/مشاهدة-title%2Fevil", "/wp-admin/"):
        assert sh.search(fans.BASE + path) == []


def test_shahid4u_picks_exact_season_and_episode_from_result_cards(pages):
    pages[fans.BASE + "/filtering/?keywords=Example"] = """
        <div id="MainFiltar"><div class="Thumb--GridItem">
        <a href="/مشاهدة-old/" title="مسلسل Example الموسم الأول الحلقة 3"></a>
        <a href="/مشاهدة-next/" title="مسلسل Example الموسم الثاني الحلقة 30"></a>
        <a href="/مشاهدة-match/" title="مشاهدة مسلسل Example الموسم الثاني الحلقة 3 مترجمة شاهد فور يو"></a>
        <a href="/مشاهدة-other/" title="مسلسل Example Again الموسم الثاني الحلقة 3"></a>
        </div></div>"""
    match, = fans.search("Example S02E03")
    assert match["url"] == fans.BASE + "/مشاهدة-match/"
    assert match["type"] == "episode" and match["episode"] == 3


def test_shahid4u_direct_mp4_editions_are_playable(pages):
    page = fans.BASE + '/مشاهدة-episode-13/'
    direct = 'https://ednlink.cddn.space/watch/sample.mp4'
    pages[page] = f"""
        <div class="List--Download--Wecima--Single">
          <a href="https://other.example/file.mp4">Download 360p</a>
          <a href="https://mycima-my.com/?secure_stream=hd">Download 1080p</a>
          <a href="{direct}">Download 720p</a>
        </div>"""
    item = fans.watch(page)
    assert [row['quality'] for row in item['direct_urls']] == ['720p', '1080p']
    assert not fans.is_video_file('https://ednlink.cddn.space.example/sample.mp4')
    assert not fans.is_video_file('https://ednlink.cddn.space/sample.html')
    response = asyncio.run(index.resolve_embed(index.ResolveEmbedRequest(url=direct, referer=page)))
    assert response['ext'] == 'mp4' and response['proxy_url'].startswith('/api/proxy-stream?')


def test_shahid4u_read_retries_transient_errors_and_reuses_the_public_page(monkeypatch):
    fans._public_page.cache_clear()
    url = fans.BASE + "/مشاهدة-episode-11/"
    listing = '<main><div class="EpisodesList"><a href="/مشاهدة-episode-11/">الحلقة 11</a></div></main>'
    get = Mock(side_effect=[httpx.ConnectTimeout("slow connection"), httpx.Response(200, text=listing),
                            httpx.Response(403, headers={"cf-mitigated": "challenge"})])
    monkeypatch.setattr(httpx, "get", get)
    first, = fans.seasons(url)
    assert fans.episodes(first["url"])[0]["episode"] == 11
    assert get.call_count == 2 and get.call_args.kwargs["timeout"].read >= 10
    with pytest.raises(catalog.VerificationRequired):
        fans.seasons(fans.BASE + "/مشاهدة-another/")
    assert get.call_count == 3


def test_shahid4u_slow_read_lifetime_starts_at_completion(monkeypatch):
    fans._public_page.cache_clear()
    clock = [89]
    calls = []

    def get(url, **kwargs):
        assert kwargs['timeout'].read >= 20
        clock[0] += 16
        calls.append(url)
        return httpx.Response(200, text='<div class="EpisodesList">'
                             '<a href="/مشاهدة-episode-11/">الحلقة 11</a></div>')

    monkeypatch.setattr(fans, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(httpx, 'get', get)
    url = fans.BASE + '/مشاهدة-fixture/'
    current, = fans.seasons(url)
    clock[0] += 119
    assert fans.episodes(url) == current['episodes']
    assert calls == [url]
    clock[0] += 2
    assert fans.episodes(url) == current['episodes']
    assert calls == [url, url]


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
