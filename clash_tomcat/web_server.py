"""Embedded HTTP API + static Web UI server (Python 3.6+ compatible)."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import mimetypes
import os
from socketserver import ThreadingMixIn
import threading
import urllib.parse

from .mihomo_api import MihomoApiError
from .site_tester import PRESET_SITES, test_sites


WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _make_handler(service):
    class TomcatHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            # Silence noisy stderr access logs
            pass

        def _send_json(self, data, status=200):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_error_json(self, message, status=400):
            self._send_json({"ok": False, "error": str(message)}, status=status)

        def _read_json(self):
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8", errors="replace")
            if not raw.strip():
                return {}
            return json.loads(raw)

        def _serve_static(self, rel_path):
            if rel_path in ("", "/"):
                rel_path = "/index.html"
            clean = os.path.normpath(rel_path.lstrip("/"))
            if clean.startswith("..") or os.path.isabs(clean):
                self.send_error(403)
                return
            full_path = os.path.join(WEB_DIR, clean)
            if not os.path.isfile(full_path):
                self.send_error(404)
                return
            ctype, _ = mimetypes.guess_type(full_path)
            if not ctype:
                ctype = "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            with open(full_path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            query = urllib.parse.parse_qs(parsed.query)

            if not path.startswith("/api/"):
                self._serve_static(path)
                return

            try:
                if path == "/api/state":
                    self._send_json(service.get_state())
                elif path == "/api/profiles":
                    self._send_json({
                        "profiles": service.profiles.list_profiles(),
                        "active_profile_id": service.settings.get("active_profile_id", ""),
                    })
                elif path == "/api/profiles/yaml":
                    pid = (query.get("id") or [""])[0]
                    self._send_json({"id": pid, "yaml": service.profiles.get_profile_yaml(pid)})
                elif path == "/api/proxies":
                    data = service.mihomo.get_proxies()
                    self._send_json(data)
                elif path == "/api/connections":
                    data = service.mihomo.get_connections()
                    self._send_json(data)
                elif path == "/api/rules":
                    data = service.mihomo.get_rules()
                    self._send_json(data)
                elif path == "/api/logs":
                    limit = int((query.get("limit") or ["300"])[0])
                    self._send_json({"logs": service.core.get_logs(limit=limit)})
                elif path == "/api/site-test/presets":
                    self._send_json({"presets": PRESET_SITES})
                else:
                    self._send_error_json("Unknown API endpoint", status=404)
            except MihomoApiError as e:
                self._send_error_json(str(e), status=502)
            except Exception as e:
                self._send_error_json(str(e), status=500)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
            except Exception as e:
                self._send_error_json("Invalid JSON: %s" % e, status=400)
                return

            try:
                if path == "/api/mode":
                    res = service.set_mode(body.get("mode"))
                    self._send_json(res)
                elif path == "/api/system-proxy":
                    res = service.set_system_proxy(bool(body.get("enabled")))
                    self._send_json(res)
                elif path == "/api/tun":
                    res = service.set_tun_mode(
                        bool(body.get("enabled")),
                        authorize=bool(body.get("authorize", False)),
                    )
                    self._send_json(res)
                elif path == "/api/tun/authorize":
                    res = service.core.grant_tun_capabilities()
                    self._send_json(res)
                elif path == "/api/settings":
                    updated = service.update_settings(body)
                    self._send_json({"ok": True, "settings": updated})
                elif path == "/api/profiles/import-url":
                    entry = service.profiles.import_from_url(
                        url=body.get("url", ""),
                        name=body.get("name", ""),
                        use_proxy=bool(body.get("use_proxy", False)),
                        proxy_port=service.settings.get("mixed_port", 7897),
                        update_interval=int(body.get("update_interval") or 0),
                    )
                    if not service.settings.get("active_profile_id"):
                        service.activate_profile(entry["id"])
                    self._send_json({"ok": True, "profile": entry})
                elif path == "/api/profiles/import-local":
                    entry = service.profiles.import_local(
                        name=body.get("name", ""),
                        yaml_text=body.get("yaml", ""),
                    )
                    if not service.settings.get("active_profile_id"):
                        service.activate_profile(entry["id"])
                    self._send_json({"ok": True, "profile": entry})
                elif path == "/api/profiles/activate":
                    res = service.activate_profile(body.get("id", ""))
                    self._send_json(res)
                elif path == "/api/profiles/update":
                    pid = body.get("id", "")
                    port = service.settings.get("mixed_port", 7897)
                    if pid:
                        updated = service.profiles.update_profile(pid, proxy_port=port)
                        if pid == service.settings.get("active_profile_id"):
                            service.reload_core_config()
                        self._send_json({"ok": True, "profile": updated})
                    else:
                        results = []
                        for p in service.profiles.list_profiles():
                            if p.get("type") == "remote":
                                try:
                                    u = service.profiles.update_profile(p["id"], proxy_port=port)
                                    results.append({"id": p["id"], "ok": True, "profile": u})
                                except Exception as ex:
                                    results.append({"id": p["id"], "ok": False, "error": str(ex)})
                        service.reload_core_config()
                        self._send_json({"ok": True, "results": results})
                elif path == "/api/profiles/edit-meta":
                    updated = service.profiles.update_meta(
                        body.get("id", ""),
                        name=body.get("name"),
                        url=body.get("url"),
                        use_proxy=body.get("use_proxy"),
                        update_interval=body.get("update_interval"),
                    )
                    self._send_json({"ok": True, "profile": updated})
                elif path == "/api/profiles/yaml":
                    pid = body.get("id", "")
                    service.profiles.save_profile_yaml(pid, body.get("yaml", ""))
                    if pid == service.settings.get("active_profile_id"):
                        service.reload_core_config()
                    self._send_json({"ok": True})
                elif path == "/api/profiles/delete":
                    pid = body.get("id", "")
                    ok = service.profiles.delete_profile(pid)
                    if ok and pid == service.settings.get("active_profile_id"):
                        remaining = service.profiles.list_profiles()
                        if remaining:
                            service.activate_profile(remaining[0]["id"])
                        else:
                            service.settings["active_profile_id"] = ""
                            service.reload_core_config()
                    self._send_json({"ok": ok})
                elif path == "/api/proxies/select":
                    service.mihomo.select_proxy(body.get("group", ""), body.get("name", ""))
                    self._send_json({"ok": True})
                elif path == "/api/proxies/delay":
                    url = body.get("url") or service.settings.get("latency_test_url", "https://www.gstatic.com/generate_204")
                    timeout_ms = int(body.get("timeout") or 5000)
                    if body.get("group"):
                        res = service.mihomo.test_group_delay(body["group"], url=url, timeout_ms=timeout_ms)
                        self._send_json({"ok": True, "delays": res})
                    else:
                        res = service.mihomo.test_proxy_delay(body.get("name", ""), url=url, timeout_ms=timeout_ms)
                        self._send_json({"ok": True, "delay": res.get("delay", 0)})
                elif path == "/api/connections/close":
                    cid = body.get("id", "")
                    if cid:
                        service.mihomo.close_connection(cid)
                    else:
                        service.mihomo.close_all_connections()
                    self._send_json({"ok": True})
                elif path == "/api/logs/clear":
                    service.core.clear_logs()
                    self._send_json({"ok": True})
                elif path == "/api/core/restart":
                    yaml_text = service.get_active_profile_yaml()
                    ok, msg = service.core.restart(yaml_text, service.settings)
                    self._send_json({"ok": ok, "message": msg})
                elif path == "/api/core/download":
                    proxy_port = service.settings.get("mixed_port") if body.get("use_proxy") else None
                    mirror = body.get("mirror", service.settings.get("github_mirror", ""))
                    res = service.core.download_core(mirror=mirror, proxy_port=proxy_port)
                    yaml_text = service.get_active_profile_yaml()
                    service.core.start(yaml_text, service.settings)
                    self._send_json({"ok": True, "core": res})
                elif path == "/api/cache/flush-fakeip":
                    service.mihomo.flush_fakeip()
                    self._send_json({"ok": True})
                elif path == "/api/site-test/run":
                    use_proxy = bool(body.get("use_proxy", True))
                    proxy_port = int(service.settings.get("mixed_port", 7897)) if use_proxy else None
                    timeout = float(body.get("timeout", 6.0))
                    sites = body.get("sites")
                    if sites is None and body.get("url"):
                        sites = [{
                            "id": body.get("url"),
                            "name": body.get("name") or body.get("url"),
                            "url": body.get("url"),
                            "category": "自定义",
                        }]
                    results = test_sites(sites=sites, proxy_port=proxy_port, timeout=timeout)
                    self._send_json({
                        "ok": True,
                        "via": ("proxy:%d" % proxy_port) if proxy_port else "direct",
                        "results": results,
                    })
                elif path == "/api/app/quit":
                    self._send_json({"ok": True})
                    threading.Timer(0.15, service.request_quit).start()
                else:
                    self._send_error_json("Unknown API endpoint", status=404)
            except MihomoApiError as e:
                self._send_error_json(str(e), status=502)
            except ValueError as e:
                self._send_error_json(str(e), status=400)
            except Exception as e:
                self._send_error_json(str(e), status=500)

    return TomcatHandler


class WebUIServer(object):
    """Background HTTP server hosting the Clash Tomcat Web UI and API."""

    def __init__(self, service, host="127.0.0.1", port=19098):
        self.service = service
        self.host = host
        self.port = int(port)
        self.server = None
        self._thread = None

    def start(self):
        handler = _make_handler(self.service)
        # Try preferred port, fall back to ephemeral port if occupied
        try:
            self.server = ThreadingHTTPServer((self.host, self.port), handler)
        except OSError:
            self.server = ThreadingHTTPServer((self.host, 0), handler)
        self.port = self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self._thread.start()
        return self.url

    @property
    def url(self):
        return "http://%s:%d" % (self.host, self.port)

    def stop(self):
        if self.server:
            try:
                self.server.shutdown()
                self.server.server_close()
            except Exception:
                pass
            self.server = None
