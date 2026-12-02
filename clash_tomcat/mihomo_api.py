"""HTTP client for Mihomo (Clash.Meta) External Controller REST API."""

import json
import urllib.error
import urllib.parse
import urllib.request


class MihomoApiError(Exception):
    """Raised when a Mihomo REST API request fails."""


class MihomoClient(object):
    """Lightweight stdlib client for Mihomo External Controller API."""

    def __init__(self, controller="127.0.0.1:9097", secret=""):
        self.update_endpoint(controller, secret)

    def update_endpoint(self, controller, secret=""):
        ctrl = (controller or "127.0.0.1:9097").strip()
        if ctrl.startswith("0.0.0.0:"):
            ctrl = "127.0.0.1:" + ctrl.split(":", 1)[1]
        if not ctrl.startswith("http://") and not ctrl.startswith("https://"):
            ctrl = "http://" + ctrl
        self.base_url = ctrl.rstrip("/")
        self.secret = secret or ""

    def _headers(self, extra=None):
        headers = {"Content-Type": "application/json"}
        if self.secret:
            headers["Authorization"] = "Bearer " + self.secret
        if extra:
            headers.update(extra)
        return headers

    def _request(self, method, path, body=None, timeout=5.0):
        url = self.base_url + path
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=self._headers(), method=method)
        # Bypass any system proxy for localhost controller calls
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            resp = opener.open(req, timeout=timeout)
            raw = resp.read().decode("utf-8", errors="replace")
            if not raw:
                return {}
            try:
                return json.loads(raw)
            except ValueError:
                return {"raw": raw}
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            raise MihomoApiError("HTTP %s on %s: %s" % (e.code, path, err_body or e.reason))
        except Exception as e:
            raise MihomoApiError("Request %s failed: %s" % (path, e))

    def get_version(self):
        return self._request("GET", "/version", timeout=3.0)

    def get_configs(self):
        return self._request("GET", "/configs", timeout=3.0)

    def patch_configs(self, patch):
        return self._request("PATCH", "/configs", body=patch, timeout=5.0)

    def reload_configs(self, config_path, force=True):
        qs = "?force=true" if force else ""
        return self._request("PUT", "/configs" + qs, body={"path": config_path}, timeout=10.0)

    def get_proxies(self):
        return self._request("GET", "/proxies", timeout=5.0)

    def select_proxy(self, group_name, proxy_name):
        encoded = urllib.parse.quote(group_name, safe="")
        return self._request("PUT", "/proxies/%s" % encoded, body={"name": proxy_name}, timeout=5.0)

    def test_proxy_delay(self, proxy_name, url="https://www.gstatic.com/generate_204", timeout_ms=5000):
        encoded = urllib.parse.quote(proxy_name, safe="")
        qs = urllib.parse.urlencode({"timeout": int(timeout_ms), "url": url})
        return self._request(
            "GET",
            "/proxies/%s/delay?%s" % (encoded, qs),
            timeout=(timeout_ms / 1000.0) + 3.0,
        )

    def test_group_delay(self, group_name, url="https://www.gstatic.com/generate_204", timeout_ms=5000):
        encoded = urllib.parse.quote(group_name, safe="")
        qs = urllib.parse.urlencode({"timeout": int(timeout_ms), "url": url})
        return self._request(
            "GET",
            "/group/%s/delay?%s" % (encoded, qs),
            timeout=(timeout_ms / 1000.0) + 5.0,
        )

    def get_connections(self):
        return self._request("GET", "/connections", timeout=4.0)

    def close_connection(self, conn_id):
        encoded = urllib.parse.quote(str(conn_id), safe="")
        return self._request("DELETE", "/connections/%s" % encoded, timeout=4.0)

    def close_all_connections(self):
        return self._request("DELETE", "/connections", timeout=4.0)

    def get_rules(self):
        return self._request("GET", "/rules", timeout=5.0)

    def flush_fakeip(self):
        return self._request("POST", "/cache/fakeip/flush", body={}, timeout=4.0)

    def open_stream(self, path, timeout=5.0):
        """Open a streaming response (e.g. /traffic, /memory, /logs)."""
        url = self.base_url + path
        req = urllib.request.Request(url, headers=self._headers(), method="GET")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(req, timeout=timeout)
