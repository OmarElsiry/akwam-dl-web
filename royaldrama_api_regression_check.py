import pytest

from api.royaldrama_api import (
    BASE,
    _abs,
    _clean_url,
    _normalize_server_url,
    _parse_grid,
    get_homepage,
    get_detail,
    search,
)


def test_translate_urls_are_cleaned():
    url = (
        "https://w9.royal-drama.com/watch.php?vid=abc123"
        "&amp;_x_tr_sl=auto&amp;_x_tr_tl=ar&amp;_x_tr_hl"
    )
    assert _clean_url(url) == "https://w9.royal-drama.com/watch.php?vid=abc123"
    assert _abs(url) == BASE + "/watch.php?vid=abc123"
    signed_url = "https://video.example/player?token=one%20two&flag"
    assert _clean_url(signed_url) == signed_url


def test_episode_grid_type_and_clean_url():
    page = '''
    <li class="col-xs-6 col-md-3">
      <a href="https://w9.royal-drama.com/watch.php?vid=ep1&amp;_x_tr_tl=ar"
         title="الحلقة 1"><img src="data:image/gif;base64,a" data-src="/poster.webp"></a>
    </li>
    '''
    item = _parse_grid(page, force_type="episode")[0]
    assert item["type"] == "episode"
    assert item["url"] == BASE + "/watch.php?vid=ep1"
    assert item["poster"] == BASE + "/poster.webp"


def test_live_search_posts_query_and_parses_suggestions(monkeypatch):
    def fetch(url, *, data):
        assert url == BASE + "/ajax-search.php"
        assert data == {"queryString": "المدينة البعيدة"}
        return """\ufeff<li data-video-id="123"><a href="/watch.php?vid=123">
          <img src="/uploads/thumbs/123.webp">مسلسل المدينة البعيدة الحلقة 9
        </a></li>"""

    monkeypatch.setattr("api.royaldrama_api._fetch", fetch)
    assert search("  المدينة البعيدة ") == [{
        "name": "مسلسل المدينة البعيدة الحلقة 9",
        "url": BASE + "/watch.php?vid=123",
        "poster": BASE + "/uploads/thumbs/123.webp",
        "duration": "",
        "type": "episode",
        "source": "royaldrama",
    }]


def test_empty_live_search_is_distinct_from_source_failure(monkeypatch):
    monkeypatch.setattr("api.royaldrama_api._fetch", lambda *a, **kw: "\ufeffLive search suggestion isn't available right now")
    assert search("unlikely-to-exist") == []
    monkeypatch.setattr("api.royaldrama_api._fetch", lambda *a, **kw: "<html>Unexpected response</html>")
    with pytest.raises(RuntimeError, match="search is unavailable"):
        search("likely-to-exist")
    monkeypatch.setattr("api.royaldrama_api._fetch", lambda *a, **kw: None)
    with pytest.raises(RuntimeError, match="Royal Drama is unavailable"):
        get_homepage()


def test_uqload_bz_embed_keeps_id_on_working_mirror():
    assert _normalize_server_url(
        "https://uqload.bz/embed-1dhhibliz1p3.html"
    ) == "https://uqload.is/embed-1dhhibliz1p3.html"


def test_detail_extracts_all_unique_servers(monkeypatch):
    watch = '<meta property="og:title" content="Movie">'
    view = '''
      <li data-embed="&lt;iframe src='https://vid.example/e/one'&gt;&lt;/iframe&gt;">
        <a><strong>One</strong></a>
      </li>
      <li data-embed="&lt;iframe src='https://vid.example/e/one'&gt;&lt;/iframe&gt;">
        <a><strong>Duplicate</strong></a>
      </li>
      <li data-embed="&lt;iframe src='https://other.example/e/two'&gt;&lt;/iframe&gt;">
        <a><strong>Two</strong></a>
      </li>
      <li data-embed="&lt;iframe src='https://voe.sx/e/three'&gt;&lt;/iframe&gt;">
        <a><strong>VOE</strong></a>
      </li>
    '''
    monkeypatch.setattr(
        "api.royaldrama_api._fetch",
        lambda url, timeout=30: view if "view.php" in url else watch,
    )
    servers = get_detail("https://w9.royal-drama.com/watch.php?vid=movie")["servers"]
    assert servers == [
        {"name": "One", "url": "https://vid.example/e/one"},
        {"name": "Two", "url": "https://other.example/e/two"},
        {"name": "VOE", "url": "https://voe.sx/e/three"},
    ]


def test_detail_ignores_iframes_outside_player(monkeypatch):
    watch = '<meta property="og:title" content="Movie">'
    view = '''
        <iframe src="https://elsewhere.example/ad"></iframe>
        <div id="Playerholder"><iframe src="https://video.example/embed/1"></iframe></div>
    '''
    monkeypatch.setattr("api.royaldrama_api._fetch", lambda url: view if "view.php" in url else watch)
    assert get_detail(BASE + "/watch.php?vid=1")["servers"] == [
        {"name": "Server 1", "url": "https://video.example/embed/1"},
    ]


def test_detail_extracts_downloads_page(monkeypatch):
    watch = '<meta property="og:title" content="Movie"><a href="/downloads.php?vid=movie">Download</a>'
    view = '<li data-embed="&lt;iframe src=\'https://vid.example/e/one\'&gt;&lt;/iframe&gt;"><a><strong>One</strong></a></li>'
    dl_page = '''
      <ul class="downloadlist">
        <li><a href="https://voe.sx/soly68d4h0xk">Voe</a></li>
        <li><a href="https://translate.google.com/website?sl=auto&amp;tl=ar&amp;hl&amp;u=https://mxdrop.to/f/abc123">Mxdrop</a></li>
      </ul>
      <a href="https://t.me/royaldrama">Telegram</a>
      <a href="https://e.royal-drama.com/home16">Home</a>
    '''
    def fake_fetch(url, timeout=30):
        if "downloads.php" in url:
            return dl_page
        if "view.php" in url:
            return view
        return watch
    monkeypatch.setattr("api.royaldrama_api._fetch", fake_fetch)
    detail = get_detail("https://e.royal-drama.com/watch.php?vid=movie")
    assert detail["downloads"] == [
        {"name": "Voe", "url": "https://voe.sx/soly68d4h0xk", "quality": ""},
        {"name": "Mxdrop", "url": "https://mxdrop.to/f/abc123", "quality": ""},
    ]


@pytest.mark.parametrize("name, expected_type", [
    ("مسلسل المدينة البعيدة", "series"),
    ("مسلسل المدينة البعيدة الحلقة 9", "episode"),
])
def test_episode_pages_with_siblings_keep_their_type(name, expected_type, monkeypatch):
    watch = f'''<h1 itemprop="name">{name}</h1>
        <meta property="og:image" content="/uploads/thumbs/abc.webp">
        <div id="Season0" class="tabcontent">
          <div><a title="الحلقة 9" href="/watch.php?vid=ep9">9</a></div>
          <div><a aria-label="الحلقة 8" href="/watch.php?vid=ep8">8</a></div>
        </div>'''
    calls = []

    def fetch(url):
        calls.append(url)
        return watch if "watch.php" in url else None

    monkeypatch.setattr("api.royaldrama_api._fetch", fetch)
    detail = get_detail("https://w9.royal-drama.com/watch.php?vid=abc")
    assert detail["type"] == expected_type
    assert detail["metadata"]["poster"] == BASE + "/uploads/thumbs/abc.webp"
    assert [item["name"] for item in detail["episodes"]] == ["الحلقة 9", "الحلقة 8"]
    assert calls[0] == BASE + "/watch.php?vid=abc"
    assert len(calls) == (2 if expected_type == "episode" else 1)
    assert detail["servers"] == []
