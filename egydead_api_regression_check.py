from types import SimpleNamespace
from unittest.mock import patch

import requests

from api.egydead_api import ANNOUNCEMENTS_URL, BASE, EgyDeadAPI, EgyDeadUnavailable


def run():
    api = EgyDeadAPI()

    html = '''
    <ul class="serversList">
      <li data-link="//player.example/e/abc?one=1&amp;two=2">
        <span><p>Mirror</p></span>
      </li>
    </ul>
    <ul class="donwload-servers-list">
      <li>
        <span class="ser-name">Direct</span>
        <div class="server-info"><em>1080p</em></div>
        <a href="/downloads/video.mp4.html">Download</a>
      </li>
    </ul>
    <script>const stream = "https://cdn.example/video.mp4?token=a&amp;b=2";</script>
    '''

    servers, downloads, direct_urls = api._extract_from_html(
        html, 'https://tv10.egydead.live/episode/sample/')

    assert servers == [{
        'name': 'Mirror',
        'url': 'https://player.example/e/abc?one=1&two=2',
    }]
    assert downloads == [{
        'name': 'Direct',
        'quality': '1080p',
        'url': 'https://tv10.egydead.live/downloads/video.mp4.html',
    }]
    assert direct_urls == ['https://cdn.example/video.mp4?token=a&b=2']

    landing_page = '<a href="https://files.example/movie.mp4.html">Download</a>'
    assert api._extract_from_html(landing_page)[2] == []

    check_search_cards()
    check_search_fallback()
    check_navigation()
    check_watch_form()
    check_configured_fetch()
    print('egydead provider regressions: ok')


def response(url, text, status=200, headers=None):
    result = requests.Response()
    result.url = url
    result.status_code = status
    result._content = text.encode()
    result.headers = requests.structures.CaseInsensitiveDict(headers or {})
    return result


def check_search_cards():
    api = EgyDeadAPI()
    url = "https://tv10.egydead.live/?s=Fixture"
    cards = """
    <ul class="pin-posts-list"><li class="movieItem"><a href="/unrelated/">Pinned</a></li></ul>
    <li class="movieItem"><a href="/serie/show/">
      <img src="/placeholder.svg" data-src="art/show.jpg?a=1&amp;b=2">
      <h1 class="BottomTitle">Fixture &amp; Show</h1>
    </a></li>
    <li class="movieItem"><a href="/episode/show-s01e01/">Episode</a></li>
    """
    with patch("api.egydead_api.requests.get", return_value=response(url, cards)) as get:
        results = api.search("Fixture")
    assert get.call_args.args == (f"{BASE}/?s=Fixture",)
    assert [item["type"] for item in results] == ["series", "episode"]
    assert results[0]["name"] == "Fixture & Show"
    assert results[0]["url"] == "https://tv10.egydead.live/serie/show/"
    assert results[0]["thumbnail"] == "https://tv10.egydead.live/art/show.jpg?a=1&b=2"


def check_search_fallback():
    api = EgyDeadAPI()
    blocked = response(f"{BASE}/?s=Batman", "<title>Just a moment...</title>", 403,
                       {"cf-mitigated": "challenge"})
    archive = response(f"{ANNOUNCEMENTS_URL}?q=Batman", """
    <div class="tgme_widget_message" data-post="egydead2/123">
      <a class="tgme_widget_message_photo_wrap" style="background-image:url('https://cdn.example/poster.jpg')"></a>
      <div class="tgme_widget_message_text">فيلم الانيميشن <mark>Batman</mark> Fixture 2026
        <tg-emoji>🔥</tg-emoji><br/>الرابط :
        <a href="http://tv11.egydead.live/fixture">Watch</a>
        <a href="https://unrelated.example/fixture">Other</a>
        <a href="/xyz">Navigation</a>
      </div>
    </div>""")
    with patch("api.egydead_api.requests.get", side_effect=[blocked, archive]) as get:
        with patch.object(api, "_get_firecrawl") as firecrawl:
            assert api.search("Batman") == [{
                "name": "Batman Fixture 2026",
                "url": f"{BASE}/fixture/",
                "source": "egydead",
                "type": "movie",
                "catalogue_only": True,
                "announcement_url": "https://t.me/egydead2/123",
                "thumbnail": "https://cdn.example/poster.jpg",
            }]
    assert get.call_args.kwargs["params"] == {"q": "Batman"}
    firecrawl.assert_not_called()

    teaser = """
    <div class="tgme_widget_message" data-post="egydead2/234">
      <div class="tgme_widget_message_video_thumb" style="background-image:url('https://cdn.example/teaser.jpg')"></div>
      <div class="tgme_widget_message_text">حصريا <i class="emoji">🔥</i><br>
        فيلم <mark>Dune</mark> Part 3 2026<br>نسخة HDCAM<br>
        <a href="https://tv11.egydead.live/dune-3-2026/">Watch</a>
      </div>
    </div>"""
    announcement = api._parse_announcements(teaser)[0]
    assert announcement["name"] == "Dune Part 3 2026"
    assert announcement["thumbnail"] == "https://cdn.example/teaser.jpg"

    with patch("api.egydead_api.requests.get", side_effect=[blocked, response(ANNOUNCEMENTS_URL, "<html/>")]):
        try:
            api.search("No announcements")
        except EgyDeadUnavailable:
            pass
        else:
            raise AssertionError("Blocked search with no announcements appeared as an empty catalogue")


def check_navigation():
    api = EgyDeadAPI()
    episode_url = f"{BASE}/episode/show-s02e01/"
    series_url = f"{BASE}/serie/show/"
    season_url = f"{BASE}/season/show-s02/"
    series = response(series_url, """
        <a href="/season/">Season archive</a>
        <a href="../../season/show-s02/">Season 2</a>
    """)
    season = response(season_url, """
        <nav><a href="/episode/">Episode archive</a></nav>
        <a href="../../episode/show-s02e02/">Episode 2</a>
        <a href="//tv11.egydead.live/episode/show-s02e01/"><h2>Episode 1</h2></a>
    """)
    with patch("api.egydead_api.requests.get", side_effect=[series, season]):
        assert api.get_seasons("https://egydead.skin/serie/show/") == [{"name": "Season 2", "url": season_url}]
        assert api.get_episodes(season_url)[0] == {"name": "Episode 1", "url": episode_url}


def check_watch_form():
    api = EgyDeadAPI()
    url = f"{BASE}/episode/show-s02e01/"
    fixture = response(url, """
        <img data-src="/poster/videos.jpg">
        <div class="watchNow">
          <form method="POST">
            <input type="hidden" name="episode" value="123">
          </form>
        </div>""")
    player_url = f"{BASE}/episode/current/"
    watch = response(player_url, """
        <ul class="serversList"><li data-link="player"><p>Example server</p></li></ul>
    """)
    with patch("api.egydead_api.requests.get", return_value=fixture):
        with patch("api.egydead_api.requests.post", return_value=watch) as post:
            result = api.get_watch_url("https://egydead.skin/episode/show-s02e01/")
    assert post.call_args.args == (url,)
    assert post.call_args.kwargs["data"] == {"episode": "123", "View": "1"}
    assert result["page_url"] == player_url
    assert result["servers"] == [{"name": "Example server", "url": player_url + "player"}]


def check_configured_fetch():
    api = EgyDeadAPI()
    url = f"{BASE}/?s=Fixture"
    document = SimpleNamespace(metadata=SimpleNamespace(url=url, status_code=200), html="<h1>Public page</h1>")
    with patch("api.egydead_api.requests.get", side_effect=requests.Timeout):
        with patch.object(api, "_get_firecrawl") as firecrawl:
            firecrawl.return_value.scrape.return_value = document
            assert api._fetch(url) == (url, document.html)
    firecrawl.return_value.scrape.assert_called_once_with(url, formats=["html"], timeout=7000, proxy="basic")


if __name__ == "__main__":
    run()
