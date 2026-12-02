"""CLI and desktop entry point for Clash Tomcat."""

import argparse
import os
import signal
import sys
import time
import webbrowser

from . import __app_name__, __version__
from .app_service import AppService
from .config import get_app_dirs, get_arch
from .desktop_ui import can_use_gtk_webview, run_desktop_window
from .web_server import WebUIServer


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="clash-tomcat",
        description="%s v%s - Mihomo (Clash.Meta) Desktop Proxy Client for Ubuntu" % (__app_name__, __version__),
    )
    parser.add_argument("--headless", action="store_true", help="Run without GTK window (Web UI only)")
    parser.add_argument("--browser", action="store_true", help="Open Web UI in default web browser instead of WebKit2")
    parser.add_argument("--silent", action="store_true", help="Start minimized to system tray")
    parser.add_argument("--port", type=int, default=0, help="Override local Web UI port")
    parser.add_argument("--version", action="store_true", help="Print version and exit")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.version:
        print("%s %s (arch=%s)" % (__app_name__, __version__, get_arch()))
        return 0

    dirs = get_app_dirs()
    service = AppService(dirs=dirs)
    port = args.port or int(service.settings.get("ui_port", 19098))
    silent = args.silent or bool(service.settings.get("silent_start", False))

    web_server = WebUIServer(service, host="127.0.0.1", port=port)
    url = web_server.start()
    service.start()

    def _handle_sig(_signum, _frame):
        service.stop()
        web_server.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    use_gtk = (not args.headless) and (not args.browser) and can_use_gtk_webview()

    if use_gtk:
        try:
            run_desktop_window(service, url, silent=silent)
        except Exception as e:
            print("Desktop shell fallback (%s). Web UI available at: %s" % (e, url))
            if not args.headless:
                try:
                    webbrowser.open(url)
                except Exception:
                    pass
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
    else:
        print("%s v%s running at: %s" % (__app_name__, __version__, url))
        if args.browser and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            try:
                webbrowser.open(url)
            except Exception:
                pass
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass

    service.stop()
    web_server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
