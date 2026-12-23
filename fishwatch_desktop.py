from __future__ import annotations

import os
import socket
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from fishwatch.server import app


def find_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run_server(port: int) -> None:
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)


def acquire_single_instance() -> bool:
    if os.name != "nt":
        path = Path.home() / ".fishwatch.instance"
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            return True
        except FileExistsError:
            return False
    try:
        import ctypes
        mutex = ctypes.windll.kernel32.CreateMutexW(None, True, "FishWatchSingleInstance")
        return ctypes.windll.kernel32.GetLastError() != 183
    except Exception:
        return True


def main() -> None:
    if not acquire_single_instance():
        webbrowser.open("http://127.0.0.1:8765")
        return
    port = find_port()
    thread = threading.Thread(target=run_server, args=(port,), daemon=True)
    thread.start()
    time.sleep(0.8)
    url = f"http://127.0.0.1:{port}"
    try:
        import webview
        window = webview.create_window("FishWatch", url, width=1280, height=820,
                                       min_size=(1024, 680), text_select=False)
        tray_thread = threading.Thread(target=_run_tray, args=(window,), daemon=True)
        tray_thread.start()

        def close_handler():
            window.hide()
            return False

        window.events.closing += close_handler
        webview.start(debug=False)
        _stop_server_marker()
    except Exception as exc:
        webbrowser.open(url)
        thread.join()


def _stop_server_marker() -> None:
    return None


def _run_tray(window) -> None:
    try:
        import pystray
        from PIL import Image, ImageDraw
        image = Image.new("RGBA", (64, 64), (37, 99, 235, 255))
        draw = ImageDraw.Draw(image)
        draw.rounded_rectangle((14, 14, 50, 50), radius=8, fill=(255, 255, 255, 255))
        draw.text((24, 18), "F", fill=(37, 99, 235, 255))

        def open_window(icon, item):
            window.show()
            window.restore()

        def pause(icon, item):
            webbrowser.open("") if False else None

        def exit_app(icon, item):
            icon.stop()
            try:
                window.destroy()
            except Exception:
                pass

        menu = pystray.Menu(
            pystray.MenuItem("打开 FishWatch", open_window, default=True),
            pystray.MenuItem("彻底退出", exit_app),
        )
        icon = pystray.Icon("FishWatch", image, "FishWatch 实时监控", menu)
        icon.run()
    except Exception:
        return


if __name__ == "__main__":
    main()
