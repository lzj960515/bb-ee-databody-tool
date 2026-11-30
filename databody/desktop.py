"""用系统 WebView2 显示打包在本地的网页界面。"""
import logging
from pathlib import Path
from threading import Event

from .desktop_api import DesktopAPI
from .service import application_directory


def run_desktop(ready_path: Path) -> None:
    import webview

    frontend = application_directory() / "frontend" / "index.html"
    api = DesktopAPI()
    rendered = Event()

    def acknowledge(path):
        # 监督进程在启动完成后退出；页面重载继续复用原窗口。
        if path.parent.exists():
            path.touch()

    def frontend_ready():
        rendered.set()
        acknowledge(ready_path)

    def frontend_failed():
        if not rendered.is_set():
            acknowledge(ready_path.with_suffix('.failed'))

    api._frontend_ready = frontend_ready
    api._frontend_failed = frontend_failed
    window = webview.create_window(
        "苍翼：混沌效应 · 数据体工具",
        url=frontend.resolve().as_uri(),
        js_api=api,
        width=1280,
        height=880,
        min_size=(1050, 720),
        background_color="#f4f5f7",
    )
    api._window = window
    window.events.closed += api._updates.cancel
    # file:// 直接载入打包资源，不启动本地 HTTP 服务。
    def verify_renderer():
        # pywebview 即使指定 edgechromium，也可能静默回退到 IE。
        logging.info('独立窗口渲染器：%s', webview.guilib.renderer)
        if webview.guilib.renderer != 'edgechromium':
            logging.error('不支持的渲染器：%s', webview.guilib.renderer)
            ready_path.with_suffix('.failed').touch()
            window.destroy()

    webview.start(verify_renderer, gui="edgechromium", http_server=False)


if __name__ == "__main__":
    from .startup import main
    main()
