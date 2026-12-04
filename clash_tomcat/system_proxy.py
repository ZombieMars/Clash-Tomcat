"""Ubuntu desktop system proxy (GNOME / KDE / shell env) and autostart management."""

import os
import shutil
import subprocess

from .config import DEFAULT_BYPASS_LIST, get_app_dirs


def _run_cmd(cmd, timeout=5):
    try:
        env = dict(os.environ)
        if not env.get("DBUS_SESSION_BUS_ADDRESS"):
            bus = "/run/user/%d/bus" % os.getuid()
            if os.path.exists(bus):
                env["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + bus
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        out, err = proc.communicate(timeout=timeout)
        return (
            proc.returncode,
            out.decode("utf-8", errors="replace").strip(),
            err.decode("utf-8", errors="replace").strip(),
        )
    except Exception as e:
        return -1, "", str(e)


def _format_gsettings_list(items):
    escaped = ["'%s'" % str(x).replace("'", "\\'") for x in items]
    return "[%s]" % ", ".join(escaped)


_PROXY_ENV_STATUS_HOOK = """
_ct_cfg_dir="${CLASH_TOMCAT_HOME:-$HOME/.config/clash-tomcat}"
case "$-" in
  *i*) _ct_show=1 ;;
  *)
    if [ -t 1 ] || [ "${CLASH_TOMCAT_ENV_SHOW:-0}" = "1" ]; then
      _ct_show=1
    else
      _ct_show=0
    fi
    ;;
esac
if [ "${CLASH_TOMCAT_ENV_SILENT:-0}" = "1" ]; then
  _ct_show=0
fi

if [ "$_ct_show" = "1" ]; then
  if command -v python3 >/dev/null 2>&1; then
    python3 - "$_ct_cfg_dir" "$_ct_env_state" "$_ct_proxy_port" <<'__CLASH_TOMCAT_ENV_EOF__'
import json
import os
import sys
import urllib.request

cfg_dir = sys.argv[1]
env_state = sys.argv[2]
env_port = sys.argv[3]
use_color = (not os.environ.get("NO_COLOR")) and (os.environ.get("TERM", "") != "dumb")

def col(text, code):
    if not use_color:
        return text
    return "\\033[%sm%s\\033[0m" % (code, text)

settings = {}
settings_path = os.path.join(cfg_dir, "settings.json")
if os.path.isfile(settings_path):
    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            settings = json.load(f) or {}
    except Exception:
        settings = {}

base_url = "http://127.0.0.1:%d" % int(settings.get("ui_port", 19098) or 19098)
daemon_path = os.path.join(cfg_dir, "daemon.json")
if os.path.isfile(daemon_path):
    try:
        with open(daemon_path, "r", encoding="utf-8") as f:
            dinfo = json.load(f) or {}
            if dinfo.get("url"):
                base_url = str(dinfo["url"]).rstrip("/")
    except Exception:
        pass

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
state = None
try:
    resp = opener.open(base_url + "/api/state", timeout=0.35)
    state = json.loads(resp.read().decode("utf-8", errors="replace"))
except Exception:
    state = None

brand = col("[Clash Tomcat]", "1;36")
term_tag = col("[终端代理]", "1;35")

if state:
    s = state.get("settings") or {}
    core = state.get("core") or {}
    ap = state.get("active_profile") or {}
    mode = s.get("mode", "rule")
    sub_name = ap.get("name") or "未配置"
    sys_on = bool(s.get("system_proxy"))
    tun_on = bool(s.get("tun_enable"))
    port = s.get("mixed_port", env_port)
    sys_str = col("ON", "1;32") if sys_on else col("OFF", "33")
    tun_str = col("ON", "1;32") if tun_on else col("OFF", "33")

    if core.get("running"):
        node_name = "--"
        try:
            presp = opener.open(base_url + "/api/proxies", timeout=0.35)
            pdata = json.loads(presp.read().decode("utf-8", errors="replace")).get("proxies") or {}
            if mode == "global" and "GLOBAL" in pdata:
                node_name = pdata["GLOBAL"].get("now") or "--"
            else:
                for k, v in pdata.items():
                    if v.get("type") == "Selector" and k != "GLOBAL" and v.get("all"):
                        node_name = "%s: %s" % (k, v.get("now") or "--")
                        break
        except Exception:
            pass
        print(
            "%s VPN: %s | 订阅: %s | 模式: %s | 节点: %s | 系统代理: %s | TUN: %s"
            % (brand, col("运行中", "1;32"), col(sub_name, "36"), col(mode, "36"), node_name, sys_str, tun_str)
        )
        if env_state == "on":
            print(
                "  %s %s %s"
                % (
                    term_tag,
                    col("已启用", "1;32"),
                    col("-> 127.0.0.1:%s (已对当前终端的 git clone / pip / curl / wget / apt 等命令生效)" % port, "1;96" if use_color else ""),
                )
            )
        elif tun_on:
            print(
                "  %s %s %s"
                % (
                    term_tag,
                    col("环境变量未开启", "33"),
                    col("(TUN 网卡已开启，当前终端的 git clone / pip / curl 等会直接通过 TUN 走代理)", "36"),
                )
            )
        else:
            print(
                "  %s %s (当前终端的 git clone / pip / curl 等仍走直连；可在 clash-tomcat cli 中开启终端代理)"
                % (term_tag, col("未启用", "33"))
            )
    else:
        print(
            "%s VPN: %s (核心未运行，可运行 clash-tomcat cli 启动) | 订阅: %s | 模式: %s | 系统代理: %s | TUN: %s"
            % (brand, col("未连接", "1;33"), sub_name, mode, sys_str, tun_str)
        )
        if env_state == "on":
            print(
                "  %s %s (代理变量已指向 127.0.0.1:%s 但核心未运行，git clone / pip / curl 等可能无法联网)"
                % (term_tag, col("警告", "1;31"), port)
            )
        else:
            print(
                "  %s %s (环境变量已清除，git clone / pip / curl 等走直连)"
                % (term_tag, col("未启用", "33"))
            )
else:
    mode = settings.get("mode", "rule")
    tun_on = bool(settings.get("tun_enable"))
    sys_on = bool(settings.get("system_proxy"))
    sub_name = "未配置"
    pid = settings.get("active_profile_id", "")
    idx_path = os.path.join(cfg_dir, "profiles.json")
    if pid and os.path.isfile(idx_path):
        try:
            with open(idx_path, "r", encoding="utf-8") as f:
                plist = json.load(f) or []
            for p in plist:
                if p.get("id") == pid:
                    sub_name = p.get("name") or pid
                    break
        except Exception:
            pass
    sys_str = col("ON", "1;32") if sys_on else col("OFF", "33")
    tun_str = col("ON", "1;32") if tun_on else col("OFF", "33")
    print(
        "%s VPN: %s | 订阅: %s | 模式: %s | 系统代理: %s | TUN: %s"
        % (brand, col("未启动", "1;31"), sub_name, mode, sys_str, tun_str)
    )
    if env_state == "on":
        print(
            "  %s %s (代理变量已指向 127.0.0.1:%s 但 VPN 未启动，git clone / pip / curl 等可能连接失败；可运行 clash-tomcat cli 启动)"
            % (term_tag, col("警告！端口未监听", "1;31"), env_port)
        )
    else:
        print(
            "  %s %s (环境变量已清除，git clone / pip / curl 等走直连；运行 clash-tomcat cli 可启动 VPN)"
            % (term_tag, col("未启用", "33"))
        )
__CLASH_TOMCAT_ENV_EOF__
  else
    echo "[Clash Tomcat] VPN proxy.env loaded (proxy=${_ct_env_state})"
  fi
fi

unset _ct_cfg_dir _ct_show _ct_env_state _ct_proxy_port
"""


def get_bashrc_path():
    return os.environ.get("CLASH_TOMCAT_BASHRC") or os.path.join(os.path.expanduser("~"), ".bashrc")


_BASHRC_START = "# >>> clash-tomcat terminal proxy >>>"
_BASHRC_END = "# <<< clash-tomcat terminal proxy <<<"


def get_bashrc_proxy_status(dirs=None):
    """Return True if ~/.bashrc has an active source line for Clash Tomcat proxy.env."""
    path = get_bashrc_path()
    if not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                if "clash-tomcat/proxy.env" in s or (dirs and dirs.get("proxy_env_file") and dirs["proxy_env_file"] in s):
                    return True
    except Exception:
        pass
    return False


def set_bashrc_proxy_autostart(enabled, dirs=None):
    """Add or remove auto-sourcing of proxy.env in ~/.bashrc."""
    if dirs is None:
        dirs = get_app_dirs()
    path = get_bashrc_path()
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    existing = ""
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            existing = f.read()

    # Strip any previous managed block or direct proxy.env source lines
    cleaned_lines = []
    in_block = False
    for line in existing.splitlines():
        s = line.strip()
        if s == _BASHRC_START:
            in_block = True
            continue
        if in_block:
            if s == _BASHRC_END:
                in_block = False
            continue
        if (not s.startswith("#")) and ("clash-tomcat/proxy.env" in s or dirs["proxy_env_file"] in s):
            continue
        cleaned_lines.append(line)

    while cleaned_lines and cleaned_lines[-1] == "":
        cleaned_lines.pop()

    if enabled:
        env_ref = "$HOME/.config/clash-tomcat/proxy.env" if not os.environ.get("CLASH_TOMCAT_HOME") else dirs["proxy_env_file"]
        if cleaned_lines:
            cleaned_lines.append("")
        cleaned_lines.extend([
            _BASHRC_START,
            '[ -f "%s" ] && source "%s"' % (env_ref, env_ref),
            _BASHRC_END,
        ])

    new_content = ("\n".join(cleaned_lines) + "\n") if cleaned_lines else ""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_content)
    return path


def write_proxy_env_file(enabled, host="127.0.0.1", port=7897, bypass_list=None, dirs=None):
    """Write ~/.config/clash-tomcat/proxy.env for shell / CLI usage with live VPN status notice."""
    if dirs is None:
        dirs = get_app_dirs()
    path = dirs["proxy_env_file"]
    bypass = bypass_list if bypass_list else DEFAULT_BYPASS_LIST
    no_proxy = ",".join(str(x) for x in bypass)
    port_num = int(port)

    if enabled:
        proxy_url = "http://%s:%d" % (host, port_num)
        socks_url = "socks5://%s:%d" % (host, port_num)
        lines = [
            "# Generated by Clash Tomcat",
            "export http_proxy=%s" % proxy_url,
            "export https_proxy=%s" % proxy_url,
            "export all_proxy=%s" % socks_url,
            "export HTTP_PROXY=%s" % proxy_url,
            "export HTTPS_PROXY=%s" % proxy_url,
            "export ALL_PROXY=%s" % socks_url,
            'export no_proxy="%s"' % no_proxy,
            'export NO_PROXY="%s"' % no_proxy,
            "_ct_env_state=on",
            "_ct_proxy_port=%d" % port_num,
        ]
    else:
        lines = [
            "# Generated by Clash Tomcat (system proxy disabled)",
            "unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY no_proxy NO_PROXY",
            "_ct_env_state=off",
            "_ct_proxy_port=%d" % port_num,
        ]
    lines.append(_PROXY_ENV_STATUS_HOOK.lstrip("\n"))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    return path


def apply_system_proxy(enabled, host="127.0.0.1", port=7897, bypass_list=None, dirs=None):
    """Enable or disable Ubuntu GNOME/KDE system proxy and update proxy.env."""
    port = int(port)
    bypass = list(bypass_list) if bypass_list else list(DEFAULT_BYPASS_LIST)
    env_file = write_proxy_env_file(enabled, host=host, port=port, bypass_list=bypass, dirs=dirs)

    errors = []
    methods = []

    gsettings = shutil.which("gsettings")
    if gsettings:
        if enabled:
            cmds = [
                [gsettings, "set", "org.gnome.system.proxy", "mode", "manual"],
                [gsettings, "set", "org.gnome.system.proxy.http", "host", host],
                [gsettings, "set", "org.gnome.system.proxy.http", "port", str(port)],
                [gsettings, "set", "org.gnome.system.proxy.https", "host", host],
                [gsettings, "set", "org.gnome.system.proxy.https", "port", str(port)],
                [gsettings, "set", "org.gnome.system.proxy.socks", "host", host],
                [gsettings, "set", "org.gnome.system.proxy.socks", "port", str(port)],
                [gsettings, "set", "org.gnome.system.proxy", "ignore-hosts", _format_gsettings_list(bypass)],
            ]
        else:
            cmds = [
                [gsettings, "set", "org.gnome.system.proxy", "mode", "none"],
            ]

        gnome_ok = True
        for cmd in cmds:
            rc, _, err = _run_cmd(cmd)
            if rc != 0:
                gnome_ok = False
                errors.append(err or ("gsettings failed: %s" % " ".join(cmd)))
                break
        if gnome_ok:
            methods.append("gnome")

    # KDE support (Kubuntu)
    kwrite = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
    if kwrite:
        if enabled:
            proxy_url = "http://%s:%d" % (host, port)
            socks_url = "socks://%s:%d" % (host, port)
            kcmds = [
                [kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "ProxyType", "1"],
                [kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "httpProxy", proxy_url],
                [kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "httpsProxy", proxy_url],
                [kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "socksProxy", socks_url],
                [kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "NoProxyFor", ",".join(bypass)],
            ]
        else:
            kcmds = [
                [kwrite, "--file", "kioslaverc", "--group", "Proxy Settings", "--key", "ProxyType", "0"],
            ]
        kde_ok = True
        for cmd in kcmds:
            rc, _, err = _run_cmd(cmd)
            if rc != 0:
                kde_ok = False
                errors.append(err)
                break
        if kde_ok:
            methods.append("kde")

    return {
        "ok": len(methods) > 0 or len(errors) == 0,
        "enabled": bool(enabled),
        "methods": methods,
        "env_file": env_file,
        "error": "; ".join(e for e in errors if e),
    }


def get_system_proxy_status():
    """Inspect current GNOME gsettings proxy status."""
    gsettings = shutil.which("gsettings")
    if not gsettings:
        return {"available": False, "mode": "unknown"}
    rc, mode_out, err = _run_cmd([gsettings, "get", "org.gnome.system.proxy", "mode"])
    if rc != 0:
        return {"available": False, "mode": "unknown", "error": err}
    mode = mode_out.strip("'\"")
    _, host_out, _ = _run_cmd([gsettings, "get", "org.gnome.system.proxy.http", "host"])
    _, port_out, _ = _run_cmd([gsettings, "get", "org.gnome.system.proxy.http", "port"])
    return {
        "available": True,
        "mode": mode,
        "http_host": host_out.strip("'\""),
        "http_port": port_out.strip(),
    }


def set_auto_launch(enabled, exec_path=None):
    """Create or remove XDG autostart desktop entry."""
    xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    autostart_dir = os.path.join(xdg, "autostart")
    os.makedirs(autostart_dir, exist_ok=True)
    desktop_file = os.path.join(autostart_dir, "clash-tomcat.desktop")

    if not enabled:
        if os.path.exists(desktop_file):
            os.remove(desktop_file)
        return {"enabled": False, "path": desktop_file}

    if not exec_path:
        exec_path = shutil.which("clash-tomcat") or ("python3 -m clash_tomcat.main")

    content = "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Clash Tomcat",
        "Comment=Mihomo (Clash.Meta) Proxy Client",
        "Exec=%s" % exec_path,
        "Icon=clash-tomcat",
        "Terminal=false",
        "Categories=Network;Utility;",
        "X-GNOME-Autostart-enabled=true",
        "",
    ])
    with open(desktop_file, "w", encoding="utf-8") as f:
        f.write(content)
    return {"enabled": True, "path": desktop_file}
