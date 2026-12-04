"""Configuration, paths, settings persistence, and Mihomo runtime YAML builder."""

import copy
import json
import os
import platform
import shutil

import yaml


APP_DIR_ENV = "CLASH_TOMCAT_HOME"

DEFAULT_BYPASS_LIST = [
    "localhost",
    "127.0.0.0/8",
    "::1",
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "*.local",
]

DEFAULT_SETTINGS = {
    "mixed_port": 7897,
    "allow_lan": False,
    "ipv6": False,
    "mode": "rule",
    "log_level": "info",
    "external_controller": "127.0.0.1:9097",
    "external_secret": "",
    "system_proxy": False,
    "terminal_proxy": False,
    "tun_enable": False,
    "tun_stack": "mixed",
    "tun_strict_route": True,
    "dns_fake_ip": True,
    "bypass_list": list(DEFAULT_BYPASS_LIST),
    "theme": "light",
    "language": "zh",
    "auto_launch": False,
    "silent_start": False,
    "latency_test_url": "https://www.gstatic.com/generate_204",
    "ui_port": 19098,
    "github_mirror": "",
    "active_profile_id": "",
}

DEFAULT_DNS_CONFIG = {
    "enable": True,
    "listen": "0.0.0.0:1053",
    "ipv6": False,
    "enhanced-mode": "fake-ip",
    "fake-ip-range": "198.18.0.1/16",
    "fake-ip-filter": [
        "*.lan",
        "*.local",
        "localhost.ptlogin2.qq.com",
        "+.srv.nintendo.net",
        "+.stun.playstation.net",
        "xbox.*.microsoft.com",
        "+.xboxlive.com",
        "+.msftconnecttest.com",
        "+.msftncsi.com",
    ],
    "default-nameserver": [
        "223.5.5.5",
        "119.29.29.29",
    ],
    "nameserver": [
        "223.5.5.5",
        "119.29.29.29",
        "https://dns.alidns.com/dns-query",
        "https://doh.pub/dns-query",
    ],
}


def get_arch():
    """Return normalized CPU architecture string ('amd64', 'arm64', 'armv7', or raw)."""
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return "amd64"
    if machine in ("aarch64", "arm64"):
        return "arm64"
    if machine.startswith("armv7"):
        return "armv7"
    return machine


def get_app_dirs():
    """Return dictionary of application directories and key file paths."""
    base = os.environ.get(APP_DIR_ENV)
    if not base:
        xdg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        base = os.path.join(xdg, "clash-tomcat")

    profiles_dir = os.path.join(base, "profiles")
    core_dir = os.path.join(base, "core")
    logs_dir = os.path.join(base, "logs")
    mihomo_home = os.path.join(base, "mihomo")

    for d in (base, profiles_dir, core_dir, logs_dir, mihomo_home):
        os.makedirs(d, exist_ok=True)

    return {
        "base": base,
        "profiles_dir": profiles_dir,
        "core_dir": core_dir,
        "logs_dir": logs_dir,
        "mihomo_home": mihomo_home,
        "settings_file": os.path.join(base, "settings.json"),
        "profiles_index": os.path.join(base, "profiles.json"),
        "runtime_yaml": os.path.join(mihomo_home, "config.yaml"),
        "proxy_env_file": os.path.join(base, "proxy.env"),
        "core_bin": os.path.join(core_dir, "mihomo"),
        "lock_file": os.path.join(base, "app.lock"),
    }


def load_settings(dirs=None):
    """Load persisted settings merged with defaults."""
    if dirs is None:
        dirs = get_app_dirs()
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    path = dirs["settings_file"]
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if isinstance(saved, dict):
                settings.update(saved)
        except Exception:
            pass
    return settings


def save_settings(settings, dirs=None):
    """Atomically write settings.json."""
    if dirs is None:
        dirs = get_app_dirs()
    path = dirs["settings_file"]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
    shutil.move(tmp, path)


def build_base_empty_profile():
    """Return a minimal valid Mihomo YAML structure when no subscription is active."""
    return {
        "proxies": [],
        "proxy-groups": [
            {
                "name": "PROXY",
                "type": "select",
                "proxies": ["DIRECT"],
            }
        ],
        "rules": [
            "MATCH,DIRECT",
        ],
    }


def build_runtime_config(profile_yaml_text, settings):
    """Merge an active Clash/Mihomo profile YAML with Clash Tomcat runtime settings.

    Returns (runtime_dict, yaml_text).
    """
    parsed = None
    if profile_yaml_text and profile_yaml_text.strip():
        loaded = yaml.safe_load(profile_yaml_text)
        if isinstance(loaded, dict):
            parsed = loaded

    if parsed is None:
        config = build_base_empty_profile()
    else:
        config = copy.deepcopy(parsed)

    # Remove standalone port keys that could conflict with mixed-port
    for key in ("port", "socks-port", "redir-port", "tproxy-port"):
        config.pop(key, None)

    allow_lan = bool(settings.get("allow_lan", False))
    mode = settings.get("mode", "rule")
    if mode not in ("rule", "global", "direct"):
        mode = "rule"

    config["mixed-port"] = int(settings.get("mixed_port", 7897))
    config["allow-lan"] = allow_lan
    config["bind-address"] = "*" if allow_lan else "127.0.0.1"
    config["mode"] = mode
    config["log-level"] = settings.get("log_level", "info")
    config["ipv6"] = bool(settings.get("ipv6", False))
    config["external-controller"] = settings.get("external_controller", "127.0.0.1:9097")

    secret = settings.get("external_secret", "")
    if secret:
        config["secret"] = secret
    else:
        config.pop("secret", None)

    config.setdefault("unified-delay", True)
    config.setdefault("tcp-concurrent", True)
    config.setdefault("find-process-mode", "strict")

    tun_enable = bool(settings.get("tun_enable", False))
    tun_stack = settings.get("tun_stack", "mixed")
    if tun_stack not in ("mixed", "gvisor", "system"):
        tun_stack = "mixed"

    config["tun"] = {
        "enable": tun_enable,
        "stack": tun_stack,
        "dns-hijack": ["any:53", "tcp://any:53"],
        "auto-route": True,
        "auto-detect-interface": True,
        "strict-route": bool(settings.get("tun_strict_route", True)),
    }

    dns_fake_ip = bool(settings.get("dns_fake_ip", True))
    existing_dns = config.get("dns")
    if tun_enable:
        if isinstance(existing_dns, dict):
            dns_cfg = copy.deepcopy(existing_dns)
            dns_cfg["enable"] = True
            dns_cfg.setdefault("listen", "0.0.0.0:1053")
            dns_cfg["ipv6"] = bool(settings.get("ipv6", False))
            if not dns_cfg.get("enhanced-mode"):
                dns_cfg["enhanced-mode"] = "fake-ip" if dns_fake_ip else "redir-host"
            if dns_cfg.get("enhanced-mode") == "fake-ip":
                dns_cfg.setdefault("fake-ip-range", "198.18.0.1/16")
            if not dns_cfg.get("nameserver"):
                dns_cfg["nameserver"] = list(DEFAULT_DNS_CONFIG["nameserver"])
            config["dns"] = dns_cfg
        else:
            dns_cfg = copy.deepcopy(DEFAULT_DNS_CONFIG)
            dns_cfg["ipv6"] = bool(settings.get("ipv6", False))
            dns_cfg["enhanced-mode"] = "fake-ip" if dns_fake_ip else "redir-host"
            config["dns"] = dns_cfg
    else:
        if isinstance(existing_dns, dict):
            config["dns"] = existing_dns

    yaml_text = yaml.safe_dump(
        config,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )
    return config, yaml_text


def write_runtime_config(profile_yaml_text, settings, dirs=None):
    """Build and write runtime config.yaml for Mihomo."""
    if dirs is None:
        dirs = get_app_dirs()
    config, yaml_text = build_runtime_config(profile_yaml_text, settings)
    path = dirs["runtime_yaml"]
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(yaml_text)
    shutil.move(tmp, path)
    return config, path
