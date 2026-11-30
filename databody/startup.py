"""监督独立窗口启动，在渲染器失败时提供不依赖网页的恢复入口。"""
from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .diagnostics import configure_logging, log_path


def wait_for_startup(process, ready_path: Path, *, timeout=30) -> str:
    deadline = time.monotonic() + timeout
    while True:
        if ready_path.with_suffix('.failed').exists():
            return 'failed'
        if ready_path.exists():
            return 'ready'
        if process.poll() is not None:
            return 'exited'
        if time.monotonic() >= deadline:
            return 'timeout'
        time.sleep(.05)


def _stop_child(process) -> None:
    if process.poll() is None:
        # 打包程序还有 onefile 外层进程，一起释放渲染器与 EXE。
        subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                       capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, check=False)
        process.wait(timeout=10)


def _run_desktop() -> bool:
    with tempfile.TemporaryDirectory(prefix='bb-ee-startup-') as directory:
        ready_path = Path(directory) / 'ready'
        arguments = [sys.executable]
        if not getattr(sys, 'frozen', False):
            arguments.append(str(Path(__file__).resolve().parent.parent / 'launch.py'))
        arguments.extend(['--desktop-child', str(ready_path)])
        environment = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT='1')
        process = subprocess.Popen(arguments, env=environment, creationflags=subprocess.CREATE_NO_WINDOW)
        status = wait_for_startup(process, ready_path)
        if status == 'ready':
            return True
        if status == 'exited' and process.returncode == 0:
            return True
        logging.error('独立窗口启动未完成：%s / exit=%s', status, process.poll())
        _stop_child(process)
        return False


def main() -> None:
    child = len(sys.argv) == 3 and sys.argv[1] == '--desktop-child'
    configure_logging('独立窗口子进程' if child else '启动器', rotate=not child)
    try:
        if child:
            from .desktop import run_desktop
            run_desktop(Path(sys.argv[2]))
            return
        if '--browser' not in sys.argv and _run_desktop():
            return
        if '--browser' not in sys.argv:
            choice = ctypes.windll.user32.MessageBoxW(None,
                '独立窗口未能完成启动，可能是 WebView2 缺失、损坏或页面载入失败。\n\n'
                '是否改用浏览器兼容模式？完整存档功能仍可使用，无需重装 WebView2。\n\n'
                f'诊断日志已保存：\n{log_path()}\n\n'
                '修复 WebView2 可访问：https://go.microsoft.com/fwlink/p/?LinkId=2124703',
                '数据体工具 · 启动失败', 0x24)
            if choice != 6:
                return
        from .browser_host import run_browser
        run_browser()
    except Exception:
        logging.exception('工具启动失败')
        if child:
            raise SystemExit(1)
        ctypes.windll.user32.MessageBoxW(None,
            f'工具未能启动。请将以下日志发给作者：\n{log_path()}\n\n'
            '也可从便携包的“浏览器兼容模式.cmd”重新打开。', '数据体工具 · 启动失败', 0x10)
