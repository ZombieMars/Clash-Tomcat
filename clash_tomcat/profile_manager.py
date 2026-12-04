"""Subscription URL importer, YAML validator, and profile store."""

import base64
import http.client
import json
import os
import re
import shutil
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import yaml

from .config import get_app_dirs


DEFAULT_USER_AGENT = "ClashTomcat/1.0 clash-verge/v1.7.7 Mihomo/1.19"


def parse_subscription_userinfo(header_value):
    """Parse Subscription-Userinfo header into dict of ints."""
    info = {}
    if not header_value:
        return info
    for part in str(header_value).split(";"):
        part = part.strip()
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k = k.strip().lower()
        v = v.strip()
        if k in ("upload", "download", "total", "expire"):
            try:
                info[k] = int(float(v))
            except ValueError:
                pass
    return info


def _extract_filename_from_disposition(header_value):
    if not header_value:
        return ""
    m_star = re.search(r"filename\*\s*=\s*([^;]+)", header_value, re.IGNORECASE)
    if m_star:
        raw = m_star.group(1).strip().strip("\"'")
        if "''" in raw:
            _, encoded = raw.split("''", 1)
            return urllib.parse.unquote(encoded)
        return urllib.parse.unquote(raw)
    m = re.search(r'filename\s*=\s*"?([^";]+)"?', header_value, re.IGNORECASE)
    if m:
        return urllib.parse.unquote(m.group(1).strip())
    return ""


def _guess_name_from_url(url):
    parsed = urllib.parse.urlparse(url)
    base = os.path.basename(parsed.path.rstrip("/"))
    if base and base not in ("sub", "subscribe", "clash", "link", "download"):
        return urllib.parse.unquote(base)
    return parsed.netloc or "Subscription"


def decode_and_validate_clash_yaml(raw_text):
    """Parse and validate Clash/Mihomo YAML text (supports plain or base64-wrapped YAML).

    Returns normalized YAML text. Raises ValueError on invalid content.
    """
    if not raw_text or not raw_text.strip():
        raise ValueError("Profile content is empty")

    text = raw_text.strip()
    loaded = None
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ValueError("Invalid YAML syntax: %s" % e)

    # Some subscription panels return base64-encoded Clash YAML
    if isinstance(loaded, str):
        try:
            padded = text + "=" * ((4 - len(text) % 4) % 4)
            decoded = base64.b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
            loaded2 = yaml.safe_load(decoded)
            if isinstance(loaded2, dict):
                text = decoded
                loaded = loaded2
        except Exception:
            pass

    if not isinstance(loaded, dict):
        raise ValueError(
            "Subscription did not return a Clash YAML configuration. "
            "If the URL returns base64 v2ray links, use a Clash/Mihomo subscription URL."
        )

    valid_keys = ("proxies", "proxy-groups", "proxy-providers", "rules", "rule-providers")
    if not any(k in loaded for k in valid_keys):
        raise ValueError("YAML does not contain Clash proxy/rule fields (proxies, proxy-groups, or rules)")

    return text


class ProfileManager(object):
    """Manages subscription and local profiles on disk."""

    def __init__(self, dirs=None):
        self.dirs = dirs or get_app_dirs()
        self._index_path = self.dirs["profiles_index"]

    def _load_index(self):
        if not os.path.isfile(self._index_path):
            return []
        try:
            with open(self._index_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return []

    def _save_index(self, items):
        tmp = self._index_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=2, ensure_ascii=False)
        shutil.move(tmp, self._index_path)

    def list_profiles(self):
        return self._load_index()

    def get_profile(self, profile_id):
        for p in self._load_index():
            if p.get("id") == profile_id:
                return p
        return None

    def get_profile_yaml_path(self, profile_id):
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(profile_id))
        return os.path.join(self.dirs["profiles_dir"], safe_id + ".yaml")

    def get_profile_yaml(self, profile_id):
        path = self.get_profile_yaml_path(profile_id)
        if not os.path.isfile(path):
            return ""
        with open(path, "r", encoding="utf-8") as f:
            return f.read()

    def save_profile_yaml(self, profile_id, yaml_text):
        profile = self.get_profile(profile_id)
        if not profile:
            raise ValueError("Profile not found: %s" % profile_id)
        validated = decode_and_validate_clash_yaml(yaml_text)
        path = self.get_profile_yaml_path(profile_id)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(validated)
        shutil.move(tmp, path)

        items = self._load_index()
        for item in items:
            if item.get("id") == profile_id:
                item["updated_at"] = int(time.time())
                try:
                    parsed = yaml.safe_load(validated)
                    item["node_count"] = len(parsed.get("proxies") or [])
                except Exception:
                    pass
                break
        self._save_index(items)
        return True

    def _resolve_host_via_doh(self, hostname):
        """Resolve an IPv4 address via public IP-based DoH when system DNS is broken."""
        qname = urllib.parse.quote(hostname, safe="")
        endpoints = [
            "https://223.5.5.5/resolve?name=%s&type=A" % qname,
            "https://223.6.6.6/resolve?name=%s&type=A" % qname,
            "https://1.1.1.1/dns-query?name=%s&type=A" % qname,
        ]
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for ep in endpoints:
            try:
                req = urllib.request.Request(
                    ep,
                    headers={"Accept": "application/dns-json", "User-Agent": DEFAULT_USER_AGENT},
                )
                resp = opener.open(req, timeout=5.0)
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                for ans in data.get("Answer") or []:
                    if int(ans.get("type", 0)) == 1 and ans.get("data"):
                        return str(ans["data"]).strip()
            except Exception:
                continue
        return ""

    def _fetch_via_resolved_ip(self, url, ip_addr, redirects=3):
        """Fetch an HTTP/HTTPS URL directly against a resolved IP preserving SNI & Host."""
        parsed = urllib.parse.urlparse(url)
        scheme = parsed.scheme.lower()
        hostname = parsed.hostname
        port = parsed.port or (443 if scheme == "https" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        req_headers = {
            "Host": parsed.netloc,
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "*/*",
            "Connection": "close",
        }

        if scheme == "https":
            ctx = ssl.create_default_context()
            raw_sock = socket.create_connection((ip_addr, port), timeout=15.0)
            ssl_sock = ctx.wrap_socket(raw_sock, server_hostname=hostname)
            conn = http.client.HTTPSConnection(hostname, port=port, timeout=15.0)
            conn.sock = ssl_sock
        else:
            conn = http.client.HTTPConnection(ip_addr, port=port, timeout=15.0)

        try:
            conn.request("GET", path, headers=req_headers)
            resp = conn.getresponse()
            if resp.status in (301, 302, 303, 307, 308) and redirects > 0:
                loc = resp.getheader("Location")
                if loc:
                    next_url = urllib.parse.urljoin(url, loc)
                    next_host = urllib.parse.urlparse(next_url).hostname
                    next_ip = ip_addr if next_host == hostname else self._resolve_host_via_doh(next_host)
                    if next_ip:
                        return self._fetch_via_resolved_ip(next_url, next_ip, redirects=redirects - 1)
            raw_bytes = resp.read()
            if resp.status >= 400:
                raise urllib.error.HTTPError(url, resp.status, resp.reason, resp.headers, None)
            raw_text = raw_bytes.decode("utf-8", errors="replace")
            headers = {k.lower(): v for k, v in resp.getheaders()}
            return raw_text, headers
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _fetch_url(self, url, use_proxy=False, proxy_port=7897):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "*/*",
            },
        )
        if use_proxy and proxy_port:
            proxy_url = "http://127.0.0.1:%d" % int(proxy_port)
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
            )
        else:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        try:
            resp = opener.open(req, timeout=20.0)
            raw_bytes = resp.read()
            raw_text = raw_bytes.decode("utf-8", errors="replace")
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return raw_text, headers
        except urllib.error.URLError as e:
            msg = str(e).lower()
            is_dns_err = isinstance(getattr(e, "reason", None), socket.gaierror) or (
                "name resolution" in msg or "name or service not known" in msg or "getaddrinfo failed" in msg
            )
            if (not use_proxy) and is_dns_err:
                host = urllib.parse.urlparse(url).hostname
                ip_addr = self._resolve_host_via_doh(host) if host else ""
                if ip_addr:
                    return self._fetch_via_resolved_ip(url, ip_addr)
            raise

    def import_from_url(self, url, name="", use_proxy=False, proxy_port=7897, update_interval=0):
        url = (url or "").strip()
        if not url.startswith("http://") and not url.startswith("https://"):
            raise ValueError("Subscription URL must start with http:// or https://")

        raw_text, headers = self._fetch_url(url, use_proxy=use_proxy, proxy_port=proxy_port)
        validated_yaml = decode_and_validate_clash_yaml(raw_text)
        parsed = yaml.safe_load(validated_yaml)

        resolved_name = (name or "").strip()
        if not resolved_name:
            resolved_name = _extract_filename_from_disposition(headers.get("content-disposition", ""))
        if not resolved_name:
            resolved_name = _guess_name_from_url(url)

        userinfo = parse_subscription_userinfo(headers.get("subscription-userinfo", ""))
        hdr_interval = 0
        try:
            hdr_interval = int(headers.get("profile-update-interval", "0"))
        except ValueError:
            hdr_interval = 0

        profile_id = "p_" + uuid.uuid4().hex[:10]
        yaml_path = self.get_profile_yaml_path(profile_id)
        with open(yaml_path, "w", encoding="utf-8") as f:
            f.write(validated_yaml)

        entry = {
            "id": profile_id,
            "name": resolved_name,
            "type": "remote",
            "url": url,
            "use_proxy": bool(use_proxy),
            "update_interval": int(update_interval or hdr_interval or 0),
            "updated_at": int(time.time()),
            "userinfo": userinfo,
            "node_count": len(parsed.get("proxies") or []),
            "home_url": headers.get("profile-web-page-url", ""),
        }

        items = self._load_index()
        items.append(entry)
        self._save_index(items)
        return entry

    def import_local(self, name, yaml_text):
        validated_yaml = decode_and_validate_clash_yaml(yaml_text)
        parsed = yaml.safe_load(validated_yaml)
        profile_id = "p_" + uuid.uuid4().hex[:10]
        yaml_path = self.get_profile_yaml_path(profile_id)
        with open(yaml_path, "w", encoding="utf-8") as f:
            f.write(validated_yaml)

        entry = {
            "id": profile_id,
            "name": (name or "").strip() or "Local Profile",
            "type": "local",
            "url": "",
            "use_proxy": False,
            "update_interval": 0,
            "updated_at": int(time.time()),
            "userinfo": {},
            "node_count": len(parsed.get("proxies") or []),
            "home_url": "",
        }
        items = self._load_index()
        items.append(entry)
        self._save_index(items)
        return entry

    def update_profile(self, profile_id, proxy_port=7897):
        items = self._load_index()
        target = None
        for item in items:
            if item.get("id") == profile_id:
                target = item
                break
        if not target:
            raise ValueError("Profile not found")
        if target.get("type") != "remote" or not target.get("url"):
            raise ValueError("Only remote subscription profiles can be updated")

        raw_text, headers = self._fetch_url(
            target["url"],
            use_proxy=bool(target.get("use_proxy", False)),
            proxy_port=proxy_port,
        )
        validated_yaml = decode_and_validate_clash_yaml(raw_text)
        parsed = yaml.safe_load(validated_yaml)

        yaml_path = self.get_profile_yaml_path(profile_id)
        tmp = yaml_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(validated_yaml)
        shutil.move(tmp, yaml_path)

        userinfo = parse_subscription_userinfo(headers.get("subscription-userinfo", ""))
        if userinfo:
            target["userinfo"] = userinfo
        target["updated_at"] = int(time.time())
        target["node_count"] = len(parsed.get("proxies") or [])
        if headers.get("profile-web-page-url"):
            target["home_url"] = headers.get("profile-web-page-url")
        self._save_index(items)
        return target

    def update_meta(self, profile_id, name=None, url=None, use_proxy=None, update_interval=None):
        items = self._load_index()
        target = None
        for item in items:
            if item.get("id") == profile_id:
                target = item
                break
        if not target:
            raise ValueError("Profile not found")
        if name is not None and name.strip():
            target["name"] = name.strip()
        if url is not None:
            target["url"] = url.strip()
        if use_proxy is not None:
            target["use_proxy"] = bool(use_proxy)
        if update_interval is not None:
            target["update_interval"] = int(update_interval)
        self._save_index(items)
        return target

    def delete_profile(self, profile_id):
        items = self._load_index()
        new_items = [x for x in items if x.get("id") != profile_id]
        if len(new_items) == len(items):
            return False
        self._save_index(new_items)
        yaml_path = self.get_profile_yaml_path(profile_id)
        if os.path.exists(yaml_path):
            os.remove(yaml_path)
        return True
