"""Mihomo (Clash.Meta) core binary lifecycle, logs, download, and TUN capabilities."""

import collections
import gzip
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import urllib.request

from .config import get_app_dirs, get_arch, write_runtime_config


MIHOMO_RELEASE_API = "https://api.github.com/repos/MetaCubeX/mihomo/releases/latest"


def _run_simple(cmd, timeout=10):
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = proc.communicate(timeout=timeout)
    return (
        proc.returncode,
        out.decode("utf-8", errors="replace").strip(),
        err.decode("utf-8", errors="replace").strip(),
    )


class CoreManager(object):
    """Controls the Mihomo proxy core subprocess and system integration."""

    def __init__(self, dirs=None):
        self.dirs = dirs or get_app_dirs()
        self._proc = None
        self._lock = threading.RLock()
        self._logs = collections.deque(maxlen=1000)
        self._reader_thread = None
        self._last_error = ""
        self._started_at = 0

    def append_log(self, level, message, source="tomcat"):
        ts = time.strftime("%H:%M:%S")
        self._logs.append({
            "time": ts,
            "level": level,
            "source": source,
            "message": message,
        })

    def get_logs(self, limit=300):
        items = list(self._logs)
        if limit and len(items) > limit:
            return items[-limit:]
        return items

    def clear_logs(self):
        self._logs.clear()

    def find_core_binary(self):
        candidates = [
            self.dirs["core_bin"],
            "/usr/local/bin/mihomo",
            "/usr/bin/mihomo",
            shutil.which("mihomo") or "",
        ]
        for c in candidates:
            if c and os.path.isfile(c) and os.access(c, os.X_OK):
                return c
        return ""

    def get_core_version(self):
        bin_path = self.find_core_binary()
        if not bin_path:
            return ""
        try:
            rc, out, err = _run_simple([bin_path, "-v"], timeout=3)
            txt = out or err
            if rc == 0 and txt:
                return txt.splitlines()[0].strip()
        except Exception:
            pass
        return ""

    def get_tun_capability_status(self):
        """Check whether the Mihomo binary has CAP_NET_ADMIN for unprivileged TUN."""
        bin_path = self.find_core_binary()
        if not bin_path:
            return {"ready": False, "reason": "core_missing", "binary": ""}

        if os.geteuid() == 0:
            return {"ready": True, "reason": "root", "binary": bin_path}

        getcap = shutil.which("getcap") or ("/sbin/getcap" if os.path.exists("/sbin/getcap") else "")
        if not getcap:
            return {"ready": False, "reason": "getcap_missing", "binary": bin_path}

        try:
            rc, out, _ = _run_simple([getcap, bin_path], timeout=3)
            if rc == 0 and "cap_net_admin" in out:
                return {"ready": True, "reason": "setcap", "binary": bin_path, "caps": out}
        except Exception as e:
            return {"ready": False, "reason": str(e), "binary": bin_path}

        return {"ready": False, "reason": "needs_cap_net_admin", "binary": bin_path}

    def grant_tun_capabilities(self):
        """Invoke pkexec (or passwordless sudo) to grant CAP_NET_ADMIN to mihomo."""
        bin_path = self.find_core_binary()
        if not bin_path:
            return {"ok": False, "error": "Mihomo core binary not found"}

        setcap = shutil.which("setcap") or ("/sbin/setcap" if os.path.exists("/sbin/setcap") else "")
        if not setcap:
            return {"ok": False, "error": "setcap utility not found (install libcap2-bin)"}

        caps = "cap_net_admin,cap_net_bind_service,cap_net_raw=+ep"

        # Try passwordless sudo first if available (e.g., headless / CI / sudo NOPASSWD)
        sudo = shutil.which("sudo")
        if sudo:
            rc, _, _ = _run_simple([sudo, "-n", setcap, caps, bin_path], timeout=5)
            if rc == 0:
                self.append_log("info", "Granted TUN capabilities via sudo setcap")
                return {"ok": True, "method": "sudo"}

        pkexec = shutil.which("pkexec")
        if pkexec:
            try:
                rc, _, err = _run_simple([pkexec, setcap, caps, bin_path], timeout=60)
                if rc == 0:
                    self.append_log("info", "Granted TUN capabilities via pkexec")
                    return {"ok": True, "method": "pkexec"}
                return {"ok": False, "error": err or ("pkexec exited with code %d" % rc)}
            except Exception as e:
                return {"ok": False, "error": str(e)}

        return {
            "ok": False,
            "error": "Please run manually: sudo setcap %s %s" % (caps, bin_path),
        }

    def is_running(self):
        with self._lock:
            if self._proc is None:
                return False
            return self._proc.poll() is None

    def get_status(self):
        bin_path = self.find_core_binary()
        running = self.is_running()
        pid = self._proc.pid if (self._proc and running) else None
        tun_cap = self.get_tun_capability_status()
        return {
            "running": running,
            "pid": pid,
            "binary": bin_path,
            "version": self.get_core_version() if bin_path else "",
            "arch": get_arch(),
            "started_at": self._started_at if running else 0,
            "last_error": self._last_error,
            "tun_cap": tun_cap,
        }

    def validate_config(self, yaml_path=None):
        bin_path = self.find_core_binary()
        if not bin_path:
            return False, "Mihomo core binary not installed"
        target = yaml_path or self.dirs["runtime_yaml"]
        rc, out, err = _run_simple(
            [bin_path, "-d", self.dirs["mihomo_home"], "-t", "-f", target],
            timeout=15,
        )
        msg = (out + "\n" + err).strip()
        return rc == 0, msg

    def _stream_output(self, proc):
        try:
            for raw_line in iter(proc.stdout.readline, b""):
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", errors="replace").rstrip()
                if not line:
                    continue
                lvl = "info"
                low = line.lower()
                if "level=error" in low or " err " in low or "[error]" in low:
                    lvl = "error"
                    if "bind: address already in use" in low:
                        self._last_error = "Port bind conflict: " + line
                elif "level=warn" in low or "[warn]" in low:
                    lvl = "warning"
                elif "level=debug" in low or "[debug]" in low:
                    lvl = "debug"
                self.append_log(lvl, line, source="mihomo")
        except Exception as e:
            self.append_log("warning", "Log stream ended: %s" % e)
        finally:
            rc = proc.poll()
            if rc is not None and rc != 0:
                self._last_error = "Mihomo exited with code %d" % rc
                self.append_log("error", self._last_error)

    def ensure_geodata(self):
        """Seed bundled geodata files (geoip.metadb, Country.mmdb, etc.) into mihomo_home."""
        geodata_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "geodata")
        if not os.path.isdir(geodata_dir):
            return
        for fname in os.listdir(geodata_dir):
            src = os.path.join(geodata_dir, fname)
            dst = os.path.join(self.dirs["mihomo_home"], fname)
            if not os.path.isfile(src):
                continue
            # Copy if missing or smaller than 50% of bundled size (incomplete/corrupt download)
            min_size = max(102400, int(os.path.getsize(src) * 0.5))
            if (not os.path.isfile(dst)) or os.path.getsize(dst) < min_size:
                try:
                    shutil.copy2(src, dst)
                except Exception as e:
                    self.append_log("warning", "Failed to copy geodata %s: %s" % (fname, e))

    def start(self, profile_yaml_text, settings):
        with self._lock:
            if self.is_running():
                self.stop()

            bin_path = self.find_core_binary()
            if not bin_path:
                self._last_error = "Mihomo binary not found in %s" % self.dirs["core_dir"]
                self.append_log("error", self._last_error)
                return False, self._last_error

            self.ensure_geodata()
            _, runtime_path = write_runtime_config(profile_yaml_text, settings, dirs=self.dirs)
            self._last_error = ""

            cmd = [bin_path, "-d", self.dirs["mihomo_home"], "-f", runtime_path]
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    preexec_fn=os.setsid,
                )
            except Exception as e:
                self._last_error = "Failed to start Mihomo: %s" % e
                self.append_log("error", self._last_error)
                return False, self._last_error

            self._proc = proc
            self._started_at = int(time.time())
            self.append_log("info", "Started Mihomo core (pid=%d)" % proc.pid)

            t = threading.Thread(target=self._stream_output, args=(proc,), daemon=True)
            t.start()
            self._reader_thread = t

            # Wait briefly to catch immediate startup errors (e.g. port in use / bad yaml)
            for _ in range(10):
                if proc.poll() is not None:
                    self._last_error = "Mihomo terminated on startup (code=%d)" % proc.returncode
                    return False, self._last_error
                time.sleep(0.1)
            return True, "Started"

    def stop(self):
        with self._lock:
            proc = self._proc
            if not proc:
                return
            if proc.poll() is None:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                except Exception:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                for _ in range(30):
                    if proc.poll() is not None:
                        break
                    time.sleep(0.1)
                if proc.poll() is None:
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
            self._proc = None
            self.append_log("info", "Stopped Mihomo core")

    def restart(self, profile_yaml_text, settings):
        self.stop()
        return self.start(profile_yaml_text, settings)

    def select_asset_name(self, asset_names, arch):
        """Pick best Mihomo release .gz filename for the host architecture."""
        if arch == "amd64":
            preferred = [
                r"^mihomo-linux-amd64-compatible-v[\d.]+\.gz$",
                r"^mihomo-linux-amd64-v1-v[\d.]+\.gz$",
                r"^mihomo-linux-amd64-v[\d.]+\.gz$",
            ]
        elif arch == "arm64":
            preferred = [
                r"^mihomo-linux-arm64-v[\d.]+\.gz$",
            ]
        elif arch == "armv7":
            preferred = [
                r"^mihomo-linux-armv7-v[\d.]+\.gz$",
            ]
        else:
            preferred = []

        for pattern in preferred:
            for name in asset_names:
                if re.match(pattern, name):
                    return name
        return ""

    def download_core(self, mirror="", proxy_port=None):
        """Download latest Mihomo release binary for the current architecture."""
        arch = get_arch()
        if proxy_port:
            purl = "http://127.0.0.1:%d" % int(proxy_port)
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": purl, "https": purl})
            )
        else:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        req = urllib.request.Request(
            MIHOMO_RELEASE_API,
            headers={"User-Agent": "clash-tomcat/1.0"},
        )
        resp = opener.open(req, timeout=15.0)
        release = json.loads(resp.read().decode("utf-8"))
        assets = release.get("assets", [])
        asset_map = {a["name"]: a["browser_download_url"] for a in assets if "name" in a}
        chosen = self.select_asset_name(list(asset_map.keys()), arch)
        if not chosen:
            raise RuntimeError("No matching Mihomo release asset found for arch=%s" % arch)

        raw_url = asset_map[chosen]
        mirror = (mirror or "").strip().rstrip("/")
        candidates = [mirror] if mirror else ["", "https://gh-proxy.com", "https://ghfast.top"]

        bin_data = None
        last_err = None
        for m in candidates:
            dl_url = (m + "/" + raw_url) if m else raw_url
            self.append_log("info", "Downloading Mihomo %s (%s)..." % (release.get("tag_name", ""), dl_url))
            try:
                gz_req = urllib.request.Request(dl_url, headers={"User-Agent": "clash-tomcat/1.0"})
                gz_resp = opener.open(gz_req, timeout=15.0 if not m else 120.0)
                gz_data = gz_resp.read()
                bin_data = gzip.decompress(gz_data)
                break
            except Exception as e:
                last_err = e
                self.append_log("warning", "Download attempt failed (%s): %s" % (dl_url, e))

        if bin_data is None:
            raise RuntimeError("Failed to download Mihomo core: %s" % last_err)

        was_running = self.is_running()
        if was_running:
            self.stop()

        target = self.dirs["core_bin"]
        tmp = target + ".tmp"
        with open(tmp, "wb") as f:
            f.write(bin_data)
        os.chmod(tmp, 0o755)
        shutil.move(tmp, target)
        self.append_log("info", "Installed Mihomo %s to %s" % (release.get("tag_name", ""), target))
        return {
            "version": release.get("tag_name", ""),
            "asset": chosen,
            "path": target,
            "was_running": was_running,
        }
