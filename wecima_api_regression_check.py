"""Focused Wecima parser regressions; run with ``python3 wecima_api_regression_check.py``."""

import base64
import json
from unittest.mock import patch

import requests

from api import wecima_api as wecima


SERIES_HTML = r'''
<script type="application/ld+json">
{"@context":"https://schema.org","@graph":[
 {"@type":"WebPage","name":"The Boys (2026)"},
 {"@type":"TVSeries","name":"The Boys","numberOfSeasons":2,
  "numberOfEpisodes":16,"aggregateRating":{"ratingValue":8.6}}
]}
</script>
<li data-button="react" data-post="220467"></li>
<a class="selected SeasonsEpisodes" data-id="65498" data-season="season-5">5</a>
<a class="SeasonsEpisodes" data-id="65498" data-season="season-4">4</a>
<a href="/watch/episode-1"><episodetitle>Episode 1</episodetitle></a>
'''


def check_series_page():
    with patch.object(wecima, "_fetch", return_value=SERIES_HTML) as fetch:
        result = wecima.get_series_detail("https://wecima.cx/series/example")
    fetch.assert_called_once_with("https://wecima.tips/series/example")
    assert result["metadata"]["numberOfSeasons"] == 2
    assert result["post_id"] == "65498"
    assert [s["season_number"] for s in result["seasons"]] == [5, 4]
    assert result["episodes"][0]["url"] == "https://wecima.tips/watch/episode-1"


def check_episode_ajax_shape():
    response = '<a href="https://wecima.cx/watch/s5e1"><b>Episode 1</b></a>'
    with patch.object(wecima, "_post_form", return_value=response) as post:
        result = wecima.get_season_episodes("65498", 5)
    post.assert_called_once_with(
        "https://wecima.tips/ajax/Episode",
        {"season": "season-5", "post_id": "65498"},
    )
    assert result == [{"name": "Episode 1", "url": "https://wecima.tips/watch/s5e1"}]


def response(status, content, headers=None):
    result = requests.Response()
    result.status_code = status
    result._content = content.encode()
    result.headers = requests.structures.CaseInsensitiveDict(headers or {})
    return result


def check_search_request_and_posters():
    rows = [
        None,
        {"title": "Fixture", "slug": "fixture", "istv": "0", "image": "/img/film.jpg"},
        {"title": "Show", "slug": "show", "istv": True, "poster": "//images.example.org/show.jpg"},
        {"title": "Show الحلقة 2", "slug": "show-s01-e02", "istv": 2, "year": "(2024)"},
    ]
    with patch.object(wecima._req, "post", return_value=response(200, json.dumps({"results": rows}))) as post:
        results = wecima.search("Fixture")
    assert post.call_args.args == ("https://wecima.tips/search",)
    assert post.call_args.kwargs["data"] == {"q": "Fixture"}
    assert post.call_args.kwargs["allow_redirects"] is False
    assert post.call_args.kwargs["headers"]["Origin"] == "https://wecima.tips"
    assert [r["url"] for r in results] == ["https://wecima.tips/watch/fixture", "https://wecima.tips/series/show",
                                           "https://wecima.tips/watch/show-s01-e02"]
    assert [r["poster"] for r in results] == ["https://wecima.tips/img/film.jpg", "https://images.example.org/show.jpg", ""]
    assert [r["type"] for r in results] == ["movie", "series", "episode"]
    assert results[2]["year"] == "2024"

    with patch.object(wecima._req, "post", return_value=response(200, '{"results":[]}')):
        with patch.object(wecima._req, "get") as get:
            assert wecima.search("No match") == []
    get.assert_not_called()


def check_listing_fallback():
    grid = """<article class='featured GridItem'>
      <a href='/watch/example'>
        <h2>Example &amp; Movie <span class='year'>(2026)</span></h2>
        <img data-src='/posters/movie.jpg?a=1&amp;b=2' src='data:image/gif;base64,placeholder'>
      </a>
    </article>
    <div class='GridItem'>
      <a href='https://wecima.cx/series/show'>
        <h2>Example Show</h2>
        <meta content='//images.example.org/show.webp' itemprop='thumbnailUrl'>
      </a>
    </div>"""
    redirect = response(301, "", {"Location": "https://wecima.tips/search/"})
    with patch.object(wecima._req, "post", return_value=redirect):
        with patch.object(wecima._req, "get", return_value=response(200, grid)) as get:
            items = wecima.search("أمثلة")
    assert get.call_args.args == ("https://wecima.tips/?s=%D8%A3%D9%85%D8%AB%D9%84%D8%A9",)
    assert [(item["name"], item["year"], item["poster"], item["type"]) for item in items] == [
        ("Example & Movie", "2026", "https://wecima.tips/posters/movie.jpg?a=1&b=2", "movie"),
        ("Example Show", "", "https://images.example.org/show.webp", "series"),
    ]


def check_current_markup():
    grid = '''<div class="Wecima-Card"><a class="Wecima-Card__link" href="/series/show">
      <span class="Wecima-Card__img" data-lazy-style="--image:url(/upload/posters/4.webp);"></span>
      <strong class="Wecima-Card__title">Show</strong></a></div>'''
    with patch.object(wecima, '_post_form', return_value=None), patch.object(wecima, '_fetch', return_value=grid):
        result = wecima.search('show')
        assert result[0]['poster'] == wecima.BASE + '/upload/posters/4.webp'
        try:
            wecima.search('unrelated')
        except wecima.WecimaUnavailable:
            pass
        else:
            raise AssertionError('Homepage entries must not masquerade as search results')
    series = '''<h1 class="Hero__title"><span>Example</span> Series</h1>
        <a class="HeroEpisode" href="/watch/example-s01-e03">Latest</a>
        <div class="Seasons--Episodes">
          <a href="/watch/example-s02-e10">Episode 10</a>
          <a href="/watch/example-s02-e02"></a>
          <a href="/watch/example-s01-e03">Episode 3</a>
        </div>'''
    with patch.object(wecima, '_fetch', return_value=series):
        parsed = wecima.get_series_detail(wecima.BASE + '/series/show')
        assert parsed["metadata"]["name"] == 'Example Series'
        assert [ep['episode'] for ep in parsed['episodes']] == [3, 2, 10]
        assert [len(s['episodes']) for s in parsed['seasons']] == [1, 2]


def check_upstream_unavailable():
    challenge = response(403, "<title>Just a moment...</title>", {"cf-mitigated": "challenge"})
    operations = (
        lambda: wecima.search("Fixture"),
        lambda: wecima.get_content_detail("https://wecima.tips/watch/example"),
        lambda: wecima.get_series_detail("https://wecima.tips/series/show"),
        lambda: wecima.get_season_episodes("65498", 5),
        wecima.get_homepage_tab,
    )
    with patch.object(wecima._req, "get", return_value=challenge):
        with patch.object(wecima._req, "post", return_value=challenge):
            for operation in operations:
                try:
                    operation()
                except wecima.WecimaUnavailable:
                    continue
                raise AssertionError("Wecima challenge appeared as successful content")


def check_watch_markup():
    download_url = "https://media.example.org/download"
    encoded = base64.urlsafe_b64encode(download_url.encode()).decode()
    download_row = f'<button class="openLinkDown" data-href="{encoded}">Download</button>'
    assert wecima._extract_servers(download_row) == []
    html = f"""
    <script type="application/ld+json">
    {{"@type":"Movie","name":"Fixture","image":{{"url":"/posters/fixture.jpg"}}}}
    </script>
    <btn data-url="//media.example.org/embed"><strong>Server 3</strong></btn>
    {download_row}
    """
    with patch.object(wecima, "_fetch", return_value=html):
        result = wecima.get_content_detail("https://wecima.cx/watch/fixture")
    assert result["metadata"]["image"] == "https://wecima.tips/posters/fixture.jpg"
    assert result["servers"][0]["url"] == "https://media.example.org/embed"
    assert result["downloads"][0]["url"] == download_url


if __name__ == "__main__":
    check_series_page()
    check_episode_ajax_shape()
    check_search_request_and_posters()
    check_listing_fallback()
    check_current_markup()
    check_upstream_unavailable()
    check_watch_markup()
    print("Wecima regression checks passed")
