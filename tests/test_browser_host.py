"""兼容模式必须保留桌面 API，同时只接受本次本机页面的请求。"""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import Mock

from databody.browser_host import BrowserServer


class BrowserHostTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.frontend = Path(self.temporary.name)
        (self.frontend / 'index.html').write_text('<h1>工具</h1>', encoding='utf-8')
        (self.frontend / 'styles.css').write_text('body{color:blue}', encoding='utf-8')
        self.api = Mock()
        self.api.get_initial_data.return_value = {'ok': True, 'data': {'version': 'test'}}
        self.server = BrowserServer(self.api, self.frontend)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()

    def request(self, path, *, method='GET', payload=None, headers=None):
        data = None if payload is None else json.dumps(payload).encode()
        request = urllib.request.Request(self.server.origin + path, data=data,
                                         method=method, headers=headers or {})
        try:
            return urllib.request.urlopen(request, timeout=2)
        except urllib.error.HTTPError as error:
            return error

    def test_session_page_and_local_assets_load_without_webview(self):
        with self.request(self.server.prefix + 'index.html') as response:
            self.assertEqual(response.status, 200)
            self.assertIn('工具', response.read().decode())
        with self.request(self.server.prefix + 'styles.css') as response:
            self.assertEqual(response.headers['Content-Type'], 'text/css; charset=utf-8')
        with self.request(self.server.prefix + 'host.js') as response:
            self.assertIn(b'DataBodyTransport', response.read())

    def test_authorized_call_preserves_api_response(self):
        with self.request(self.server.prefix + 'api/get_initial_data', method='POST',
                          payload=[], headers={'Origin': self.server.origin}) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.load(response), self.api.get_initial_data.return_value)
        self.api.get_initial_data.assert_called_once_with()

    def test_websites_and_unknown_sessions_cannot_call_local_api(self):
        for path, headers in [
            (self.server.prefix + 'api/save_bodies', {'Origin': 'https://example.com'}),
            (self.server.prefix + 'api/save_bodies', {}),
            ('/wrong/api/save_bodies', {'Origin': self.server.origin}),
            (self.server.prefix + 'api/save_bodies', {'Origin': self.server.origin, 'Host': 'evil.test'}),
        ]:
            with self.request(path, method='POST', payload=[], headers=headers) as response:
                self.assertIn(response.status, (403, 404))
        self.api.save_bodies.assert_not_called()

    def test_only_explicit_api_and_assets_are_exposed(self):
        for method in ('_load_save', '__class__', 'missing'):
            with self.request(self.server.prefix + 'api/' + method, method='POST',
                              payload=[], headers={'Origin': self.server.origin}) as response:
                self.assertEqual(response.status, 404)
        for asset in ('../data/catalog.json', '%2e%2e/launch.py', 'missing.js'):
            with self.request(self.server.prefix + asset) as response:
                self.assertEqual(response.status, 404)
        with self.request(self.server.prefix + 'api/get_initial_data') as response:
            self.assertEqual(response.status, 404)

    def test_invalid_arguments_return_error_and_server_remains_usable(self):
        with self.request(self.server.prefix + 'api/get_initial_data', method='POST',
                          payload={}, headers={'Origin': self.server.origin}) as response:
            self.assertEqual(response.status, 400)
        self.api.get_initial_data.side_effect = ValueError('测试错误')
        with self.request(self.server.prefix + 'api/get_initial_data', method='POST',
                          payload=[], headers={'Origin': self.server.origin}) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(json.load(response), {'ok': False, 'error': '测试错误'})
