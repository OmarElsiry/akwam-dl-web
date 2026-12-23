import unittest
from unittest.mock import Mock, patch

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

    def test_downet_host_check_rejects_lookalikes(self):
        self.assertTrue(_is_downet_url('https://s205d1.downet.net/video.mp4'))
        self.assertTrue(_is_downet_url('https://s203d1.dl365s.com/download/1/2/video.mp4'))
        self.assertFalse(_is_downet_url('https://downet.net.example/video.mp4'))
        self.assertFalse(_is_downet_url('https://dl365s.com.example/video.mp4'))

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


if __name__ == '__main__':
    unittest.main()
