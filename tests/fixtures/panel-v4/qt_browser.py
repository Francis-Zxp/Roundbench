"""Windows 受管底盘不能运行独立 Edge 时，提供一个无痕 Qt WebEngine 测试页。"""
import os
from pathlib import Path
import socket
import sys

with socket.socket() as sock:
    sock.bind(('127.0.0.1', 0))
    port = sock.getsockname()[1]
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
os.environ['QT_OPENGL'] = 'software'
os.environ['QT_QUICK_BACKEND'] = 'software'
os.environ['QTWEBENGINE_REMOTE_DEBUGGING'] = f'127.0.0.1:{port}'
os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = (
    '--single-process --in-process-gpu --enable-webgl --ignore-gpu-blocklist --disable-background-networking '
    '--use-gl=angle --use-angle=swiftshader --enable-unsafe-swiftshader --disable-gpu-compositing --disable-gpu-rasterization')

from PySide6.QtCore import QUrl
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

app = QApplication(['panel-v4-smoke'])
view = QWebEngineView()
profile = QWebEngineProfile(view)
# 草稿链接可以检查，禁止 Qt 把自定义协议交给本机应用。
profile.settings().setUnknownUrlSchemePolicy(QWebEngineSettings.UnknownUrlSchemePolicy.DisallowUnknownUrlSchemes)
if len(sys.argv) > 2:
    def save_download(request):
        request.setDownloadDirectory(sys.argv[2])
        request.accept()
    profile.downloadRequested.connect(save_download)
view.setPage(QWebEnginePage(profile, view))
view.resize(1600, 1000)
view.show()


def ready(ok):
    if ok:
        view.loadFinished.disconnect(ready)
        Path(sys.argv[1]).write_text(str(port), encoding='ascii')


view.loadFinished.connect(ready)
view.load(QUrl('about:blank'))
sys.exit(app.exec())
