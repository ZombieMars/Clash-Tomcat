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
from .system_proxy import apply_system_proxy, get_system_proxy_status


SUBCOMMANDS = (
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
    "cli",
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


def cmd_interactive_cli(args, dirs):
    """Interactive terminal menu for full headless configuration and control."""
    print("=== %s v%s Interactive Headless CLI ===" % (__app_name__, __version__))
    while True:
        print("")
        cmd_status(args, dirs)
        print("")
        print("1. 启动后台服务 (Start Daemon)       2. 停止后台服务 (Stop Daemon)")
        print("3. 导入订阅链接 (Add Subscription URL) 4. 切换/更新订阅 (Switch/Update Sub)")
        print("5. 选择代理节点 (Select Proxy Node)    6. 切换代理模式 (Rule/Global/Direct)")
        print("7. 开关系统代理 (System Proxy On/Off)  8. 开关TUN网卡模式 (TUN On/Off)")
        print("9. 网站连通测速 (Test Google/YT/etc)   0. 退出终端菜单 (Exit)")
        try:
            choice = input("\n请选择操作 [0-9]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("")
            return 0

        try:
            if choice == "0":
                return 0
            elif choice == "1":
                cmd_start(argparse.Namespace(port=getattr(args, "port", 0), foreground=False), dirs)
            elif choice == "2":
                cmd_stop(argparse.Namespace(port=getattr(args, "port", 0)), dirs)
            elif choice == "3":
                url = input("请输入订阅 URL: ").strip()
                if url:
                    name = input("名称 (回车自动识别): ").strip()
                    cmd_sub(argparse.Namespace(sub_action="add", url=url, name=name, use_proxy=False, no_activate=False, port=getattr(args, "port", 0)), dirs)
            elif choice == "4":
                cmd_sub(argparse.Namespace(sub_action="list", port=getattr(args, "port", 0)), dirs)
                act = input("输入配置 ID/名称切换，或输入 update 全部更新 (回车跳过): ").strip()
                if act.lower() == "update":
                    cmd_sub(argparse.Namespace(sub_action="update", target="", port=getattr(args, "port", 0)), dirs)
                elif act:
                    cmd_sub(argparse.Namespace(sub_action="use", target=act, port=getattr(args, "port", 0)), dirs)
            elif choice == "5":
                client = DaemonClient(_api_base(dirs, getattr(args, "port", 0)))
                _require_alive(client)
                data = client.get("/api/proxies").get("proxies", {})
                groups = [v for _, v in data.items() if v.get("type") in ("Selector", "URLTest", "Fallback") and v.get("all")]
                for idx, g in enumerate(groups, 1):
                    print("  %d) %s (当前: %s)" % (idx, g["name"], g.get("now") or "--"))
                gsel = input("选择策略组编号: ").strip()
                if gsel.isdigit() and 1 <= int(gsel) <= len(groups):
                    grp = groups[int(gsel) - 1]
                    nodes = grp.get("all", [])
                    for idx, n in enumerate(nodes, 1):
                        mark = "*" if n == grp.get("now") else " "
                        print("  %s %d) %s" % (mark, idx, n))
                    nsel = input("选择节点编号 (或 t 测速): ").strip()
                    if nsel.lower() == "t":
                        cmd_node(argparse.Namespace(node_action="test", group=grp["name"], port=getattr(args, "port", 0)), dirs)
                    elif nsel.isdigit() and 1 <= int(nsel) <= len(nodes):
                        cmd_node(argparse.Namespace(node_action="select", group=grp["name"], node=nodes[int(nsel) - 1], port=getattr(args, "port", 0)), dirs)
            elif choice == "6":
                m = input("选择模式 (rule / global / direct): ").strip().lower()
                if m:
                    cmd_mode(argparse.Namespace(value=m, port=getattr(args, "port", 0)), dirs)
            elif choice == "7":
                v = input("系统代理 (on / off): ").strip().lower()
                if v:
                    cmd_proxy(argparse.Namespace(value=v, port=getattr(args, "port", 0)), dirs)
            elif choice == "8":
                v = input("TUN 网卡模式 (on / off): ").strip().lower()
                if v:
                    cmd_tun(argparse.Namespace(value=v, port=getattr(args, "port", 0)), dirs)
            elif choice == "9":
                custom = input("输入测试 URL (直接回车测试全部常用网站): ").strip()
                cmd_test(argparse.Namespace(url=custom or None, direct=False, port=getattr(args, "port", 0)), dirs)
            else:
                print("无效选项")
        except Exception as e:
            print("Error: %s" % e, file=sys.stderr)


def build_subcommand_parser():
    parser = argparse.ArgumentParser(prog="clash-tomcat", description="%s v%s CLI" % (__app_name__, __version__))
    parser.add_argument("--port", type=int, default=0, help="Target Web UI / daemon port")
    sub = parser.add_subparsers(dest="command")

    p_start = sub.add_parser("start", help="Start Clash Tomcat headless daemon")
    p_start.add_argument("--foreground", "-f", action="store_true", help="Run in foreground")
    p_start.add_argument("--port", type=int, default=argparse.SUPPRESS, help="Web UI port")

    sub.add_parser("stop", help="Stop running Clash Tomcat daemon")
    sub.add_parser("restart", help="Restart Mihomo core")
    sub.add_parser("status", help="Show daemon, core, mode, proxy, and TUN status")
    sub.add_parser("cli", help="Launch interactive terminal configuration menu")

    p_sub = sub.add_parser("sub", help="Manage subscription URLs and profiles")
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

    p_mode = sub.add_parser("mode", help="Get or set proxy mode (rule/global/direct)")
    p_mode.add_argument("value", nargs="?", default="", help="rule | global | direct")

    p_proxy = sub.add_parser("proxy", help="Toggle system proxy (on/off/status)")
    p_proxy.add_argument("value", nargs="?", default="status", help="on | off | status")

    p_tun = sub.add_parser("tun", help="Toggle TUN interface mode (on/off/status)")
    p_tun.add_argument("value", nargs="?", default="status", help="on | off | status")

    p_node = sub.add_parser("node", help="List, select, or test proxy nodes")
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

    p_logs = sub.add_parser("logs", help="Show recent core/app logs")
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
        if cmd == "start":
            return cmd_start(args, dirs)
        if cmd == "stop":
            return cmd_stop(args, dirs)
        if cmd == "restart":
            return cmd_restart(args, dirs)
        if cmd == "status":
            return cmd_status(args, dirs)
        if cmd == "cli":
            return cmd_interactive_cli(args, dirs)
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
