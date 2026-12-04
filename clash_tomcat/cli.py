"""Headless CLI subcommands, daemon management, and interactive terminal menu for Clash Tomcat."""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

from . import __app_name__, __version__
from .config import get_app_dirs, get_arch, load_settings, save_settings
from .core_manager import CoreManager
from .profile_manager import ProfileManager
from .site_tester import PRESET_SITES, test_sites
from .system_proxy import (
    apply_system_proxy,
    get_bashrc_path,
    get_bashrc_proxy_status,
    get_system_proxy_status,
    set_bashrc_proxy_autostart,
    write_proxy_env_file,
)


SUBCOMMANDS = (
    "cli",
    "help",
    "start",
    "stop",
    "restart",
    "status",
    "sub",
    "mode",
    "proxy",
    "tun",
    "node",
    "test",
    "logs",
)

_BACK_TOKENS = ("b", "back", "prev", "p", "上一项", "返回")
_QUIT_TOKENS = ("q", "quit", "exit", "menu", "主菜单")
_HELP_TOKENS = ("h", "help", "?")


def _use_color():
    return (not os.environ.get("NO_COLOR")) and (os.environ.get("TERM", "") != "dumb")


def _c(text, code):
    if (not _use_color()) or (not code):
        return text
    return "\033[%sm%s\033[0m" % (code, text)


def _c_title(text):
    return _c(text, "1;36")


def _c_ok(text):
    return _c(text, "1;32")


def _c_warn(text):
    return _c(text, "1;33")


def _c_err(text):
    return _c(text, "1;31")


def _c_cyan(text):
    return _c(text, "36")


def _c_key(text):
    return _c(text, "1;96" if os.name != "nt" else "1;36")


def _c_term(text):
    return _c(text, "1;35")


def _is_back(text):
    return (text or "").strip().lower() in _BACK_TOKENS


def _is_quit(text):
    return (text or "").strip().lower() in _QUIT_TOKENS


def _is_help(text):
    return (text or "").strip().lower() in _HELP_TOKENS


def print_detailed_help():
    """Print full CLI subcommand reference (shown on `clash-tomcat help`)."""
    print(
        """=== %s v%s CLI Help ===

Interactive CLI (recommended):
  clash-tomcat cli                  Step-by-step VPN setup wizard & single-item menu

Daemon & Status:
  clash-tomcat start [-f]           Start background headless daemon (-f foreground)
  clash-tomcat stop                 Stop daemon and restore system proxy
  clash-tomcat restart              Restart Mihomo core
  clash-tomcat status               Show daemon, core, profile, mode, proxy, TUN & traffic

Subscription Profiles:
  clash-tomcat sub list             List saved subscriptions
  clash-tomcat sub add <URL> [--name NAME] [--use-proxy] [--no-activate]
                                    Import Clash/Mihomo subscription URL
  clash-tomcat sub use <ID|NAME>    Activate a subscription profile
  clash-tomcat sub update [ID|NAME] Update one or all remote subscriptions
  clash-tomcat sub del <ID|NAME>    Delete a profile

Proxy Mode, Nodes & Network:
  clash-tomcat mode [rule|global|direct]
                                    Get or switch proxy mode
  clash-tomcat proxy [on|off|status]
                                    Toggle system proxy (GNOME/KDE + proxy.env)
  clash-tomcat tun [on|off|status]  Toggle TUN virtual NIC mode
  clash-tomcat node list [GROUP]    List proxy groups and nodes
  clash-tomcat node select [GROUP] <NODE>
                                    Select a node in a proxy group
  clash-tomcat node test [GROUP]    Measure node latency

Diagnostics & Launch Flags:
  clash-tomcat test [URL] [--direct]
                                    Test site connectivity (Google/YT/GitHub/etc.)
  clash-tomcat logs [-n LINES]      Show recent core/app logs
  clash-tomcat help                 Show this detailed command reference
  clash-tomcat [--headless|--browser|--silent|--port PORT|--version]
"""
        % (__app_name__, __version__)
    )


def _daemon_file(dirs):
    return os.path.join(dirs["base"], "daemon.json")


def write_daemon_info(dirs, pid, url):
    path = _daemon_file(dirs)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"pid": int(pid), "url": url, "started_at": int(time.time())}, f)


def clear_daemon_info(dirs):
    path = _daemon_file(dirs)
    if os.path.exists(path):
        try:
            os.remove(path)
        except Exception:
            pass


def read_daemon_info(dirs):
    path = _daemon_file(dirs)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _api_base(dirs, override_port=0):
    if override_port:
        return "http://127.0.0.1:%d" % int(override_port)
    info = read_daemon_info(dirs)
    if info and info.get("url"):
        return info["url"].rstrip("/")
    settings = load_settings(dirs)
    return "http://127.0.0.1:%d" % int(settings.get("ui_port", 19098))


class DaemonClient(object):
    """Lightweight HTTP client for talking to a running Clash Tomcat instance."""

    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def is_alive(self):
        try:
            self.get("/api/state", timeout=1.5)
            return True
        except Exception:
            return False

    def get(self, path, timeout=8.0):
        resp = self._opener.open(self.base_url + path, timeout=timeout)
        return json.loads(resp.read().decode("utf-8", errors="replace"))

    def post(self, path, body=None, timeout=25.0):
        data = json.dumps(body or {}).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            resp = self._opener.open(req, timeout=timeout)
            return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                err_obj = json.loads(raw)
                raise RuntimeError(err_obj.get("error") or raw)
            except ValueError:
                raise RuntimeError(raw or str(e))


def _format_bytes(num):
    n = float(num or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024.0 or unit == "TB":
            if unit == "B":
                return "%d B" % int(n)
            return "%.2f %s" % (n, unit)
        n /= 1024.0
    return "%.2f TB" % n


def _resolve_profile(profiles, query):
    q = (query or "").strip()
    if not q:
        return None
    for p in profiles:
        if p.get("id") == q:
            return p
    for p in profiles:
        if p.get("name") == q:
            return p
    q_low = q.lower()
    matches = [p for p in profiles if q_low in (p.get("name") or "").lower() or q_low in (p.get("id") or "").lower()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise RuntimeError("Multiple profiles match '%s': %s" % (q, ", ".join(m.get("name", "") for m in matches)))
    return None


def cmd_start(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    if client.is_alive():
        st = client.get("/api/state")
        print("%s is already running at %s (core=%s)" % (__app_name__, client.base_url, "running" if st["core"]["running"] else "stopped"))
        return 0

    port = getattr(args, "port", 0) or int(load_settings(dirs).get("ui_port", 19098))
    log_path = os.path.join(dirs["logs_dir"], "daemon.log")
    cmd = [sys.executable, "-m", "clash_tomcat.main", "--headless", "--port", str(port)]

    if getattr(args, "foreground", False):
        return subprocess.call(cmd)

    log_fp = open(log_path, "a", encoding="utf-8")
    popen_kw = {
        "stdin": subprocess.DEVNULL,
        "stdout": log_fp,
        "stderr": subprocess.STDOUT,
    }
    if os.name != "nt":
        popen_kw["preexec_fn"] = os.setsid
    proc = subprocess.Popen(cmd, **popen_kw)
    log_fp.close()

    probe = DaemonClient("http://127.0.0.1:%d" % port)
    for _ in range(40):
        if proc.poll() is not None:
            print("Failed to start daemon (exit=%d). Check %s" % (proc.returncode, log_path), file=sys.stderr)
            return 1
        if probe.is_alive():
            st = probe.get("/api/state")
            print("Started %s daemon (pid=%d)" % (__app_name__, proc.pid))
            print("  Web UI:  %s" % probe.base_url)
            print("  Core:    %s (%s)" % ("running" if st["core"]["running"] else "stopped", st["core"].get("version") or "--"))
            print("  Log:     %s" % log_path)
            return 0
        time.sleep(0.25)

    print("Daemon spawned (pid=%d), still initializing. Check %s" % (proc.pid, log_path))
    return 0


def cmd_stop(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    stopped = False
    if client.is_alive():
        try:
            client.post("/api/app/quit", {})
            for _ in range(30):
                if not client.is_alive():
                    stopped = True
                    break
                time.sleep(0.2)
        except Exception:
            pass

    info = read_daemon_info(dirs)
    if (not stopped) and info and info.get("pid"):
        pid = int(info["pid"])
        try:
            os.kill(pid, signal.SIGTERM)
            for _ in range(25):
                try:
                    os.kill(pid, 0)
                    time.sleep(0.2)
                except OSError:
                    stopped = True
                    break
        except OSError:
            stopped = True

    clear_daemon_info(dirs)
    print("Clash Tomcat stopped." if stopped else "Clash Tomcat was not running.")
    return 0


def cmd_restart(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    if client.is_alive():
        res = client.post("/api/core/restart", {})
        print("Core restart: %s (%s)" % ("OK" if res.get("ok") else "FAIL", res.get("message", "")))
        return 0 if res.get("ok") else 1
    return cmd_start(args, dirs)


def cmd_status(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    if client.is_alive():
        st = client.get("/api/state")
        s = st.get("settings", {})
        core = st.get("core", {})
        tr = st.get("traffic", {})
        ap = st.get("active_profile")
        print("=== %s v%s (%s) ===" % (__app_name__, __version__, core.get("arch", get_arch())))
        print("Daemon:       running (%s)" % client.base_url)
        print("Mihomo Core:  %s (%s)" % ("running" if core.get("running") else "stopped", core.get("version") or "--"))
        print("Active Sub:   %s" % (ap.get("name") + " [" + ap.get("id") + "]" if ap else "None"))
        print("Proxy Mode:   %s" % s.get("mode", "rule"))
        print("System Proxy: %s (127.0.0.1:%s)" % ("ON" if s.get("system_proxy") else "OFF", s.get("mixed_port", 7897)))
        print("TUN Mode:     %s%s" % ("ON" if s.get("tun_enable") else "OFF", (" (" + st["tun_interface"] + ")") if st.get("tun_interface") else ""))
        print("Traffic:      UP %s/s | DOWN %s/s | MEM %s" % (_format_bytes(tr.get("up", 0)), _format_bytes(tr.get("down", 0)), _format_bytes(tr.get("memory", 0))))
        return 0

    s = load_settings(dirs)
    pm = ProfileManager(dirs)
    cm = CoreManager(dirs)
    ap = pm.get_profile(s.get("active_profile_id", ""))
    sp = get_system_proxy_status()
    cap = cm.get_tun_capability_status()
    print("=== %s v%s (%s) ===" % (__app_name__, __version__, get_arch()))
    print("Daemon:       stopped (start with: clash-tomcat start)")
    print("Mihomo Core:  %s" % (cm.get_core_version() or "not installed"))
    print("Active Sub:   %s" % (ap.get("name") + " [" + ap.get("id") + "]" if ap else "None"))
    print("Proxy Mode:   %s" % s.get("mode", "rule"))
    print("System Proxy: %s (gsettings=%s)" % ("ON" if s.get("system_proxy") else "OFF", sp.get("mode", "unknown")))
    print("TUN Mode:     %s (cap_net_admin=%s)" % ("ON" if s.get("tun_enable") else "OFF", "ready" if cap.get("ready") else cap.get("reason")))
    return 0


def cmd_sub(args, dirs):
    action = args.sub_action
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    alive = client.is_alive()
    pm = ProfileManager(dirs)

    if action == "list":
        if alive:
            data = client.get("/api/profiles")
            items = data.get("profiles", [])
            active_id = data.get("active_profile_id", "")
        else:
            items = pm.list_profiles()
            active_id = load_settings(dirs).get("active_profile_id", "")
        if not items:
            print("No profiles found. Add one with: clash-tomcat sub add <URL>")
            return 0
        for p in items:
            mark = "*" if p.get("id") == active_id else " "
            ui = p.get("userinfo") or {}
            usage = ""
            if ui.get("total"):
                used = (ui.get("upload") or 0) + (ui.get("download") or 0)
                usage = " | %s / %s" % (_format_bytes(used), _format_bytes(ui["total"]))
            print("%s [%s] %s (%d nodes%s)" % (mark, p.get("id"), p.get("name"), p.get("node_count", 0), usage))
            if p.get("url"):
                print("    %s" % p.get("url"))
        return 0

    if action == "add":
        if alive:
            res = client.post("/api/profiles/import-url", {
                "url": args.url,
                "name": args.name or "",
                "use_proxy": bool(args.use_proxy),
            }, timeout=30.0)
            prof = res["profile"]
            if not args.no_activate:
                client.post("/api/profiles/activate", {"id": prof["id"]})
        else:
            settings = load_settings(dirs)
            prof = pm.import_from_url(
                url=args.url,
                name=args.name or "",
                use_proxy=bool(args.use_proxy),
                proxy_port=int(settings.get("mixed_port", 7897)),
            )
            if not args.no_activate or not settings.get("active_profile_id"):
                settings["active_profile_id"] = prof["id"]
                save_settings(settings, dirs)
        print("Imported profile: %s [%s] (%d nodes)" % (prof["name"], prof["id"], prof.get("node_count", 0)))
        return 0

    if action == "use":
        items = client.get("/api/profiles").get("profiles", []) if alive else pm.list_profiles()
        target = _resolve_profile(items, args.target)
        if not target:
            print("Profile not found: %s" % args.target, file=sys.stderr)
            return 1
        if alive:
            client.post("/api/profiles/activate", {"id": target["id"]})
        else:
            settings = load_settings(dirs)
            settings["active_profile_id"] = target["id"]
            save_settings(settings, dirs)
        print("Activated profile: %s [%s]" % (target["name"], target["id"]))
        return 0

    if action == "update":
        items = client.get("/api/profiles").get("profiles", []) if alive else pm.list_profiles()
        if args.target:
            target = _resolve_profile(items, args.target)
            if not target:
                print("Profile not found: %s" % args.target, file=sys.stderr)
                return 1
            if alive:
                res = client.post("/api/profiles/update", {"id": target["id"]}, timeout=30.0)
                u = res["profile"]
            else:
                u = pm.update_profile(target["id"], proxy_port=load_settings(dirs).get("mixed_port", 7897))
            print("Updated: %s (%d nodes)" % (u["name"], u.get("node_count", 0)))
        else:
            if alive:
                res = client.post("/api/profiles/update", {}, timeout=45.0)
                for r in res.get("results", []):
                    print("  [%s] %s" % ("OK" if r.get("ok") else "ERR", r.get("profile", {}).get("name") or r.get("error") or r.get("id")))
            else:
                port = load_settings(dirs).get("mixed_port", 7897)
                for p in items:
                    if p.get("type") == "remote":
                        u = pm.update_profile(p["id"], proxy_port=port)
                        print("Updated: %s (%d nodes)" % (u["name"], u.get("node_count", 0)))
        return 0

    if action == "del":
        items = client.get("/api/profiles").get("profiles", []) if alive else pm.list_profiles()
        target = _resolve_profile(items, args.target)
        if not target:
            print("Profile not found: %s" % args.target, file=sys.stderr)
            return 1
        if alive:
            client.post("/api/profiles/delete", {"id": target["id"]})
        else:
            pm.delete_profile(target["id"])
        print("Deleted profile: %s [%s]" % (target["name"], target["id"]))
        return 0

    return 1


def cmd_mode(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    alive = client.is_alive()
    if not args.value:
        if alive:
            st = client.get("/api/state")
            print("Current proxy mode: %s" % st["settings"].get("mode", "rule"))
        else:
            print("Current proxy mode: %s (daemon stopped)" % load_settings(dirs).get("mode", "rule"))
        return 0

    mode = args.value.lower()
    if mode not in ("rule", "global", "direct"):
        print("Invalid mode '%s'. Choose from: rule, global, direct" % mode, file=sys.stderr)
        return 1
    if alive:
        client.post("/api/mode", {"mode": mode})
    else:
        settings = load_settings(dirs)
        settings["mode"] = mode
        save_settings(settings, dirs)
    print("Proxy mode set to: %s" % mode)
    return 0


def cmd_proxy(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    alive = client.is_alive()
    val = (args.value or "status").lower()

    if val == "status":
        if alive:
            st = client.get("/api/state")
            s = st["settings"]
            print("System proxy: %s (127.0.0.1:%s)" % ("ON" if s.get("system_proxy") else "OFF", s.get("mixed_port", 7897)))
        else:
            s = load_settings(dirs)
            sp = get_system_proxy_status()
            print("System proxy: %s (gsettings=%s)" % ("ON" if s.get("system_proxy") else "OFF", sp.get("mode", "unknown")))
        return 0

    enabled = val in ("on", "enable", "true", "1")
    if val not in ("on", "enable", "true", "1", "off", "disable", "false", "0"):
        print("Usage: clash-tomcat proxy [on|off|status]", file=sys.stderr)
        return 1

    if alive:
        res = client.post("/api/system-proxy", {"enabled": enabled})
        if res.get("error"):
            print("Warning: %s" % res["error"])
    else:
        settings = load_settings(dirs)
        settings["system_proxy"] = enabled
        save_settings(settings, dirs)
        apply_system_proxy(enabled, port=settings.get("mixed_port", 7897), bypass_list=settings.get("bypass_list"), dirs=dirs)
        if (not enabled) and settings.get("terminal_proxy"):
            write_proxy_env_file(True, port=settings.get("mixed_port", 7897), bypass_list=settings.get("bypass_list"), dirs=dirs)
    print("System proxy: %s" % ("ON" if enabled else "OFF"))
    return 0


def cmd_tun(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    alive = client.is_alive()
    val = (args.value or "status").lower()

    if val == "status":
        if alive:
            st = client.get("/api/state")
            print("TUN mode: %s (interface=%s)" % ("ON" if st["settings"].get("tun_enable") else "OFF", st.get("tun_interface") or "--"))
        else:
            s = load_settings(dirs)
            cap = CoreManager(dirs).get_tun_capability_status()
            print("TUN mode: %s (cap_net_admin=%s)" % ("ON" if s.get("tun_enable") else "OFF", "ready" if cap.get("ready") else cap.get("reason")))
        return 0

    enabled = val in ("on", "enable", "true", "1")
    if val not in ("on", "enable", "true", "1", "off", "disable", "false", "0"):
        print("Usage: clash-tomcat tun [on|off|status]", file=sys.stderr)
        return 1

    if alive:
        res = client.post("/api/tun", {"enabled": enabled, "authorize": False})
        if not res.get("ok"):
            print("TUN toggle failed: %s" % res.get("error", "unknown error"), file=sys.stderr)
            return 1
        print("TUN mode: %s (%s)" % ("ON" if enabled else "OFF", res.get("message", "")))
    else:
        if enabled:
            cap = CoreManager(dirs).get_tun_capability_status()
            if not cap.get("ready"):
                print("TUN requires CAP_NET_ADMIN. Run: sudo setcap cap_net_admin,cap_net_bind_service,cap_net_raw=+ep %s" % (cap.get("binary") or "/usr/local/bin/mihomo"), file=sys.stderr)
                return 1
        settings = load_settings(dirs)
        settings["tun_enable"] = enabled
        save_settings(settings, dirs)
        print("TUN mode saved: %s (start daemon to apply)" % ("ON" if enabled else "OFF"))
    return 0


def _require_alive(client):
    if not client.is_alive():
        raise RuntimeError("Clash Tomcat daemon is not running. Start it with: clash-tomcat start")


def cmd_node(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    _require_alive(client)
    action = args.node_action

    if action == "list":
        data = client.get("/api/proxies")
        all_p = data.get("proxies", {})
        group_types = ("Selector", "URLTest", "Fallback", "LoadBalance")
        target_group = args.group
        groups = [v for k, v in all_p.items() if v.get("type") in group_types and v.get("all")]
        if target_group:
            groups = [g for g in groups if g.get("name") == target_group]
            if not groups:
                print("Proxy group not found: %s" % target_group, file=sys.stderr)
                return 1
        for g in groups:
            print("[%s] (%s) -> current: %s" % (g.get("name"), g.get("type"), g.get("now") or "--"))
            for name in g.get("all", []):
                node = all_p.get(name, {})
                hist = node.get("history") or []
                delay_str = ("%dms" % hist[-1]["delay"]) if hist and hist[-1].get("delay") else "--"
                mark = "*" if name == g.get("now") else " "
                print("  %s %-36s (%s, %s)" % (mark, name, node.get("type", "Proxy"), delay_str))
        return 0

    if action == "select":
        group_name = args.group
        node_name = args.node
        all_p = client.get("/api/proxies").get("proxies", {})
        if not node_name:
            # Convenience: auto-detect primary Selector group if only 1 positional given
            q_low = group_name.strip().lower()
            selectors = []
            for k, v in all_p.items():
                if v.get("type") == "Selector" and k != "GLOBAL":
                    if any(q_low in n.lower() for n in (v.get("all") or [])):
                        selectors.append(v)
            if len(selectors) == 1:
                node_name = group_name
                group_name = selectors[0]["name"]
            else:
                print("Please specify both <group> and <node>: clash-tomcat node select <group> <node>", file=sys.stderr)
                return 1

        # Fuzzy/trimmed resolution for group and node (handles trailing spaces or emojis)
        if group_name not in all_p:
            g_low = group_name.strip().lower()
            g_matches = [k for k, v in all_p.items() if v.get("all") and g_low in k.lower()]
            if len(g_matches) == 1:
                group_name = g_matches[0]
        grp_obj = all_p.get(group_name, {})
        grp_nodes = grp_obj.get("all") or []
        if node_name not in grp_nodes:
            n_strip = node_name.strip()
            exact_strip = [n for n in grp_nodes if n.strip() == n_strip]
            if len(exact_strip) == 1:
                node_name = exact_strip[0]
            else:
                n_low = n_strip.lower()
                sub_matches = [n for n in grp_nodes if n_low in n.lower()]
                if len(sub_matches) == 1:
                    node_name = sub_matches[0]

        client.post("/api/proxies/select", {"group": group_name, "name": node_name})
        print("Selected [%s] -> %s" % (group_name, node_name))
        return 0

    if action == "test":
        group_name = args.group
        if group_name:
            res = client.post("/api/proxies/delay", {"group": group_name}, timeout=20.0)
            delays = res.get("delays") or {}
            print("Delay test for [%s]:" % group_name)
            for k, v in sorted(delays.items(), key=lambda kv: (kv[1] <= 0, kv[1])):
                print("  %-36s %s" % (k, ("%d ms" % v) if v > 0 else "timeout"))
        else:
            data = client.get("/api/proxies").get("proxies", {})
            selectors = [k for k, v in data.items() if v.get("type") == "Selector" and k != "GLOBAL"]
            for g in selectors:
                res = client.post("/api/proxies/delay", {"group": g}, timeout=20.0)
                delays = res.get("delays") or {}
                print("Delay test for [%s]:" % g)
                for k, v in sorted(delays.items(), key=lambda kv: (kv[1] <= 0, kv[1])):
                    print("  %-36s %s" % (k, ("%d ms" % v) if v > 0 else "timeout"))
        return 0

    return 1


def cmd_test(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    use_proxy = not getattr(args, "direct", False)
    target_url = getattr(args, "url", None)

    if client.is_alive():
        body = {"use_proxy": use_proxy, "timeout": 8.0}
        if target_url:
            body["url"] = target_url
        res = client.post("/api/site-test/run", body, timeout=45.0)
        via = res.get("via", "")
        results = res.get("results", [])
    else:
        s = load_settings(dirs)
        port = int(s.get("mixed_port", 7897)) if use_proxy else None
        sites = [{"id": target_url, "name": target_url, "url": target_url}] if target_url else PRESET_SITES
        via = ("proxy:%d" % port) if port else "direct"
        results = test_sites(sites=sites, proxy_port=port, timeout=8.0)

    print("Site Connectivity Test (via %s):" % via)
    for r in results:
        status_str = "OK (%d ms, HTTP %d)" % (r["latency_ms"], r["status_code"]) if r["ok"] else ("FAIL (%s)" % (r["error"] or "timeout"))
        print("  %-14s %-38s %s" % (r["name"], r["url"], status_str))
    return 0


def cmd_logs(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    _require_alive(client)
    data = client.get("/api/logs?limit=%d" % int(args.lines))
    for item in data.get("logs", []):
        print("[%s] [%s/%s] %s" % (item.get("time"), item.get("source"), item.get("level"), item.get("message")))
    return 0


def _ensure_daemon_running(args, dirs):
    """Ensure headless daemon and Mihomo core are running and return a connected DaemonClient."""
    port = getattr(args, "port", 0)
    client = DaemonClient(_api_base(dirs, port))
    if not client.is_alive():
        rc = cmd_start(argparse.Namespace(port=port, foreground=False), dirs)
        if rc != 0:
            raise RuntimeError("后台服务启动失败，请检查日志。")
        client = DaemonClient(_api_base(dirs, port))
    else:
        try:
            st = client.get("/api/state")
            if not st.get("core", {}).get("running"):
                client.post("/api/core/restart", {}, timeout=15.0)
        except Exception:
            pass
    return client


def _get_live_or_saved_summary(args, dirs):
    """Collect a compact status snapshot dict for CLI display."""
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    alive = client.is_alive()
    if alive:
        st = client.get("/api/state")
        s = st.get("settings", {})
        core = st.get("core", {})
        ap = st.get("active_profile")
        node_label = "--"
        try:
            all_p = client.get("/api/proxies").get("proxies", {})
            mode = s.get("mode", "rule")
            if mode == "global" and "GLOBAL" in all_p:
                node_label = all_p["GLOBAL"].get("now") or "--"
            else:
                for k, v in all_p.items():
                    if v.get("type") == "Selector" and k != "GLOBAL" and v.get("all"):
                        node_label = "%s: %s" % (k, v.get("now") or "--")
                        break
        except Exception:
            pass
        return {
            "alive": True,
            "core_running": bool(core.get("running")),
            "profile_id": ap.get("id") if ap else "",
            "profile_name": ap.get("name") if ap else "未配置",
            "mode": s.get("mode", "rule"),
            "node": node_label,
            "system_proxy": bool(s.get("system_proxy")),
            "terminal_proxy": bool(s.get("terminal_proxy") or s.get("system_proxy")),
            "tun_enable": bool(s.get("tun_enable")),
            "bashrc_proxy": get_bashrc_proxy_status(dirs),
            "mixed_port": s.get("mixed_port", 7897),
            "url": client.base_url,
        }

    s = load_settings(dirs)
    pm = ProfileManager(dirs)
    ap = pm.get_profile(s.get("active_profile_id", ""))
    return {
        "alive": False,
        "core_running": False,
        "profile_id": ap.get("id") if ap else "",
        "profile_name": ap.get("name") if ap else "未配置",
        "mode": s.get("mode", "rule"),
        "node": "--",
        "system_proxy": bool(s.get("system_proxy")),
        "terminal_proxy": bool(s.get("terminal_proxy") or s.get("system_proxy")),
        "tun_enable": bool(s.get("tun_enable")),
        "bashrc_proxy": get_bashrc_proxy_status(dirs),
        "mixed_port": s.get("mixed_port", 7897),
        "url": "",
    }


def _print_cli_banner_status(args, dirs):
    st = _get_live_or_saved_summary(args, dirs)
    if st["alive"] and st["core_running"]:
        svc = _c_ok("运行中")
    elif st["alive"]:
        svc = _c_warn("已启未连")
    else:
        svc = _c_err("未启动")
    sys_s = _c_ok("ON") if st["system_proxy"] else _c_warn("OFF")
    term_s = _c_ok("ON") if st["terminal_proxy"] else _c_warn("OFF")
    tun_s = _c_ok("ON") if st["tun_enable"] else _c_warn("OFF")
    print(
        "%s | 服务: %s | 订阅: %s | 模式: %s | 节点: %s | 系统代理: %s | %s: %s | TUN: %s"
        % (
            _c_title("当前状态"),
            svc,
            _c_cyan(st["profile_name"]),
            _c_cyan(st["mode"]),
            st["node"],
            sys_s,
            _c_term("终端代理"),
            term_s,
            tun_s,
        )
    )
    return st


def _load_profiles_and_active(args, dirs):
    client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
    if client.is_alive():
        data = client.get("/api/profiles")
        return data.get("profiles", []), data.get("active_profile_id", "")
    pm = ProfileManager(dirs)
    return pm.list_profiles(), load_settings(dirs).get("active_profile_id", "")


def _print_step_header(step_num, title, status_text="", wizard_mode=False):
    """Render a distinct bordered banner and progress bar between CLI steps."""
    print("")
    if wizard_mode:
        bar_parts = []
        for i in range(1, 8):
            if i < step_num:
                bar_parts.append(_c_ok("●"))
            elif i == step_num:
                bar_parts.append(_c_warn("▶"))
            else:
                bar_parts.append(_c_cyan("○"))
        divider = _c_cyan("━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━")
        badge_raw = " [步骤 %d/7] " % step_num
        badge = _c(badge_raw, "1;30;46") if _use_color() else badge_raw.strip()
        print(divider)
        suffix = ("  %s" % status_text) if status_text else ""
        print("%s %s%s" % (badge, _c_title(title), suffix))
        print("  进度: [%s]" % " ".join(bar_parts))
        print(divider)
    else:
        divider = _c_cyan("────────────────────────────────────────────────────────────")
        badge_raw = " [单独设置] "
        badge = _c(badge_raw, "1;30;43") if _use_color() else badge_raw.strip()
        print(divider)
        suffix = ("  %s" % status_text) if status_text else ""
        print("%s %s%s" % (badge, _c_title(title), suffix))
        print(divider)


def _step_subscription(args, dirs, wizard_mode=False):
    port = getattr(args, "port", 0)
    while True:
        items, active_id = _load_profiles_and_active(args, dirs)
        active_item = next((p for p in items if p.get("id") == active_id), None)
        title_suffix = (_c_ok("当前启用: %s" % active_item.get("name")) if active_item else _c_warn("当前暂无订阅"))
        _print_step_header(1, "配置订阅", title_suffix, wizard_mode=wizard_mode)

        if items:
            print("  已有订阅:")
            for idx, p in enumerate(items, 1):
                mark = _c_ok("*") if p.get("id") == active_id else " "
                print("    %s %s %s (%d 节点)" % (_c_key("%d)" % idx), mark, p.get("name"), p.get("node_count", 0)))
        else:
            print("  %s" % _c_warn("当前暂无已保存的订阅。"))

        idx_hint = "1" if len(items) == 1 else ("1-%d" % len(items))
        print("")
        print("  可选操作:")
        if wizard_mode:
            if active_id:
                print("    %s  保持使用「%s」并进入下一步 %s" % (_c_key("[直接回车]"), active_item.get("name") if active_item else active_id, _c_ok("(推荐)")))
                print("    %s  直接粘贴新订阅链接 (http://... / https://...) 导入" % _c_key("[粘贴 URL]"))
                print("    %-10s  输入数字切换已有订阅" % _c_key("[%s]" % idx_hint))
                print("    %s         更新订阅内容" % _c_key("[u]"))
                print("    %s         返回主菜单" % _c_key("[b]"))
                prompt = "请选择操作 (直接回车继续下一步): "
            else:
                print("    %s  直接粘贴订阅链接 (http://... / https://...) 导入" % _c_key("[粘贴 URL]"))
                print("    %s         暂不配置订阅，跳过进入下一步" % _c_key("[s]"))
                print("    %s         返回主菜单" % _c_key("[b]"))
                prompt = "请粘贴订阅 URL (或输入 s/b): "
        else:
            print("    %s  直接粘贴新订阅链接 (http://... / https://...) 导入" % _c_key("[粘贴 URL]"))
            if items:
                print("    %-10s  输入数字切换已有订阅" % _c_key("[%s]" % idx_hint))
                print("    %s         更新全部订阅" % _c_key("[u]"))
                print("    %s    删除订阅 (例如: d 1)" % _c_key("[d 编号]"))
            print("    %s  返回主菜单" % _c_key("[回车 / b]"))
            prompt = "请选择操作: "

        raw = input(prompt).strip()
        if _is_quit(raw):
            return "quit"
        if _is_back(raw):
            return "back"
        if not raw:
            if wizard_mode:
                if active_id:
                    return "next"
                print("当前尚无启用订阅，请粘贴订阅 URL，或输入 s 跳过此步。")
                continue
            return "back"

        low = raw.lower()
        if wizard_mode and low in ("s", "skip"):
            return "next"

        if low in ("u", "update"):
            cmd_sub(argparse.Namespace(sub_action="update", target="", port=port), dirs)
            continue

        if (not wizard_mode) and (low.startswith("d ") or low.startswith("del ")):
            target_tok = raw.split(None, 1)[1].strip()
            if target_tok.isdigit() and 1 <= int(target_tok) <= len(items):
                target_tok = items[int(target_tok) - 1]["id"]
            cmd_sub(argparse.Namespace(sub_action="del", target=target_tok, port=port), dirs)
            continue

        if raw.isdigit() and 1 <= int(raw) <= len(items):
            chosen = items[int(raw) - 1]
            cmd_sub(argparse.Namespace(sub_action="use", target=chosen["id"], port=port), dirs)
            if wizard_mode:
                return "next"
            continue

        url = raw
        if low in ("a", "add"):
            url = input("请输入订阅 URL (回车取消): ").strip()
            if not url or _is_back(url):
                continue
        if url.startswith("http://") or url.startswith("https://"):
            name = input("订阅名称 (直接回车自动识别): ").strip()
            cmd_sub(
                argparse.Namespace(
                    sub_action="add",
                    url=url,
                    name=name,
                    use_proxy=False,
                    no_activate=False,
                    port=port,
                ),
                dirs,
            )
            if wizard_mode:
                return "next"
            continue

        # Fallback: match existing profile by name/id
        target = _resolve_profile(items, raw)
        if target:
            cmd_sub(argparse.Namespace(sub_action="use", target=target["id"], port=port), dirs)
            if wizard_mode:
                return "next"
        else:
            print("未识别的输入；请粘贴完整 http(s):// 订阅链接或输入已有序号。")


def _step_mode(args, dirs, wizard_mode=False):
    port = getattr(args, "port", 0)
    mode_map = {"1": "rule", "rule": "rule", "2": "global", "global": "global", "3": "direct", "direct": "direct"}
    while True:
        st = _get_live_or_saved_summary(args, dirs)
        _print_step_header(2, "选择代理模式", "当前: %s" % _c_cyan(st["mode"]), wizard_mode=wizard_mode)
        print("  %s %s - 规则分流 %s" % (_c_key("1)"), _c_cyan("rule  "), _c_ok("（推荐，国内直连/国外代理）")))
        print("  %s %s - 全局代理（全部流量走代理）" % (_c_key("2)"), _c_cyan("global")))
        print("  %s %s - 全局直连（不走代理）" % (_c_key("3)"), _c_cyan("direct")))
        print("")

        prompt = "请选择 [1-3] (%s 保持并下一步, %s 上一项, %s 主菜单): " % (_c_key("回车"), _c_key("b"), _c_key("q")) if wizard_mode else "请选择 [1-3] (%s 返回主菜单): " % _c_key("回车/b")
        raw = input(prompt).strip()
        if _is_quit(raw):
            return "quit"
        if _is_back(raw):
            return "back"
        if not raw:
            return "next" if wizard_mode else "back"
        chosen = mode_map.get(raw.lower())
        if chosen:
            cmd_mode(argparse.Namespace(value=chosen, port=port), dirs)
            return "next" if wizard_mode else "back"
        print("无效选择，请输入 1 / 2 / 3 或 rule / global / direct。")


def _fetch_selectable_groups(client, mode):
    all_p = {}
    core_running = False
    try:
        core_running = bool(client.get("/api/state").get("core", {}).get("running"))
    except Exception:
        pass

    attempts = 12 if core_running else 1
    for _ in range(attempts):
        try:
            all_p = client.get("/api/proxies").get("proxies", {})
            if any(v.get("all") for v in all_p.values()):
                break
        except Exception:
            pass
        if attempts > 1:
            time.sleep(0.25)

    selectors = [
        v for k, v in all_p.items()
        if v.get("type") == "Selector" and v.get("all") and (mode == "global" or k != "GLOBAL")
    ]
    if mode == "global":
        selectors.sort(key=lambda g: (0 if g.get("name") == "GLOBAL" else 1, g.get("name", "")))
    if not selectors:
        selectors = [
            v for k, v in all_p.items()
            if v.get("type") in ("URLTest", "Fallback", "LoadBalance") and v.get("all")
        ]
    return all_p, selectors


def _step_node(args, dirs, wizard_mode=False):
    port = getattr(args, "port", 0)
    st = _get_live_or_saved_summary(args, dirs)
    _print_step_header(3, "选择代理节点", "当前: %s" % st["node"], wizard_mode=wizard_mode)

    if not st["profile_id"]:
        print("当前未启用任何订阅，暂无节点可选。")
        if wizard_mode:
            raw = input("按回车跳过此步，或输入 b 返回第 1 步导入订阅: ").strip()
            if _is_quit(raw):
                return "quit"
            if _is_back(raw):
                return "back"
            return "next"
        return "back"

    client = DaemonClient(_api_base(dirs, port))
    if (not client.is_alive()) or (not st["core_running"]):
        if wizard_mode:
            print("正在启动 Mihomo 核心以加载节点列表...")
            client = _ensure_daemon_running(args, dirs)
        else:
            ans = input("Mihomo 核心未运行，是否立即启动以读取节点? [Y/n/b]: ").strip()
            if _is_back(ans) or ans.lower() in ("n", "no"):
                return "back"
            if _is_quit(ans):
                return "quit"
            client = _ensure_daemon_running(args, dirs)

    all_p, groups = _fetch_selectable_groups(client, st["mode"])
    if not groups:
        print("当前订阅未返回可选策略组（可在核心启动后重试）。")
        if wizard_mode:
            raw = input("按回车继续，或 b 返回上一项: ").strip()
            return "back" if _is_back(raw) else ("quit" if _is_quit(raw) else "next")
        return "back"

    while True:
        from_group_menu = len(groups) > 1
        if from_group_menu:
            print(_c_cyan("可用策略组:"))
            for idx, g in enumerate(groups, 1):
                print("  %s %s (当前: %s)" % (_c_key("%d)" % idx), g["name"], _c_ok(g.get("now") or "--")))
            print("  可选操作:")
            if wizard_mode:
                print("    %s  保持当前节点并进入下一步 %s" % (_c_key("[直接回车]"), _c_ok("(推荐)")))
                print("    %s      输入策略组编号，查看并选择具体节点" % _c_key("[1-%d]" % len(groups)))
                print("    %s         返回上一项 (代理模式)" % _c_key("[b]"))
                print("    %s         返回主菜单" % _c_key("[q]"))
                prompt = "请选择操作 (直接回车继续下一步): "
            else:
                print("    %s      输入策略组编号，查看并选择节点" % _c_key("[1-%d]" % len(groups)))
                print("    %s  返回主菜单" % _c_key("[回车 / b]"))
                prompt = "请选择操作: "
            gsel = input(prompt).strip()
            if _is_quit(gsel):
                return "quit"
            if _is_back(gsel):
                return "back"
            if not gsel:
                return "next" if wizard_mode else "back"
            if not (gsel.isdigit() and 1 <= int(gsel) <= len(groups)):
                print(_c_warn("无效策略组编号。"))
                continue
            grp = groups[int(gsel) - 1]
        else:
            grp = groups[0]

        while True:
            all_p, fresh_groups = _fetch_selectable_groups(client, st["mode"])
            for fg in fresh_groups:
                if fg.get("name") == grp.get("name"):
                    grp = fg
                    break
            nodes = grp.get("all", [])
            print("\n%s [%s] (当前: %s):" % (_c_cyan("策略组"), grp["name"], _c_ok(grp.get("now") or "--")))
            for idx, name in enumerate(nodes, 1):
                node_obj = all_p.get(name, {})
                hist = node_obj.get("history") or []
                delay_str = ("%dms" % hist[-1]["delay"]) if hist and hist[-1].get("delay") else "--"
                mark = _c_ok("*") if name == grp.get("now") else " "
                print("  %s %s %-30s (%s)" % (mark, _c_key("%2d)" % idx), name, _c_ok(delay_str) if delay_str != "--" else delay_str))

            node_range = "1" if len(nodes) == 1 else ("1-%d" % len(nodes))
            print("  可选操作:")
            print("    %-10s  输入节点编号切换节点" % _c_key("[%s]" % node_range))
            print("    %s         测试本组节点延迟" % _c_key("[t]"))
            if wizard_mode:
                print("    %s  保持当前节点并进入下一步" % _c_key("[直接回车]"))
                print("    %s         返回%s" % (_c_key("[b]"), "策略组列表" if from_group_menu else "上一项"))
                nprompt = "请选择操作 (直接回车继续下一步): "
            else:
                print("    %s  返回%s" % (_c_key("[回车 / b]"), "策略组列表" if from_group_menu else "主菜单"))
                nprompt = "请选择操作: "

            nsel = input(nprompt).strip()
            if _is_quit(nsel):
                return "quit"
            if _is_back(nsel):
                if from_group_menu:
                    break
                return "back"
            if not nsel:
                if wizard_mode:
                    return "next"
                if from_group_menu:
                    break
                return "back"
            if nsel.lower() == "t":
                cmd_node(argparse.Namespace(node_action="test", group=grp["name"], port=port), dirs)
                continue
            if nsel.isdigit() and 1 <= int(nsel) <= len(nodes):
                chosen_node = nodes[int(nsel) - 1]
                cmd_node(argparse.Namespace(node_action="select", group=grp["name"], node=chosen_node, port=port), dirs)
                if wizard_mode:
                    return "next"
                if not from_group_menu:
                    return "back"
                break
            print(_c_warn("无效输入，请输入节点编号、t、回车或 b。"))


def _step_system_proxy(args, dirs, wizard_mode=False):
    port = getattr(args, "port", 0)
    toggle_map = {"1": "on", "on": "on", "y": "on", "yes": "on", "2": "off", "off": "off", "n": "off", "no": "off"}
    while True:
        st = _get_live_or_saved_summary(args, dirs)
        status_str = _c_ok("ON") if st["system_proxy"] else _c_warn("OFF")
        _print_step_header(4, "系统代理设置 (System Proxy)", "当前: %s | 端口: %s" % (status_str, st["mixed_port"]), wizard_mode=wizard_mode)
        print("  %s %s" % (_c_cyan("说明:"), "系统代理用于修改 Ubuntu 桌面环境 (GNOME/KDE) 的系统全局代理配置。"))
        print("        • %s: 浏览器 (Chrome/Firefox)、桌面客户端、Electron 应用等图形程序。" % _c_ok("适用"))
        print("        • %s: 终端里的 git clone / pip / curl / apt 等命令通常不读桌面设置，请在下一步开启「终端代理」或后续开启 TUN。" % _c_warn("注意"))
        print("")
        print("  可选操作:")
        print("    %s %s   - 自动设置桌面全局代理" % (_c_key("1)"), _c_ok("开启 (ON)")))
        print("    %s %s  - 仅保留本地代理端口，不修改桌面系统代理" % (_c_key("2)"), _c_warn("关闭 (OFF)")))
        prompt = "请选择 [1-2] (%s 保持并下一步, %s 上一项, %s 主菜单): " % (_c_key("回车"), _c_key("b"), _c_key("q")) if wizard_mode else "请选择 [1-2] (%s 返回主菜单): " % _c_key("回车/b")
        raw = input(prompt).strip()
        if _is_quit(raw):
            return "quit"
        if _is_back(raw):
            return "back"
        if not raw:
            return "next" if wizard_mode else "back"
        val = toggle_map.get(raw.lower())
        if val:
            cmd_proxy(argparse.Namespace(value=val, port=port), dirs)
            return "next" if wizard_mode else "back"
        print(_c_warn("无效选择，请输入 1 (开启) 或 2 (关闭)。"))


def _apply_terminal_proxy_choice(port_arg, dirs, enable_env, update_bashrc):
    client = DaemonClient(_api_base(dirs, port_arg))
    if client.is_alive():
        client.post("/api/settings", {"terminal_proxy": bool(enable_env)})
        st = client.get("/api/state")
        s = st.get("settings") or {}
        mixed_port = int(s.get("mixed_port", 7897))
        bypass = s.get("bypass_list")
    else:
        settings = load_settings(dirs)
        settings["terminal_proxy"] = bool(enable_env)
        save_settings(settings, dirs)
        mixed_port = int(settings.get("mixed_port", 7897))
        bypass = settings.get("bypass_list")

    env_file = write_proxy_env_file(bool(enable_env), port=mixed_port, bypass_list=bypass, dirs=dirs)
    if update_bashrc is not None:
        set_bashrc_proxy_autostart(bool(update_bashrc), dirs=dirs)
    return env_file


def _step_terminal_proxy(args, dirs, wizard_mode=False):
    port = getattr(args, "port", 0)
    while True:
        st = _get_live_or_saved_summary(args, dirs)
        bashrc_path = get_bashrc_path()
        term_str = _c_ok("ON") if st["terminal_proxy"] else _c_warn("OFF")
        bashrc_str = _c_ok("已写入自动生效") if st["bashrc_proxy"] else _c_warn("未写入")
        _print_step_header(5, "终端代理设置 (Terminal Proxy)", "环境变量: %s | ~/.bashrc: %s" % (term_str, bashrc_str), wizard_mode=wizard_mode)
        print("  %s %s" % (_c_term("什么是终端代理:"), "在终端写入 http_proxy / https_proxy / all_proxy 环境变量，每次 source 时还会彩色提示当前 VPN 状态。"))
        print("        • %s: 专门让终端命令行工具 %s 走代理。" % (_c_ok("适用"), _c_cyan("git clone / pip / curl / wget / apt")))
        print("        • %s: 系统代理管浏览器与桌面软件，终端代理管命令行环境，两者互补不冲突。" % _c_cyan("与系统代理区别"))
        print("")
        print("  可选操作:")
        print("    %s %s - 写入 proxy.env 并添加到 %s（新开终端自动生效并提示 VPN 状态）" % (_c_key("1)"), _c_ok("开启终端代理 + 自动生效"), bashrc_path))
        print("    %s %s - 写入 proxy.env，需要时手动 source（不改动 ~/.bashrc）" % (_c_key("2)"), _c_cyan("仅生成终端代理脚本")))
        print("    %s %s - 清除代理环境变量脚本并从 %s 移除" % (_c_key("3)"), _c_warn("关闭终端代理"), bashrc_path))

        prompt = "请选择 [1-3] (%s 保持并下一步, %s 上一项, %s 主菜单): " % (_c_key("回车"), _c_key("b"), _c_key("q")) if wizard_mode else "请选择 [1-3] (%s 返回主菜单): " % _c_key("回车/b")
        raw = input(prompt).strip()
        if _is_quit(raw):
            return "quit"
        if _is_back(raw):
            return "back"
        if not raw:
            return "next" if wizard_mode else "back"

        if raw == "1":
            env_file = _apply_terminal_proxy_choice(port, dirs, enable_env=True, update_bashrc=True)
            print(_c_ok("已开启终端代理并写入自动加载: %s" % bashrc_path))
            print("  %s 新打开终端会自动生效；当前终端如需立即对 git / pip / curl 生效，请执行:" % _c_warn("提示:"))
            print("  %s" % _c_cyan("source %s" % env_file))
            return "next" if wizard_mode else "back"
        elif raw == "2":
            env_file = _apply_terminal_proxy_choice(port, dirs, enable_env=True, update_bashrc=False)
            print(_c_ok("已生成终端代理脚本: %s" % env_file))
            print("  %s 在终端执行以下命令即可对 git / pip / curl 生效并显示状态:" % _c_warn("提示:"))
            print("  %s" % _c_cyan("source %s" % env_file))
            return "next" if wizard_mode else "back"
        elif raw == "3":
            _apply_terminal_proxy_choice(port, dirs, enable_env=False, update_bashrc=False)
            print(_c_warn("已关闭终端代理并清理 ~/.bashrc 自动加载。"))
            return "next" if wizard_mode else "back"
        print(_c_warn("无效选择，请输入 1 / 2 / 3。"))


def _step_tun(args, dirs, wizard_mode=False):
    port = getattr(args, "port", 0)
    toggle_map = {"1": "on", "on": "on", "y": "on", "yes": "on", "2": "off", "off": "off", "n": "off", "no": "off"}
    while True:
        st = _get_live_or_saved_summary(args, dirs)
        cap = CoreManager(dirs).get_tun_capability_status()
        cap_str = _c_ok("已授权") if cap.get("ready") else _c_warn("未授权 (需 setcap)")
        tun_str = _c_ok("ON") if st["tun_enable"] else _c_warn("OFF")
        _print_step_header(6, "TUN 网卡模式 (Virtual NIC)", "当前: %s | 权限: %s" % (tun_str, cap_str), wizard_mode=wizard_mode)
        print("  %s %s" % (_c_cyan("说明:"), "在系统创建虚拟网卡直接接管全机所有 TCP/UDP 流量（即使未设终端代理也能覆盖绝大多数程序）。"))
        print("")
        print("  可选操作:")
        print("    %s %s  - 虚拟网卡接管全机流量" % (_c_key("1)"), _c_ok("开启 (ON)")))
        print("    %s %s - 关闭 TUN 虚拟网卡" % (_c_key("2)"), _c_warn("关闭 (OFF)")))
        if not cap.get("ready"):
            print("    %s 尝试 sudo setcap 授予 TUN 权限" % _c_key("s)"))
        prompt = "请选择 [1-2] (%s 保持并下一步, %s 上一项, %s 主菜单): " % (_c_key("回车"), _c_key("b"), _c_key("q")) if wizard_mode else "请选择 [1-2] (%s 返回主菜单): " % _c_key("回车/b")
        raw = input(prompt).strip()
        if _is_quit(raw):
            return "quit"
        if _is_back(raw):
            return "back"
        if not raw:
            return "next" if wizard_mode else "back"
        if raw.lower() == "s":
            binary = cap.get("binary") or "/usr/local/bin/mihomo"
            print("执行: sudo setcap cap_net_admin,cap_net_bind_service,cap_net_raw=+ep %s" % binary)
            rc = subprocess.call(["sudo", "setcap", "cap_net_admin,cap_net_bind_service,cap_net_raw=+ep", binary])
            if rc == 0:
                print(_c_ok("TUN 权限已授予。"))
            else:
                print(_c_err("sudo setcap 失败，请确认当前用户具备 sudo 权限。"))
            continue
        val = toggle_map.get(raw.lower())
        if val:
            rc = cmd_tun(argparse.Namespace(value=val, port=port), dirs)
            if rc != 0:
                print(_c_warn("提示: 可输入 s 授权后再试，或选择 2 暂不开启 TUN，或输入 b 返回上一项。"))
                continue
            return "next" if wizard_mode else "back"
        print(_c_warn("无效选择，请输入 1 (开启) 或 2 (关闭)。"))


def _step_launch_and_verify(args, dirs):
    port = getattr(args, "port", 0)
    _print_step_header(7, "启动 VPN 并确认状态", "", wizard_mode=True)
    _ensure_daemon_running(args, dirs)
    st = _get_live_or_saved_summary(args, dirs)
    print(_c_cyan("--------------------------------------------------"))
    print("  VPN 状态:  %s (%s)" % (_c_ok("已启动"), st["url"] or "active"))
    print("  当前订阅:  %s" % _c_cyan(st["profile_name"]))
    print("  代理模式:  %s" % _c_cyan(st["mode"]))
    print("  当前节点:  %s" % st["node"])
    print("  系统代理:  %s" % (_c_ok("ON") if st["system_proxy"] else _c_warn("OFF")))
    term_state = _c_ok("ON") if st["terminal_proxy"] else _c_warn("OFF")
    bashrc_state = _c_ok("~/.bashrc 已配置") if st["bashrc_proxy"] else "仅手动 source"
    print("  %s  %s (%s)" % (_c_term("终端代理:"), term_state, bashrc_state))
    print("  TUN 网卡:  %s" % (_c_ok("ON") if st["tun_enable"] else _c_warn("OFF")))
    print(_c_cyan("--------------------------------------------------"))
    if st["terminal_proxy"]:
        print("  %s 如当前窗口需立即对 git / pip / curl 生效，可执行: %s" % (_c_term("[终端代理]"), _c_cyan("source %s" % dirs["proxy_env_file"])))

    while True:
        print("  %s 测试网站连通性 (Google / YouTube / GitHub 等)" % _c_key("1)"))
        print("  %s 完成并退出 (VPN 保持在后台运行) %s" % (_c_key("2)"), _c_ok("[默认]")))
        print("  %s 返回 CLI 主菜单" % _c_key("3)"))
        print("  %s 返回上一项修改配置" % _c_key("b)"))
        raw = input("请选择 [1-3/b, 回车完成]: ").strip().lower()
        if raw == "1":
            cmd_test(argparse.Namespace(url=None, direct=False, port=port), dirs)
            continue
        if _is_back(raw):
            return "back"
        if raw in ("3", "menu", "m"):
            return "quit"
        if raw in ("", "2", "ok", "done", "q", "quit", "exit"):
            print(_c_ok("VPN 已在后台运行，可随时运行 `clash-tomcat cli` 重新调整。"))
            return "done"
        print(_c_warn("无效选项，请输入 1 / 2 / 3 或 b。"))


def _run_vpn_wizard(args, dirs):
    """Step-by-step guided VPN launcher supporting go-back and per-step adjustment."""
    steps = [
        _step_subscription,
        _step_mode,
        _step_node,
        _step_system_proxy,
        _step_terminal_proxy,
        _step_tun,
    ]
    idx = 0
    while True:
        try:
            if idx < len(steps):
                res = steps[idx](args, dirs, wizard_mode=True)
            else:
                res = _step_launch_and_verify(args, dirs)
        except Exception as e:
            print(_c_err("操作失败: %s" % e), file=sys.stderr)
            ans = input("输入 b 返回上一步，r 重试当前步，或 q 返回主菜单: ").strip().lower()
            if _is_quit(ans):
                return "menu"
            if _is_back(ans) and idx > 0:
                idx -= 1
            continue

        if res == "next":
            idx += 1
        elif res == "back":
            if idx == 0:
                return "menu"
            idx -= 1
        elif res == "done":
            return "exit"
        elif res == "quit":
            return "menu"


def cmd_interactive_cli(args, dirs):
    """Primary interactive terminal CLI: guided VPN wizard + single-item configuration."""
    port = getattr(args, "port", 0)
    print(_c_title("=== %s v%s CLI ===" % (__app_name__, __version__)))
    while True:
        print("")
        st = _print_cli_banner_status(args, dirs)
        if not st["profile_id"] and not st["alive"]:
            print(_c_warn("提示: 首次使用可直接输入 1 进入一步步指引启动 VPN。"))
        print("")
        print("  %s %s" % (_c_key("1)"), _c_ok("向导启动 VPN（7步指引配置，支持颜色区分与 b 回退上一项）")))
        print("")
        print("  %s" % _c_cyan("单独设置某一项 / 快捷操作:"))
        print("  %s 订阅链接 (导入 / 切换 / 更新)" % _c_key("2)"))
        print("  %s 代理模式 (rule / global / direct)" % _c_key("3)"))
        print("  %s 代理节点 (选择 / 测速)" % _c_key("4)"))
        print("  %s 系统代理 (桌面与浏览器代理)" % _c_key("5)"))
        print("  %s %s (git / pip / curl 等环境变量与 ~/.bashrc)" % (_c_key("6)"), _c_term("终端代理")))
        print("  %s TUN 网卡 (虚拟网卡接管全机流量)" % _c_key("7)"))
        print("  %s 启动 / 重启服务" % _c_key("8)"))
        print("  %s 停止服务" % _c_key("9)"))
        print(" %s 网站连通测试" % _c_key("10)"))
        print("  %s 退出" % _c_key("0)"))
        try:
            choice = input("\n请选择 [0-10, 输入 help 查看命令行参考]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("")
            return 0

        if _is_help(choice):
            print_detailed_help()
            continue

        try:
            if choice in ("0", "q", "quit", "exit"):
                return 0
            elif choice == "1":
                outcome = _run_vpn_wizard(args, dirs)
                if outcome == "exit":
                    return 0
            elif choice == "2":
                _step_subscription(args, dirs, wizard_mode=False)
            elif choice == "3":
                _step_mode(args, dirs, wizard_mode=False)
            elif choice == "4":
                _step_node(args, dirs, wizard_mode=False)
            elif choice == "5":
                _step_system_proxy(args, dirs, wizard_mode=False)
            elif choice == "6":
                _step_terminal_proxy(args, dirs, wizard_mode=False)
            elif choice == "7":
                _step_tun(args, dirs, wizard_mode=False)
            elif choice == "8":
                client = DaemonClient(_api_base(dirs, port))
                if client.is_alive():
                    cmd_restart(argparse.Namespace(port=port), dirs)
                else:
                    cmd_start(argparse.Namespace(port=port, foreground=False), dirs)
            elif choice == "9":
                cmd_stop(argparse.Namespace(port=port), dirs)
            elif choice == "10":
                custom = input("输入测试 URL (直接回车测全部常用网站, b 返回): ").strip()
                if not _is_back(custom):
                    cmd_test(argparse.Namespace(url=custom or None, direct=False, port=port), dirs)
            elif choice == "":
                continue
            else:
                print(_c_warn("无效选项，请输入 0-10 或 help。"))
        except (EOFError, KeyboardInterrupt):
            print("")
            return 0
        except Exception as e:
            print(_c_err("Error: %s" % e), file=sys.stderr)


def build_subcommand_parser():
    parser = argparse.ArgumentParser(
        prog="clash-tomcat",
        description="%s v%s - Use `clash-tomcat cli` for interactive setup, or `clash-tomcat help` for all commands."
        % (__app_name__, __version__),
    )
    parser.add_argument("--port", type=int, default=0, help="Target Web UI / daemon port")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("cli", help="Interactive VPN setup wizard & single-item settings (recommended)")
    sub.add_parser("help", help="Show detailed CLI command reference")

    p_start = sub.add_parser("start", help="Start background daemon")
    p_start.add_argument("--foreground", "-f", action="store_true", help="Run in foreground")
    p_start.add_argument("--port", type=int, default=argparse.SUPPRESS, help="Web UI port")

    sub.add_parser("stop", help="Stop daemon")
    sub.add_parser("restart", help="Restart core")
    sub.add_parser("status", help="Show status")

    p_sub = sub.add_parser("sub", help="Manage subscriptions")
    sub_sp = p_sub.add_subparsers(dest="sub_action")
    sub_sp.add_parser("list", help="List saved profiles")
    p_sub_add = sub_sp.add_parser("add", help="Import subscription URL")
    p_sub_add.add_argument("url", help="Clash/Mihomo subscription URL")
    p_sub_add.add_argument("--name", default="", help="Optional profile name")
    p_sub_add.add_argument("--use-proxy", action="store_true", help="Fetch via local proxy")
    p_sub_add.add_argument("--no-activate", action="store_true", help="Do not switch to new profile")
    p_sub_use = sub_sp.add_parser("use", help="Activate profile by ID or name")
    p_sub_use.add_argument("target", help="Profile ID or name")
    p_sub_upd = sub_sp.add_parser("update", help="Update one or all remote profiles")
    p_sub_upd.add_argument("target", nargs="?", default="", help="Optional profile ID or name")
    p_sub_del = sub_sp.add_parser("del", help="Delete profile by ID or name")
    p_sub_del.add_argument("target", help="Profile ID or name")

    p_mode = sub.add_parser("mode", help="Get/set proxy mode")
    p_mode.add_argument("value", nargs="?", default="", help="rule | global | direct")

    p_proxy = sub.add_parser("proxy", help="Toggle system proxy")
    p_proxy.add_argument("value", nargs="?", default="status", help="on | off | status")

    p_tun = sub.add_parser("tun", help="Toggle TUN mode")
    p_tun.add_argument("value", nargs="?", default="status", help="on | off | status")

    p_node = sub.add_parser("node", help="Manage proxy nodes")
    node_sp = p_node.add_subparsers(dest="node_action")
    p_nl = node_sp.add_parser("list", help="List proxy groups and nodes")
    p_nl.add_argument("group", nargs="?", default="", help="Optional group name")
    p_ns = node_sp.add_parser("select", help="Select a node in a proxy group")
    p_ns.add_argument("group", help="Proxy group name (or node if unique)")
    p_ns.add_argument("node", nargs="?", default="", help="Target proxy node name")
    p_nt = node_sp.add_parser("test", help="Measure latency for group(s)")
    p_nt.add_argument("group", nargs="?", default="", help="Optional group name")

    p_test = sub.add_parser("test", help="Test website connectivity")
    p_test.add_argument("url", nargs="?", default=None, help="Optional custom URL")
    p_test.add_argument("--direct", action="store_true", help="Test directly without proxy port")

    p_logs = sub.add_parser("logs", help="Show recent logs")
    p_logs.add_argument("-n", "--lines", type=int, default=50, help="Number of log lines")

    return parser


def run_cli_command(argv, dirs=None):
    """Dispatch a CLI subcommand. Returns exit code."""
    if dirs is None:
        dirs = get_app_dirs()
    parser = build_subcommand_parser()
    args = parser.parse_args(argv)
    cmd = args.command

    try:
        if cmd == "help":
            print_detailed_help()
            return 0
        if cmd == "cli":
            return cmd_interactive_cli(args, dirs)
        if cmd == "start":
            return cmd_start(args, dirs)
        if cmd == "stop":
            return cmd_stop(args, dirs)
        if cmd == "restart":
            return cmd_restart(args, dirs)
        if cmd == "status":
            return cmd_status(args, dirs)
        if cmd == "sub":
            if not getattr(args, "sub_action", None):
                parser.parse_args(["sub", "-h"])
                return 1
            return cmd_sub(args, dirs)
        if cmd == "mode":
            return cmd_mode(args, dirs)
        if cmd == "proxy":
            return cmd_proxy(args, dirs)
        if cmd == "tun":
            return cmd_tun(args, dirs)
        if cmd == "node":
            if not getattr(args, "node_action", None):
                parser.parse_args(["node", "-h"])
                return 1
            return cmd_node(args, dirs)
        if cmd == "test":
            return cmd_test(args, dirs)
        if cmd == "logs":
            return cmd_logs(args, dirs)
    except Exception as e:
        print("Error: %s" % e, file=sys.stderr)
        return 1
    return 1
