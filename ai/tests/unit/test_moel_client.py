from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from app.collectors.moel import client


class MoelRequestTests(unittest.TestCase):
    def setUp(self):
        self.clock = 0.0
        self.enterContext(patch.object(client, '_last_request', None))
        self.enterContext(patch.object(client, 'REQUEST_INTERVAL', 1.0))
        self.enterContext(patch.object(client.time, 'monotonic', side_effect=lambda: self.clock))
        self.sleep = self.enterContext(patch.object(client.time, 'sleep', side_effect=self.advance))
        self.response = MagicMock()
        self.response.__enter__.return_value = self.response
        self.response.text = 'recovered'
        self.get = self.enterContext(patch.object(client.session, 'get', return_value=self.response))

    def advance(self, seconds):
        self.clock += seconds

    def test_html_and_download_share_interval_and_cached_file_skips_request(self):
        contents = bytes.fromhex('D0CF11E0A1B11AE1') + b'HWP fixture'
        self.response.iter_content.return_value = [contents]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '1.hwp'
            client.fetch_html('https://www.moel.go.kr/list.do')
            self.assertEqual(self.clock, 0)

            self.assertEqual(client.download_file('https://www.moel.go.kr/file.do', path), path)
            self.assertEqual(self.clock, 1)
            self.assertEqual(path.read_bytes(), contents)

            self.assertEqual(client.download_file('https://www.moel.go.kr/file.do', path), path)

        self.assertEqual(self.get.call_count, 2)
        self.sleep.assert_called_once_with(1.0)
        self.assertIn('SafeSiren', client.session.headers['User-Agent'])
        self.assertEqual(self.get.call_args.kwargs, {'timeout': (10, 60), 'stream': True})

    def test_failed_request_is_throttled_on_retry(self):
        self.get.side_effect = [client.requests.ConnectionError('temporary failure'), self.response]

        with self.assertRaises(client.requests.ConnectionError):
            client.fetch_html('https://www.moel.go.kr/list.do')

        self.assertEqual(client.fetch_html('https://www.moel.go.kr/list.do'), 'recovered')
        self.sleep.assert_called_once_with(1.0)
        self.assertEqual(self.get.call_count, 2)

    def test_elapsed_interval_does_not_add_wait(self):
        client.fetch_html('https://www.moel.go.kr/list.do')
        self.clock = 3.0
        client.fetch_html('https://www.moel.go.kr/list.do')

        self.sleep.assert_called_once_with(0)
