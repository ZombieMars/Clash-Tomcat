"""Unit and integration tests for Clash Tomcat (Python 3.6+ compatible)."""

import base64
import json
import os
import shutil
import socket
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

import yaml

from clash_tomcat.app_service import AppService
from clash_tomcat.cli import run_cli_command
from clash_tomcat.config import DEFAULT_SETTINGS, build_runtime_config, get_app_dirs
from clash_tomcat.core_manager import CoreManager
from clash_tomcat.profile_manager import (
    ProfileManager,
    decode_and_validate_clash_yaml,
    parse_subscription_userinfo,
)
from clash_tomcat.site_tester import PRESET_SITES, test_single_site, test_sites
from clash_tomcat.web_server import WebUIServer


SAMPLE_PROFILE_YAML = """
port: 7890
socks-port: 7891
proxies:
  - name: "HK-01"
    type: ss
    server: 1.2.3.4
    port: 443
    cipher: aes-256-gcm
    password: secret
proxy-groups:
  - name: "PROXY"
    type: select
    proxies:
      - HK-01
      - DIRECT
rules:
  - MATCH,PROXY
"""


class FakeHttpResponse(object):
    def __init__(self, body_bytes, headers):
        self._body = body_bytes
        self.headers = headers

    def read(self):
        return self._body


class TestConfigBuilder(unittest.TestCase):
    def test_empty_profile_generates_valid_mihomo_config(self):
        s = dict(DEFAULT_SETTINGS)
        s["mode"] = "global"
        s["mixed_port"] = 7899
        cfg, yaml_text = build_runtime_config("", s)
        self.assertEqual(cfg["mode"], "global")
        self.assertEqual(cfg["mixed-port"], 7899)
        self.assertIn("MATCH,DIRECT", cfg["rules"])
        self.assertIsInstance(yaml.safe_load(yaml_text), dict)

    def test_tun_injects_dns_and_strips_legacy_ports(self):
        s = dict(DEFAULT_SETTINGS)
        s["tun_enable"] = True
        s["tun_stack"] = "gvisor"
        s["dns_fake_ip"] = True
        cfg, _ = build_runtime_config(SAMPLE_PROFILE_YAML, s)
        self.assertNotIn("port", cfg)
        self.assertNotIn("socks-port", cfg)
        self.assertTrue(cfg["tun"]["enable"])
        self.assertEqual(cfg["tun"]["stack"], "gvisor")
        self.assertTrue(cfg["dns"]["enable"])
        self.assertEqual(cfg["dns"]["enhanced-mode"], "fake-ip")


class TestProfiles(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="cvu-test-")
        os.environ["CLASH_TOMCAT_HOME"] = self.tmpdir
        self.dirs = get_app_dirs()
        self.pm = ProfileManager(self.dirs)

    def tearDown(self):
        os.environ.pop("CLASH_TOMCAT_HOME", None)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_userinfo_parsing(self):
        hdr = "upload=1048576; download=2097152; total=10737418240; expire=1800000000"
        info = parse_subscription_userinfo(hdr)
        self.assertEqual(info["upload"], 1048576)
        self.assertEqual(info["download"], 2097152)
        self.assertEqual(info["total"], 10737418240)
        self.assertEqual(info["expire"], 1800000000)

    def test_base64_clash_yaml_decoding(self):
        encoded = base64.b64encode(SAMPLE_PROFILE_YAML.encode("utf-8")).decode("ascii")
        decoded = decode_and_validate_clash_yaml(encoded)
        parsed = yaml.safe_load(decoded)
        self.assertEqual(parsed["proxies"][0]["name"], "HK-01")

    def test_invalid_yaml_rejected(self):
        with self.assertRaises(ValueError):
            decode_and_validate_clash_yaml("hello: world")

    def test_import_local_edit_and_delete(self):
        entry = self.pm.import_local("TestLocal", SAMPLE_PROFILE_YAML)
        self.assertEqual(entry["name"], "TestLocal")
        self.assertEqual(entry["node_count"], 1)
        self.pm.update_meta(entry["id"], name="Renamed")
        self.assertEqual(self.pm.get_profile(entry["id"])["name"], "Renamed")
        self.assertTrue(self.pm.delete_profile(entry["id"]))
        self.assertIsNone(self.pm.get_profile(entry["id"]))

    def test_import_from_url_mocked(self):
        fake_resp = FakeHttpResponse(
            SAMPLE_PROFILE_YAML.encode("utf-8"),
            {
                "Content-Disposition": "attachment; filename*=UTF-8''MyAirport.yaml",
                "Subscription-Userinfo": "upload=10; download=20; total=100; expire=1900000000",
                "Profile-Update-Interval": "12",
            },
        )
        with patch("urllib.request.OpenerDirector.open", return_value=fake_resp):
            entry = self.pm.import_from_url("https://example.com/sub?token=abc")
        self.assertEqual(entry["name"], "MyAirport.yaml")
        self.assertEqual(entry["update_interval"], 12)
        self.assertEqual(entry["userinfo"]["total"], 100)

    def test_import_from_url_doh_fallback_on_gaierror(self):
        dns_err = urllib.error.URLError(socket.gaierror(-3, "Temporary failure in name resolution"))
        with patch("urllib.request.OpenerDirector.open", side_effect=dns_err):
            with patch.object(self.pm, "_resolve_host_via_doh", return_value="120.24.248.112") as mock_doh:
                with patch.object(
                    self.pm,
                    "_fetch_via_resolved_ip",
                    return_value=(SAMPLE_PROFILE_YAML, {"subscription-userinfo": "upload=1; download=2; total=10"}),
                ) as mock_fetch:
                    entry = self.pm.import_from_url("https://example.com/sub", name="DoHFallback")
        mock_doh.assert_called_once_with("example.com")
        mock_fetch.assert_called_once_with("https://example.com/sub", "120.24.248.112")
        self.assertEqual(entry["name"], "DoHFallback")
        self.assertEqual(entry["userinfo"]["total"], 10)


class TestCoreManager(unittest.TestCase):
    def test_asset_selection_across_architectures(self):
        cm = CoreManager()
        assets = [
            "mihomo-linux-amd64-v3-v1.19.34.gz",
            "mihomo-linux-amd64-compatible-v1.19.34.gz",
            "mihomo-linux-arm64-v1.19.34.gz",
            "mihomo-linux-armv7-v1.19.34.gz",
        ]
        self.assertEqual(cm.select_asset_name(assets, "amd64"), "mihomo-linux-amd64-compatible-v1.19.34.gz")
        self.assertEqual(cm.select_asset_name(assets, "arm64"), "mihomo-linux-arm64-v1.19.34.gz")
        self.assertEqual(cm.select_asset_name(assets, "armv7"), "mihomo-linux-armv7-v1.19.34.gz")


class TestWebUIServer(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="cvu-web-")
        os.environ["CLASH_TOMCAT_HOME"] = self.tmpdir
        self.dirs = get_app_dirs()
        self.service = AppService(dirs=self.dirs)
        self.server = WebUIServer(self.service, host="127.0.0.1", port=0)
        self.url = self.server.start()

    def tearDown(self):
        self.server.stop()
        self.service.stop()
        os.environ.pop("CLASH_TOMCAT_HOME", None)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _get(self, path):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        resp = opener.open(self.url + path, timeout=5)
        return resp.status, resp.read().decode("utf-8")

    def _post(self, path, payload):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(
            self.url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        resp = opener.open(req, timeout=5)
        return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_web_ui_and_api_roundtrip(self):
        code, html = self._get("/")
        self.assertEqual(code, 200)
        self.assertIn("Clash Tomcat", html)

        _, raw_state = self._get("/api/state")
        st = json.loads(raw_state)
        self.assertEqual(st["settings"]["mode"], "rule")

        _, res = self._post("/api/mode", {"mode": "global"})
        self.assertTrue(res["ok"])
        self.assertEqual(self.service.settings["mode"], "global")

        _, imp = self._post("/api/profiles/import-local", {
            "name": "LocalTest",
            "yaml": SAMPLE_PROFILE_YAML,
        })
        self.assertTrue(imp["ok"])
        self.assertEqual(self.service.settings["active_profile_id"], imp["profile"]["id"])

        _, presets_raw = self._get("/api/site-test/presets")
        presets = json.loads(presets_raw)
        preset_ids = [p["id"] for p in presets["presets"]]
        for expected in ("google", "youtube", "apple", "twitter", "microsoft"):
            self.assertIn(expected, preset_ids)


class TestSiteTester(unittest.TestCase):
    def test_presets_include_popular_sites(self):
        ids = {s["id"] for s in PRESET_SITES}
        self.assertTrue({"google", "youtube", "apple", "twitter", "microsoft"}.issubset(ids))

    def test_single_and_batch_site_test_mocked(self):
        class FakeResp(object):
            status = 204
            def read(self, _n=-1):
                return b""

        with patch("urllib.request.OpenerDirector.open", return_value=FakeResp()):
            res = test_single_site("https://www.google.com/generate_204", site_id="google", name="Google")
            self.assertTrue(res["ok"])
            self.assertEqual(res["status_code"], 204)

            batch = test_sites(
                [{"id": "google", "name": "Google", "url": "https://www.google.com/generate_204"}],
                proxy_port=7897,
            )
            self.assertEqual(len(batch), 1)
            self.assertTrue(batch[0]["ok"])


class TestHeadlessCli(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="cvu-cli-")
        os.environ["CLASH_TOMCAT_HOME"] = self.tmpdir
        self.dirs = get_app_dirs()

    def tearDown(self):
        os.environ.pop("CLASH_TOMCAT_HOME", None)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_cli_offline_mode_sub_proxy_and_live_server(self):
        # Offline mode switch & status
        self.assertEqual(run_cli_command(["mode", "global"], dirs=self.dirs), 0)
        self.assertEqual(run_cli_command(["mode"], dirs=self.dirs), 0)
        self.assertEqual(run_cli_command(["status"], dirs=self.dirs), 0)

        # Live server roundtrip via CLI
        service = AppService(dirs=self.dirs)
        server = WebUIServer(service, host="127.0.0.1", port=0)
        url = server.start()
        port = server.port
        try:
            self.assertEqual(run_cli_command(["--port", str(port), "mode", "rule"], dirs=self.dirs), 0)
            self.assertEqual(service.settings["mode"], "rule")
            self.assertEqual(run_cli_command(["--port", str(port), "status"], dirs=self.dirs), 0)

            fake_resp = FakeHttpResponse(SAMPLE_PROFILE_YAML.encode("utf-8"), {})
            with patch("urllib.request.OpenerDirector.open", return_value=fake_resp):
                rc = run_cli_command(
                    ["--port", str(port), "sub", "add", "https://example.com/sub", "--name", "CliSub"],
                    dirs=self.dirs,
                )
            self.assertEqual(rc, 0)
            self.assertEqual(run_cli_command(["--port", str(port), "sub", "list"], dirs=self.dirs), 0)
            self.assertEqual(run_cli_command(["--port", str(port), "sub", "use", "CliSub"], dirs=self.dirs), 0)
        finally:
            server.stop()
            service.stop()


if __name__ == "__main__":
    unittest.main()
