import re
import unittest
from unittest.mock import Mock, patch

from requests import Response, Session
from requests.exceptions import SSLError

from api.akwam_api import (
    AkwamAPI,
    _extract_media_url,
    _get_downet_media,
    _is_downet_url,
)


class AkwamMediaTests(unittest.TestCase):
    def test_episode_order_uses_published_numbers(self):
        for order in ((1, 2, 10), (10, 2, 1)):
            html = ''.join(f'''<div class="bg-primary2 p-4">
              <h2><a href="/episode/{n}/series">حلقة {n} : مسلسل</a></h2>
              <a href="/episode/{n}/series"><img alt="{n} : Title {n}" src="/{n}.jpg"></a>
            </div>''' for n in order)
            response = Mock(url='https://akwam.ss/series/1/title', content=html.encode())
            with patch('api.akwam_api.safe_get', return_value=response):
                episodes = AkwamAPI().get_episodes(response.url)
            self.assertEqual([item['episode'] for item in episodes], [1, 2, 10])
            self.assertEqual(episodes[0]['name'], 'Title 1')
            self.assertEqual(episodes[0]['poster'], 'https://akwam.ss/1.jpg')

    def test_poster_and_display_title_survive_duplicate_card_links(self):
        response = Mock(url='https://akwam.ss/search', content=b'''
          <div class="entry-box">
            <a href="/movie/248/interstellar-2"><img src="/placeholder.png"
                data-src="//images.example/art.jpg" alt="Interstellar"></a>
            <h3 class="entry-title"><a href="/movie/248/interstellar-2">Interstellar</a></h3>
            <span class="badge-secondary">2014</span>
          </div>''')
        self.assertEqual(AkwamAPI._links(response, 'movie'), [{
            'name': 'Interstellar', 'url': 'https://akwam.ss/movie/248/interstellar-2',
            'poster': 'https://images.example/art.jpg', 'year': '2014',
        }])

    def test_search_uses_redirect_origin_and_encodes_query(self):
        response = Mock(
            url='https://catalog.example/search?q=rock',
            content=b"""<a href="/movie/23/rock-roll"></a>
                <a href='https://catalog.example/movie/23/rock-roll'></a>
                <a href="https://outside.example/movie/23/other"></a>
                <a href="/series/55/show"></a>""",
        )
        with patch('api.akwam_api.safe_get', return_value=response) as fetch:
            api = AkwamAPI('https://entry.example/')
            fetch.assert_not_called()
            self.assertEqual(api.search('rock & roll'), [
                {'name': 'Rock Roll', 'url': 'https://catalog.example/movie/23/rock-roll'}
            ])
            self.assertIn('q=rock+%26+roll&section=movie', fetch.call_args.args[0])

    def test_partial_word_matches_do_not_fill_an_unrelated_section(self):
        partial = [{'name': f'Bad Day {i}'} for i in range(22)]
        with patch('api.akwam_api.safe_get'), patch.object(AkwamAPI, '_links', side_effect=[partial, []]):
            self.assertEqual(AkwamAPI().search('Breaking Bad', 'movie'), [])
        exact = {'name': 'Breaking Bad Season 1'}
        with patch('api.akwam_api.safe_get'), patch.object(AkwamAPI, '_links', side_effect=[partial, [exact]]):
            self.assertEqual(AkwamAPI().search('Breaking Bad', 'series'), [exact])

    def test_older_exact_match_on_second_page_and_year_filter(self):
        recent = [{'name': f'Knight {i}'} for i in range(24)]
        exact = {'name': 'The Dark Knight', 'year': '2008'}
        sequel = {'name': 'The Dark Knight Rises', 'year': '2012'}
        for query, expected in [('The Dark Knight', [exact, sequel]), ('The Dark Knight 2008', [exact])]:
            with patch('api.akwam_api.safe_get') as fetch, patch.object(
                    AkwamAPI, '_links', side_effect=[recent, recent, [sequel, exact]]):
                self.assertEqual(AkwamAPI().search(query), expected)
                self.assertIn('q=knight&section=movie&page=2', fetch.call_args.args[0])

    def test_repeated_search_page_stops_without_unrelated_movies(self):
        items = [{'name': f'Knight {i}'} for i in range(24)]
        with patch('api.akwam_api.safe_get') as fetch, patch.object(AkwamAPI, '_links', return_value=items):
            self.assertEqual(AkwamAPI().search('Dark Knight'), [])
            self.assertEqual(fetch.call_count, 3)

    def test_quality_resolution_prefers_quality_specific_download_page(self):
        page = '''
        <a href="#tab-1">480p</a>
        <div class="tab-content quality" id="tab-1">
          <a href="https://akwam.it/watch/7055/562/inception-1" class="link-btn link-show">watch</a>
          <a href="https://akwam.it/download/7055/562/inception-1" class="link-btn link-download">
            <span class="font-size-14 mr-auto">727.2 MB</span>
          </a>
        </div></div>
        '''
        response = Mock(content=page.encode())
        api = object.__new__(AkwamAPI)

        with patch('api.akwam_api.safe_get', return_value=response):
            qualities = api.get_qualities('https://akwam.it/movie/562/inception-1')

        self.assertEqual(len(qualities), 1)
        self.assertEqual(qualities[0]['quality'], '480p')
        self.assertEqual(
            qualities[0]['link_id'],
            'https://akwam.it/download/7055/562/inception-1',
        )

    def test_extracts_relative_media_with_query_and_html_entities(self):
        page = '<source type="video/mp4" src="/media/video.mp4?x=1&amp;y=2">'
        self.assertEqual(
            _extract_media_url(page, 'https://akwam.it/watch/1'),
            'https://akwam.it/media/video.mp4?x=1&y=2',
        )

    def test_legacy_files_keep_sizes_without_treating_the_size_as_quality(self):
        response = Mock(content=b"""
            <a href="/link/1">Download <span class="mr-auto">720 MB</span></a>
            <a href="/link/2">Watch 480p <span class="mr-auto">512 MB</span></a>
            <a href="/link/3" class="link-torrent">Download 1080p</a>""")
        with patch('api.akwam_api.safe_get', return_value=response):
            files = AkwamAPI().get_qualities('https://akwam.ss/movie/1/film')
        self.assertEqual([(f['quality'], f['size']) for f in files], [('Original', '720 MB'), ('480p', '512 MB')])

    def test_torrent_after_movie_download_does_not_replace_video(self):
        response = Mock(content=b"""
            <a href="#tab-2">720p</a><div id="tab-2">
            <a href="/watch/7811/642/example">Watch</a>
            <a class="link-download" href="/download/7811/642/example">
              <span class="mr-auto">835.0 MB</span></a>
            <a class="link-btn link-torrent" href="/download/7812/642/example"></a></div>""")
        with patch('api.akwam_api.safe_get', return_value=response):
            item, = AkwamAPI().get_qualities('https://akwam.ss/movie/642/example')
        self.assertEqual(item['size'], '835.0 MB')
        self.assertEqual(item['download_url'], 'https://akwam.ss/download/7811/642/example')

    def test_matching_watch_source_is_selected_by_quality(self):
        html = """<video><source size="1080" src="https://s1.dl365s.com/high.mp4">
            <source src="https://s2.dl365s.com/mid.mp4" size="720">
            <source src="https://s2.dl365s.com/film.480p.mp4"></video>"""
        url = 'https://akwam.ss/watch/7811/642/example'
        self.assertEqual(_extract_media_url(html, url, '720p'), 'https://s2.dl365s.com/mid.mp4')
        self.assertEqual(_extract_media_url(html, url, '480p'), 'https://s2.dl365s.com/film.480p.mp4')
        self.assertIsNone(_extract_media_url(html, url, '360p'))

    def test_downet_host_check_rejects_lookalikes(self):
        self.assertTrue(_is_downet_url('https://s205d1.downet.net/video.mp4'))
        self.assertTrue(_is_downet_url('https://s203d1.dl365s.com/download/1/2/video.mp4'))
        self.assertFalse(_is_downet_url('https://downet.net.example/video.mp4'))
        self.assertFalse(_is_downet_url('https://dl365s.com.example/video.mp4'))

    def test_resolver_stops_at_cdn_redirect_and_rejects_other_hosts(self):
        page = 'https://akwam.ss/download/123/fixture'
        media = 'https://s1.dl365s.com/video.mp4?k=a%26b'
        for target in (media, 'https://other.example/redirect', 'https://s1.dl365s.com.example/file.mp4'):
            redirect = Response()
            redirect.status_code = 302
            redirect.url = page
            redirect.headers['Location'] = target
            redirect._content_consumed = True
            with self.subTest(target=target), patch.object(Session, 'get', return_value=redirect) as get:
                session, actual, referer = AkwamAPI().get_fresh_stream_url(page)
                get.assert_called_once()
                self.assertFalse(get.call_args.kwargs['allow_redirects'])
                self.assertTrue(get.call_args.kwargs['stream'])
                if target == media:
                    self.assertEqual((actual, referer), (media, page))
                    session.close()
                else:
                    self.assertIsNone(actual)

    def test_resolver_does_not_read_video_content_as_markup(self):
        page = 'https://akwam.ss/download/123/fixture'
        video = Response()
        video.status_code = 200
        video.url = page
        video.headers['Content-Type'] = 'video/mp4'
        video.raw = Mock()
        video.iter_content = Mock(side_effect=AssertionError('Unexpected media read'))
        with patch.object(Session, 'get', return_value=video):
            self.assertEqual(AkwamAPI().get_fresh_stream_url(page), (None, None, None))
            video.raw.close.assert_called_once()

    def test_tls_fallback_is_limited_to_downet(self):
        response = Mock()
        session = Mock()
        session.get.side_effect = [SSLError('bad chain'), response]

        actual = _get_downet_media(
            session,
            'https://s205d1.downet.net/video.mp4',
            headers={'Range': 'bytes=0-99'},
            stream=True,
        )

        self.assertIs(actual, response)
        self.assertEqual(session.get.call_count, 2)
        self.assertNotIn('verify', session.get.call_args_list[0].kwargs)
        self.assertFalse(session.get.call_args_list[1].kwargs['verify'])

        other_session = Mock()
        other_session.get.side_effect = SSLError('bad chain')
        with self.assertRaises(SSLError):
            _get_downet_media(other_session, 'https://example.com/video.mp4')
        self.assertEqual(other_session.get.call_count, 1)

    def test_stream_preserves_range_and_reports_mp4_type(self):
        response = Mock()
        response.status_code = 206
        response.headers = {
            'content-type': 'application/octet-stream',
            'content-length': '100',
            'content-range': 'bytes 0-99/1000',
            'accept-ranges': 'bytes',
        }
        session = Mock()
        session.get.return_value = response

        api = object.__new__(AkwamAPI)
        api.get_fresh_stream_url = Mock(return_value=(
            session,
            'https://s205d1.downet.net/video.mp4',
            'https://akwam.it/watch/1',
        ))

        actual, info = api.stream_video(
            'https://akwam.it/watch/1',
            'bytes=0-99',
        )

        self.assertIs(actual, response)
        self.assertEqual(info['status_code'], 206)
        self.assertEqual(info['content_type'], 'video/mp4')
        self.assertEqual(info['content_range'], 'bytes 0-99/1000')
        self.assertEqual(
            session.get.call_args.kwargs['headers']['Range'],
            'bytes=0-99',
        )

    def test_transient_error_retries_the_same_range_once(self):
        for final_status in (206, 500):
            with self.subTest(final_status=final_status):
                first = Mock(status_code=500, headers={'content-type': 'text/html'})
                final = Mock(status_code=final_status, headers={})
                session = Mock()
                session.get.side_effect = [first, final]
                api = AkwamAPI()
                page = 'https://akwam.ss/download/123'
                api.get_fresh_stream_url = Mock(return_value=(
                    session, 'https://s1.dl365s.com/video.mp4', page))
                response, info = api.stream_video(page, 'bytes=400-499')
                self.assertIs(response, final)
                self.assertEqual(info['status_code'], final_status)
                first.close.assert_called_once()
                final.close.assert_not_called()
                self.assertEqual(session.get.call_count, 2)
                self.assertEqual(*session.get.call_args_list)
                self.assertEqual(session.get.call_args.kwargs['headers']['Range'], 'bytes=400-499')

    def test_non_transient_or_throttled_response_is_preserved(self):
        for status, headers in ((403, {}), (416, {}), (429, {}),
                                (503, {'retry-after': '20'}), (503, {'cf-mitigated': 'challenge'})):
            with self.subTest(status=status, headers=headers):
                session = Mock()
                session.get.return_value = Mock(status_code=status, headers=headers)
                api = AkwamAPI()
                page = 'https://akwam.ss/download/123'
                api.get_fresh_stream_url = Mock(return_value=(
                    session, 'https://s1.dl365s.com/video.mp4', page))
                response, info = api.stream_video(page, 'bytes=400-499')
                self.assertEqual(info['status_code'], status)
                response.close.assert_not_called()
                session.get.assert_called_once()

    def test_retries_failed_download_only_on_same_edition_watch_page(self):
        api = AkwamAPI()
        url = 'https://akwam.ss/download/7/10/film'
        watch = 'https://akwam.ss/watch/7/10/film'
        for status in (500, 403, 429):
            with self.subTest(status=status):
                first = Mock(status_code=status, headers={})
                api._stream_page = Mock(side_effect=[
                    (first, {'status_code': status}), (Mock(), {'status_code': 206})])
                _, info = api.stream_video(url, 'bytes=400-499', '720p', watch, True)
                if status == 500:
                    self.assertEqual(info['status_code'], 206)
                    api._stream_page.assert_called_with(watch, 'bytes=400-499', '720p', True)
                    first.close.assert_called_once()
                else:
                    self.assertEqual(info['status_code'], status)
                    api._stream_page.assert_called_once()

    def test_range_read_ahead_is_ordered_clipped_and_resumes_short_reads(self):
        url = 'https://akwam.ss/download/12'
        payload = bytes(range(180))
        fetched = []

        def cdn(session, media, headers, **kwargs):
            start, end = map(int, re.fullmatch(r'bytes=(\d+)-(\d+)', headers['Range']).groups())
            end = min(end, len(payload) - 1)
            fetched.append((start, end))
            res = Response()
            res.status_code = 206
            res.headers.update({'content-type': 'video/mp4', 'content-length': str(end - start + 1),
                                'content-range': f'bytes {start}-{end}/{len(payload)}'})
            res._content = payload[start:min(start + 12, end + 1) if start in (13, 77) else end + 1]
            res._content_consumed = True
            return res

        api = AkwamAPI()
        api.get_fresh_stream_url = Mock(return_value=(Session(), 'https://s1.dl365s.com/film.mp4', url))
        with patch('api.akwam_api._BLOCK', 32), patch('api.akwam_api._get_downet_media', cdn):
            response, info = api.stream_video(url, 'bytes=13-255', playback=True)
            self.assertEqual(info['content_range'], 'bytes 13-179/180')
            self.assertEqual(info['content_length'], '167')
            self.assertEqual(b''.join(response.iter_content(9)), payload[13:])
            self.assertIn((25, 44), fetched)
            self.assertIn((89, 108), fetched)
            self.assertTrue(response.cancelled.is_set())

    def test_range_read_ahead_does_not_append_html_or_bytes_from_another_file(self):
        api = AkwamAPI()
        url = 'https://akwam.ss/download/12'
        for kind, extent in [('text/html', 'bytes 32-63/100'), ('video/mp4', 'bytes 32-63/200')]:
            with self.subTest(content=kind), patch('api.akwam_api._BLOCK', 32):
                first = Response()
                first.headers.update({'content-type': 'video/mp4', 'content-range': 'bytes 0-31/100'})
                first.status_code = 206
                first._content, first._content_consumed = b'A' * 32, True
                second = Response()
                second.status_code = 206
                second.headers.update({'content-type': kind, 'content-range': extent})
                second._content, second._content_consumed = b'B' * 32, True
                api.get_fresh_stream_url = Mock(return_value=(Session(), 'https://s1.dl365s.com/film.mp4', url))
                with patch('api.akwam_api._get_downet_media', side_effect=[first, second]):
                    response, _ = api.stream_video(url, 'bytes=0-63', playback=True)
                    chunks = response.iter_content(32)
                    self.assertEqual(next(chunks), b'A' * 32)
                    with self.assertRaisesRegex(IOError, 'Invalid Akwam'):
                        next(chunks)
                    self.assertTrue(response.cancelled.is_set())


if __name__ == '__main__':
    unittest.main()
