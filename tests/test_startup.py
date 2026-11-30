"""独立窗口启动卡住时，监督进程必须能判定失败并保留诊断。"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from databody.startup import wait_for_startup
from databody.desktop import run_desktop


class StartupTests(unittest.TestCase):
    def test_ie_fallback_is_rejected_and_later_errors_do_not_invalidate_ready_window(self):
        for renderer in ('mshtml', 'edgechromium'):
            with self.subTest(renderer=renderer), tempfile.TemporaryDirectory() as directory:
                ready = Path(directory) / 'ready'
                webview = MagicMock()
                webview.guilib.renderer = renderer

                def start(verify_renderer, **_kwargs):
                    verify_renderer()
                    api = webview.create_window.call_args.kwargs['js_api']
                    if renderer == 'edgechromium':
                        self.assertTrue(api.frontend_ready()['ok'])
                        api.report_frontend_error('检查更新超时')

                webview.start.side_effect = start
                with patch.dict(sys.modules, webview=webview):
                    run_desktop(ready)
                self.assertEqual(ready.exists(), renderer == 'edgechromium')
                self.assertEqual(ready.with_suffix('.failed').exists(), renderer == 'mshtml')
                self.assertEqual(webview.create_window.return_value.destroy.called, renderer == 'mshtml')

    def test_only_frontend_ready_acknowledges_success(self):
        with tempfile.TemporaryDirectory() as directory:
            ready = Path(directory) / 'ready'
            process = subprocess.Popen([sys.executable, '-c',
                'import pathlib,sys,time; pathlib.Path(sys.argv[1]).touch(); time.sleep(10)', str(ready)])
            try:
                self.assertEqual(wait_for_startup(process, ready, timeout=3), 'ready')
            finally:
                process.terminate()
                process.wait()

    def test_white_window_without_frontend_acknowledgement_times_out(self):
        with tempfile.TemporaryDirectory() as directory:
            process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(10)'])
            try:
                self.assertEqual(wait_for_startup(process, Path(directory) / 'ready', timeout=.1), 'timeout')
            finally:
                process.terminate()
                process.wait()

    def test_initialization_crash_does_not_wait_for_full_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            process = subprocess.Popen([sys.executable, '-c', 'raise SystemExit(1)'])
            self.assertEqual(wait_for_startup(process, Path(directory) / 'ready', timeout=3), 'exited')
            process.wait()
