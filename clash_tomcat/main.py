"""CLI and desktop entry point for Clash Tomcat."""

import argparse
import os
import signal
import sys
import time
import webbrowser

from . import __app_name__, __version__
from .app_service import AppService
from .cli import SUBCOMMANDS, clear_daemon_info, cmd_interactive_cli, run_cli_command, write_daemon_info
from .config import get_app_dirs, get_arch
from .desktop_ui import can_use_gtk_webview, run_desktop_window
from .web_server import WebUIServer


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        prog="clash-tomcat",
        description="%s v%s - Mihomo (Clash.Meta) Proxy Client for Ubuntu" % (__app_name__, __version__),
        epilog=(
            "CLI subcommands (for headless/SSH control):\n"
            "  start | stop | restart | status | cli\n"
            "  sub {list,add,use,update,del} | mode [rule|global|direct]\n"
            "  proxy [on|off|status] | tun [on|off|status]\n"
            "  node {list,select,test} | test [url] | logs"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--headless", action="store_true", help="Run without GTK window (Web UI only)")
    parser.add_argument("--cli", action="store_true", help="Launch interactive terminal configuration menu")
    parser.add_argument("--browser", action="store_true", help="Open Web UI in default web browser instead of WebKit2")
    parser.add_argument("--silent", action="store_true", help="Start minimized to system tray")
    parser.add_argument("--port", type=int, default=0, help="Override local Web UI port")
    parser.add_argument("--version", action="store_true", help="Print version and exit")
    return parser.parse_args(argv)


def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)

    # Dispatch subcommands cleanly (supports `--port N <subcommand> ...` or `<subcommand> ...`)
    for token in raw_argv:
        if token.startswith("-"):
            continue
        if token in SUBCOMMANDS:
            return run_cli_command(raw_argv)
        break

    args = parse_args(raw_argv)
    if args.version:
        print("%s %s (arch=%s)" % (__app_name__, __version__, get_arch()))
        return 0

    dirs = get_app_dirs()
    if args.cli:
        return cmd_interactive_cli(args, dirs)

    service = AppService(dirs=dirs)
    port = args.port or int(service.settings.get("ui_port", 19098))
    silent = args.silent or bool(service.settings.get("silent_start", False))

    web_server = WebUIServer(service, host="127.0.0.1", port=port)
    url = web_server.start()
    service.start()
    write_daemon_info(dirs, os.getpid(), url)

    def _cleanup():
        service.stop()
        web_server.stop()
        clear_daemon_info(dirs)

    def _handle_sig(_signum, _frame):
        _cleanup()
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

    _cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
