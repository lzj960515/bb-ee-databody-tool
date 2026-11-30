"""只向本机本次会话提供完整工具页面，复用桌面事务边界。"""
from __future__ import annotations

import json
import logging
import secrets
import threading
import webbrowser
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .desktop_api import DesktopAPI
from .diagnostics import diagnostic_report, log_path
from .service import application_directory
from .update_installer import WindowsUpdateInstaller
from .updates import UpdateService

API_METHODS = frozenset({
    'get_initial_data', 'list_builds', 'describe_build', 'describe_owned_strategies',
    'list_custom_builds', 'save_custom_build', 'delete_custom_build', 'describe_custom_build',
    'discover_saves', 'load_save', 'browse_save', 'save_bodies', 'restore_backup',
    'check_for_updates', 'get_update_status', 'prepare_update', 'install_update',
    'frontend_ready', 'report_frontend_error', 'get_diagnostics',
})
ASSETS = {'index.html': 'text/html', 'styles.css': 'text/css',
          'model.js': 'text/javascript', 'app.js': 'text/javascript',
          'startup.js': 'text/javascript'}


class BrowserServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, api: DesktopAPI, frontend: Path):
        self.api = api
        self.frontend = frontend
        self.prefix = '/' + secrets.token_urlsafe(32) + '/'
        super().__init__(('127.0.0.1', 0), BrowserRequestHandler)
        self.origin = f'http://127.0.0.1:{self.server_port}'
        self.url = self.origin + self.prefix + 'index.html'


class BrowserRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        # 会话口令和存档输入不写入访问日志。
        pass

    def _route(self):
        server = self.server
        if self.headers.get('Host') != urlsplit(server.origin).netloc:
            self.send_error(403)
            return None
        path = urlsplit(self.path).path
        if not path.startswith(server.prefix):
            self.send_error(404)
            return None
        return path[len(server.prefix):]

    def _send(self, content: bytes, content_type: str, status=200):
        self.send_response(status)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        route = self._route()
        if route is None:
            return
        if route == 'host.js':
            script = """window.DataBodyTransport = function(method, args) {
                return fetch('api/' + method, {method:'POST', headers:{'Content-Type':'application/json'},
                    body:JSON.stringify(args), credentials:'omit'}).then(function(response) {
                        if (!response.ok) throw new Error('本地服务请求失败：' + response.status);
                        return response.json();
                    });
            };"""
            self._send(script.encode(), 'text/javascript')
        elif route in ASSETS:
            try:
                content = (self.server.frontend / route).read_bytes()
            except OSError:
                logging.exception('兼容页面资源无法读取：%s', route)
                self.send_error(404)
                return
            if route == 'index.html':
                content = content.replace(b'<script src="startup.js"',
                    b'<script src="host.js"></script><script src="startup.js"')
            self._send(content, ASSETS[route])
        else:
            self.send_error(404)

    def do_POST(self):
        route = self._route()
        if route is None:
            return
        if self.headers.get('Origin') != self.server.origin:
            self.send_error(403)
            return
        method = route.removeprefix('api/')
        if not route.startswith('api/') or method not in API_METHODS:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 1024 * 1024:
                raise ValueError('请求大小不正确')
            args = json.loads(self.rfile.read(length))
            if not isinstance(args, list):
                raise ValueError('调用参数必须是数组')
        except (ValueError, UnicodeError) as error:
            self._send(json.dumps({'ok': False, 'error': str(error)}).encode(), 'application/json', 400)
            return
        try:
            result = getattr(self.server.api, method)(*args)
        except Exception as error:
            logging.exception('兼容模式 API 失败：%s', method)
            result = {'ok': False, 'error': str(error)}
        self._send(json.dumps(result, ensure_ascii=False).encode(), 'application/json')


class BrowserWindow:
    """原生控制窗拥有服务器生命周期和文件对话框；浏览器仅展示业务页面。"""
    def __init__(self, root):
        self.root = root

    def _on_ui_thread(self, operation):
        result = Future()

        def execute():
            try:
                result.set_result(operation())
            except Exception as error:
                result.set_exception(error)

        self.root.after(0, execute)
        return result.result()

    def create_file_dialog(self, *, directory, allow_multiple=False, file_types=()):
        from tkinter import filedialog
        pattern = '*.bak' if any('*.bak' in item for item in file_types) else '*'
        selected = self._on_ui_thread(lambda: filedialog.askopenfilename(
            parent=self.root, title='选择存档或备份', initialdir=directory,
            filetypes=[('游戏存档或备份', pattern)]))
        return (selected,) if selected else None

    def create_confirmation_dialog(self, title, message):
        from tkinter import messagebox
        return self._on_ui_thread(lambda: messagebox.askyesno(title, message, parent=self.root))

    def destroy(self):
        self.root.after(0, self.root.destroy)


def run_browser() -> None:
    import tkinter as tk
    from tkinter import messagebox, ttk

    root = tk.Tk()
    root.title('数据体工具 · 浏览器兼容模式')
    root.geometry('560x250')
    root.minsize(480, 250)
    updates = UpdateService(installer=WindowsUpdateInstaller(restart_arguments=('--browser',)))
    api = DesktopAPI(update_service=updates)
    api._window = BrowserWindow(root)
    server = BrowserServer(api, application_directory() / 'frontend')
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def open_page():
        try:
            if not webbrowser.open(server.url):
                raise OSError('系统未能打开默认浏览器，请复制下方地址到 Chrome、Edge 或 Firefox。')
        except OSError as error:
            logging.exception('打开浏览器失败')
            messagebox.showerror('打开浏览器失败', str(error), parent=root)

    def copy_diagnostics():
        root.clipboard_clear()
        root.clipboard_append(diagnostic_report())
        root.update()
        messagebox.showinfo('已复制诊断', f'可将诊断信息发给作者。\n日志：{log_path()}', parent=root)

    frame = ttk.Frame(root, padding=18)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='已启动浏览器兼容模式', font=('Microsoft YaHei UI', 14)).pack(anchor='w')
    ttk.Label(frame, text='在浏览器中使用完整工具，无需 WebView2。\n使用期间请保留此窗口；关闭此窗口会退出工具。').pack(anchor='w', pady=12)
    address = ttk.Entry(frame)
    address.insert(0, server.url)
    address.configure(state='readonly')
    address.pack(fill='x', pady=(0, 14))
    buttons = ttk.Frame(frame)
    buttons.pack(fill='x')
    ttk.Button(buttons, text='打开工具页面', command=open_page).pack(side='left')
    ttk.Button(buttons, text='复制诊断信息', command=copy_diagnostics).pack(side='left', padx=8)
    ttk.Button(buttons, text='退出工具', command=root.destroy).pack(side='right')
    root.after(100, open_page)
    logging.info('浏览器兼容模式本地服务已启动')
    try:
        root.mainloop()
    finally:
        api._updates.cancel()
        server.shutdown()
        server.server_close()
