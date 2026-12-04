"""Central application service coordinating Mihomo core, profiles, system proxy, and telemetry."""

import json
import os
import threading
import time

from .config import get_app_dirs, load_settings, save_settings, write_runtime_config
from .core_manager import CoreManager
from .mihomo_api import MihomoApiError, MihomoClient
from .profile_manager import ProfileManager
from .system_proxy import apply_system_proxy, get_system_proxy_status, set_auto_launch, write_proxy_env_file


class AppService(object):
    """Coordinates settings, profiles, Mihomo core, system proxy, and tray/UI updates."""

    def __init__(self, dirs=None):
        self.dirs = dirs or get_app_dirs()
        self.settings = load_settings(self.dirs)
        self.core = CoreManager(self.dirs)
        self.profiles = ProfileManager(self.dirs)
        self.mihomo = MihomoClient(
            self.settings.get("external_controller", "127.0.0.1:9097"),
            self.settings.get("external_secret", ""),
        )
        self._lock = threading.RLock()
        self._traffic = {"up": 0, "down": 0, "memory": 0}
        self._stop_event = threading.Event()
        self._on_state_change = None
        self._quit_callback = None

        self._telemetry_thread = threading.Thread(target=self._telemetry_loop, daemon=True)
        self._autoupdate_thread = threading.Thread(target=self._autoupdate_loop, daemon=True)

    def set_state_listener(self, cb):
        self._on_state_change = cb

    def set_quit_callback(self, cb):
        self._quit_callback = cb

    def _notify_state(self):
        if self._on_state_change:
            try:
                self._on_state_change()
            except Exception:
                pass

    def get_active_profile_yaml(self):
        pid = self.settings.get("active_profile_id", "")
        if pid:
            txt = self.profiles.get_profile_yaml(pid)
            if txt:
                return txt
        items = self.profiles.list_profiles()
        if items:
            first_id = items[0]["id"]
            self.settings["active_profile_id"] = first_id
            save_settings(self.settings, self.dirs)
            return self.profiles.get_profile_yaml(first_id)
        return ""

    def start(self):
        self._telemetry_thread.start()
        self._autoupdate_thread.start()

        # Check TUN capabilities on startup; if tun_enable was saved True but lacks cap, disable safely
        if self.settings.get("tun_enable"):
            cap = self.core.get_tun_capability_status()
            if not cap.get("ready"):
                self.core.append_log("warning", "TUN mode disabled on startup: missing CAP_NET_ADMIN")
                self.settings["tun_enable"] = False
                save_settings(self.settings, self.dirs)

        yaml_text = self.get_active_profile_yaml()
        if self.core.find_core_binary():
            ok, msg = self.core.start(yaml_text, self.settings)
            if not ok:
                self.core.append_log("error", "Startup core error: %s" % msg)
        else:
            self.core.append_log("warning", "Mihomo core binary not found; please install or download it in Settings")

        term_proxy = bool(self.settings.get("terminal_proxy"))
        if self.settings.get("system_proxy"):
            apply_system_proxy(
                True,
                port=self.settings.get("mixed_port", 7897),
                bypass_list=self.settings.get("bypass_list"),
                dirs=self.dirs,
            )
        else:
            write_proxy_env_file(
                term_proxy,
                port=self.settings.get("mixed_port", 7897),
                bypass_list=self.settings.get("bypass_list"),
                dirs=self.dirs,
            )

    def stop(self):
        self._stop_event.set()
        if self.settings.get("system_proxy"):
            apply_system_proxy(False, dirs=self.dirs)
        elif not os.path.exists(self.dirs["proxy_env_file"]):
            write_proxy_env_file(
                False,
                port=self.settings.get("mixed_port", 7897),
                bypass_list=self.settings.get("bypass_list"),
                dirs=self.dirs,
            )
        self.core.stop()

    def request_quit(self):
        self.stop()
        if self._quit_callback:
            self._quit_callback()

    def _telemetry_loop(self):
        while not self._stop_event.is_set():
            if self.core.is_running():
                try:
                    stream = self.mihomo.open_stream("/traffic", timeout=5.0)
                    for line in iter(stream.readline, b""):
                        if self._stop_event.is_set() or not self.core.is_running():
                            break
                        raw = line.decode("utf-8", errors="replace").strip()
                        if not raw:
                            continue
                        try:
                            data = json.loads(raw)
                            self._traffic["up"] = int(data.get("up", 0))
                            self._traffic["down"] = int(data.get("down", 0))
                        except Exception:
                            pass
                except Exception:
                    self._traffic["up"] = 0
                    self._traffic["down"] = 0
            else:
                self._traffic["up"] = 0
                self._traffic["down"] = 0
            self._stop_event.wait(1.5)

    def _autoupdate_loop(self):
        last_check = {}
        while not self._stop_event.is_set():
            self._stop_event.wait(60.0)
            if self._stop_event.is_set():
                break
            now = int(time.time())
            for p in self.profiles.list_profiles():
                interval_h = int(p.get("update_interval") or 0)
                if interval_h <= 0 or p.get("type") != "remote":
                    continue
                pid = p["id"]
                updated_at = int(p.get("updated_at") or 0)
                if now - max(updated_at, last_check.get(pid, 0)) >= interval_h * 3600:
                    last_check[pid] = now
                    try:
                        self.profiles.update_profile(pid, proxy_port=self.settings.get("mixed_port", 7897))
                        self.core.append_log("info", "Auto-updated profile: %s" % p.get("name"))
                        if pid == self.settings.get("active_profile_id"):
                            self.reload_core_config()
                    except Exception as e:
                        self.core.append_log("warning", "Auto-update failed for %s: %s" % (p.get("name"), e))

    def _check_tun_interface(self):
        for iface in ("Meta", "utun", "mihomo"):
            if os.path.exists("/sys/class/net/" + iface):
                return iface
        try:
            for name in os.listdir("/sys/class/net"):
                if name.startswith("utun") or name.startswith("tun"):
                    return name
        except Exception:
            pass
        return ""

    def get_state(self):
        core_status = self.core.get_status()
        sys_proxy_status = get_system_proxy_status()
        active_id = self.settings.get("active_profile_id", "")
        active_profile = self.profiles.get_profile(active_id) if active_id else None

        mihomo_ver = {}
        mem_bytes = 0
        if core_status["running"]:
            try:
                mihomo_ver = self.mihomo.get_version()
            except Exception:
                pass
            try:
                conns = self.mihomo.get_connections()
                mem_bytes = int(conns.get("memory", 0))
            except Exception:
                pass

        return {
            "settings": dict(self.settings),
            "core": core_status,
            "mihomo_version": mihomo_ver,
            "system_proxy_status": sys_proxy_status,
            "active_profile": active_profile,
            "traffic": {
                "up": self._traffic["up"],
                "down": self._traffic["down"],
                "memory": mem_bytes,
            },
            "tun_interface": self._check_tun_interface() if self.settings.get("tun_enable") else "",
            "proxy_env_file": self.dirs["proxy_env_file"],
        }

    def reload_core_config(self):
        yaml_text = self.get_active_profile_yaml()
        self.core.ensure_geodata()
        _, runtime_path = write_runtime_config(yaml_text, self.settings, dirs=self.dirs)
        if not self.core.is_running():
            return self.core.start(yaml_text, self.settings)
        try:
            self.mihomo.reload_configs(runtime_path, force=True)
            return True, "Reloaded"
        except MihomoApiError:
            return self.core.restart(yaml_text, self.settings)

    def set_mode(self, mode):
        if mode not in ("rule", "global", "direct"):
            raise ValueError("Invalid mode: %s" % mode)
        with self._lock:
            self.settings["mode"] = mode
            save_settings(self.settings, self.dirs)
            yaml_text = self.get_active_profile_yaml()
            write_runtime_config(yaml_text, self.settings, dirs=self.dirs)
            if self.core.is_running():
                patched = False
                for _ in range(6):
                    try:
                        self.mihomo.patch_configs({"mode": mode})
                        patched = True
                        break
                    except MihomoApiError:
                        if not self.core.is_running():
                            break
                        time.sleep(0.25)
                if not patched:
                    self.core.restart(yaml_text, self.settings)
            self.core.append_log("info", "Proxy mode switched to: %s" % mode)
        self._notify_state()
        return {"ok": True, "mode": mode}

    def set_system_proxy(self, enabled):
        with self._lock:
            enabled = bool(enabled)
            res = apply_system_proxy(
                enabled,
                port=self.settings.get("mixed_port", 7897),
                bypass_list=self.settings.get("bypass_list"),
                dirs=self.dirs,
            )
            if (not enabled) and self.settings.get("terminal_proxy"):
                write_proxy_env_file(
                    True,
                    port=self.settings.get("mixed_port", 7897),
                    bypass_list=self.settings.get("bypass_list"),
                    dirs=self.dirs,
                )
            self.settings["system_proxy"] = enabled
            save_settings(self.settings, self.dirs)
            self.core.append_log("info", "System proxy %s" % ("enabled" if enabled else "disabled"))
        self._notify_state()
        return res

    def set_tun_mode(self, enabled, authorize=False):
        with self._lock:
            enabled = bool(enabled)
            if enabled:
                cap = self.core.get_tun_capability_status()
                if not cap.get("ready"):
                    if authorize:
                        auth_res = self.core.grant_tun_capabilities()
                        if not auth_res.get("ok"):
                            return {
                                "ok": False,
                                "needs_capability": True,
                                "error": auth_res.get("error", "Authorization failed"),
                            }
                    else:
                        return {
                            "ok": False,
                            "needs_capability": True,
                            "error": "Mihomo needs CAP_NET_ADMIN capability for TUN mode",
                        }

            self.settings["tun_enable"] = enabled
            save_settings(self.settings, self.dirs)
            ok, msg = self.reload_core_config()
            self.core.append_log("info", "TUN mode %s (%s)" % ("enabled" if enabled else "disabled", msg))
        self._notify_state()
        return {"ok": ok, "tun_enable": enabled, "message": msg}

    def update_settings(self, patch):
        if not isinstance(patch, dict):
            raise ValueError("Invalid settings payload")
        with self._lock:
            old = dict(self.settings)
            for k, v in patch.items():
                if k in self.settings:
                    self.settings[k] = v
            save_settings(self.settings, self.dirs)

            self.mihomo.update_endpoint(
                self.settings.get("external_controller", "127.0.0.1:9097"),
                self.settings.get("external_secret", ""),
            )

            if "auto_launch" in patch and patch["auto_launch"] != old.get("auto_launch"):
                set_auto_launch(bool(self.settings["auto_launch"]))

            core_keys = (
                "mixed_port",
                "allow_lan",
                "ipv6",
                "mode",
                "log_level",
                "external_controller",
                "external_secret",
                "tun_enable",
                "tun_stack",
                "tun_strict_route",
                "dns_fake_ip",
            )
            restart_keys = ("mixed_port", "external_controller", "external_secret", "tun_enable", "tun_stack")

            if any(k in patch for k in restart_keys):
                yaml_text = self.get_active_profile_yaml()
                self.core.restart(yaml_text, self.settings)
            elif any(k in patch for k in core_keys):
                self.reload_core_config()

            if self.settings.get("system_proxy") and (
                "mixed_port" in patch or "bypass_list" in patch or "system_proxy" in patch
            ):
                apply_system_proxy(
                    True,
                    port=self.settings.get("mixed_port", 7897),
                    bypass_list=self.settings.get("bypass_list"),
                    dirs=self.dirs,
                )
            elif "system_proxy" in patch and not self.settings.get("system_proxy"):
                apply_system_proxy(False, dirs=self.dirs)
                if self.settings.get("terminal_proxy"):
                    write_proxy_env_file(
                        True,
                        port=self.settings.get("mixed_port", 7897),
                        bypass_list=self.settings.get("bypass_list"),
                        dirs=self.dirs,
                    )
            elif "terminal_proxy" in patch or (self.settings.get("terminal_proxy") and ("mixed_port" in patch or "bypass_list" in patch)):
                write_proxy_env_file(
                    bool(self.settings.get("terminal_proxy") or self.settings.get("system_proxy")),
                    port=self.settings.get("mixed_port", 7897),
                    bypass_list=self.settings.get("bypass_list"),
                    dirs=self.dirs,
                )

        self._notify_state()
        return dict(self.settings)

    def activate_profile(self, profile_id):
        profile = self.profiles.get_profile(profile_id)
        if not profile:
            raise ValueError("Profile not found")
        with self._lock:
            self.settings["active_profile_id"] = profile_id
            save_settings(self.settings, self.dirs)
            ok, msg = self.reload_core_config()
            self.core.append_log("info", "Activated profile: %s (%s)" % (profile.get("name"), msg))
        self._notify_state()
        return {"ok": ok, "message": msg, "active_profile": profile}
