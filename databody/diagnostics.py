"""在网页和渲染内核尚未可用时也能保存、显示启动诊断。"""
from __future__ import annotations

import logging
import platform
import sys
from pathlib import Path

from . import __version__
from .custom_builds import user_data_directory


def log_path() -> Path:
    return user_data_directory() / 'launch.log'


def configure_logging(mode: str, *, rotate=True) -> None:
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if rotate and path.exists() and path.stat().st_size > 1024 * 1024:
        path.replace(path.with_suffix('.previous.log'))
    handler = logging.FileHandler(path, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(process)d %(levelname)s %(name)s: %(message)s'))
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    # windowed 打包没有 stderr，pywebview / pythonnet 的异常仍需留存。
    if sys.stderr is None:
        sys.stderr = path.open('a', encoding='utf-8', buffering=1)
    if sys.stdout is None:
        sys.stdout = sys.stderr
    logging.info('启动 v%s / %s / %s / Python %s', __version__, mode,
                 platform.platform(), platform.python_version())


def diagnostic_report() -> str:
    path = log_path()
    details = path.read_bytes()[-24000:].decode('utf-8', errors='replace') if path.exists() else '尚无启动日志'
    return (f'数据体工具 v{__version__}\n系统：{platform.platform()}\n'
            f'Python：{platform.python_version()}\n日志：{path}\n\n{details}')
