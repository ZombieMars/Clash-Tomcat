"""Unit and integration tests for Clash Tomcat (Python 3.6+ compatible)."""

import base64
import io
import json
import os
import re
import shutil
import socket
import tempfile
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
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
        os.environ["CLASH_TOMCAT_BASHRC"] = os.path.join(self.tmpdir, ".bashrc")
        self.dirs = get_app_dirs()

    def tearDown(self):
        os.environ.pop("CLASH_TOMCAT_HOME", None)
        os.environ.pop("CLASH_TOMCAT_BASHRC", None)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_cli_offline_mode_sub_proxy_and_live_server(self):
        # Offline mode switch & status (isolated unused port so host daemon on 19098 isn't hit)
        with patch("clash_tomcat.cli.DaemonClient.is_alive", return_value=False):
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

    def test_help_subcommand_detailed_and_main_help_concise(self):
        buf_detail = io.StringIO()
        with redirect_stdout(buf_detail):
            rc = run_cli_command(["help"], dirs=self.dirs)
        self.assertEqual(rc, 0)
        detail_out = buf_detail.getvalue()
        self.assertIn("clash-tomcat cli", detail_out)
        self.assertIn("clash-tomcat sub add", detail_out)
        self.assertIn("clash-tomcat node select", detail_out)

        from clash_tomcat.main import parse_args
        buf_brief = io.StringIO()
        with redirect_stdout(buf_brief):
            with self.assertRaises(SystemExit) as ctx:
                parse_args(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        brief_out = buf_brief.getvalue()
        self.assertIn("clash-tomcat cli", brief_out)
        self.assertIn("clash-tomcat help", brief_out)
        self.assertNotIn("node {list,select,test}", brief_out)

    def test_cli_wizard_step_back_and_single_item_edit(self):
        service = AppService(dirs=self.dirs)
        server = WebUIServer(service, host="127.0.0.1", port=0)
        server.start()
        port = server.port
        try:
            fake_proxies = {
                "PROXY": {"name": "PROXY", "type": "Selector", "now": "HK-01", "all": ["HK-01", "JP-02"]},
                "HK-01": {"name": "HK-01", "type": "Shadowsocks", "history": [{"delay": 42}]},
                "JP-02": {"name": "JP-02", "type": "Shadowsocks", "history": [{"delay": 88}]},
            }
            fake_sub_resp = FakeHttpResponse(SAMPLE_PROFILE_YAML.encode("utf-8"), {})

            selected_calls = []

            def fake_get(daemon_self, path, timeout=8.0):
                if path == "/api/proxies":
                    return {"proxies": fake_proxies}
                if path == "/api/state":
                    return {
                        "settings": service.settings,
                        "core": {"running": True, "version": "test", "arch": "amd64"},
                        "active_profile": service.profiles.get_profile(service.settings.get("active_profile_id", "")),
                    }
                if path == "/api/profiles":
                    return {
                        "profiles": service.profiles.list_profiles(),
                        "active_profile_id": service.settings.get("active_profile_id", ""),
                    }
                raise AssertionError("Unexpected GET: " + path)

            def fake_post(daemon_self, path, body=None, timeout=25.0):
                if path == "/api/profiles/import-url":
                    with patch("urllib.request.OpenerDirector.open", return_value=fake_sub_resp):
                        prof = service.profiles.import_from_url(body["url"], name=body.get("name", ""))
                    return {"ok": True, "profile": prof}
                if path == "/api/profiles/activate":
                    service.settings["active_profile_id"] = body["id"]
                    return {"ok": True}
                if path == "/api/mode":
                    service.settings["mode"] = body["mode"]
                    return {"ok": True}
                if path == "/api/proxies/select":
                    selected_calls.append((body["group"], body["name"]))
                    fake_proxies[body["group"]]["now"] = body["name"]
                    return {"ok": True}
                if path == "/api/system-proxy":
                    service.settings["system_proxy"] = bool(body["enabled"])
                    return {"ok": True}
                if path == "/api/tun":
                    service.settings["tun_enable"] = bool(body["enabled"])
                    return {"ok": True, "message": "ok"}
                if path == "/api/settings":
                    for k, v in (body or {}).items():
                        if k in service.settings:
                            service.settings[k] = v
                    return service.settings
                raise AssertionError("Unexpected POST: " + path)

            # 1 -> wizard:
            #   Step 1: paste URL, name "WizardSub"
            #   Step 2: choose "2" (global)
            #   Step 3: "b" -> go back to Step 2!
            #   Step 2: choose "1" (rule)
            #   Step 3: choose node "2" (JP-02)
            #   Step 4: system proxy "1" (on)
            #   Step 5: terminal proxy "1" (on + ~/.bashrc)
            #   Step 6: TUN "2" (off)
            #   Step 7: "3" -> return to CLI main menu
            # In main menu:
            #   "3" (single item: mode) -> "2" (global) -> returns to main menu
            #   "0" -> exit CLI
            inputs = [
                "1",
                "https://example.com/sub",
                "WizardSub",
                "2",
                "b",
                "1",
                "2",
                "1",
                "1",
                "2",
                "3",
                "3",
                "2",
                "0",
            ]
            out_buf = io.StringIO()
            with patch("clash_tomcat.cli.DaemonClient.is_alive", return_value=True), \
                 patch("clash_tomcat.cli.DaemonClient.get", new=fake_get), \
                 patch("clash_tomcat.cli.DaemonClient.post", new=fake_post), \
                 patch("builtins.input", side_effect=inputs):
                with redirect_stdout(out_buf):
                    rc = run_cli_command(["--port", str(port), "cli"], dirs=self.dirs)

            self.assertEqual(rc, 0)
            self.assertEqual(selected_calls, [("PROXY", "JP-02")])
            self.assertTrue(service.settings["system_proxy"])
            self.assertTrue(service.settings["terminal_proxy"])
            self.assertFalse(service.settings["tun_enable"])
            self.assertEqual(service.settings["mode"], "global")
            with open(os.environ["CLASH_TOMCAT_BASHRC"], "r", encoding="utf-8") as bf:
                self.assertIn("proxy.env", bf.read())
            rendered = re.sub(r" +", " ", re.sub(r"\x1b\[[0-9;]*m", "", out_buf.getvalue()))
            self.assertIn("[步骤 1/7]", rendered)
            self.assertIn("[步骤 4/7] 系统代理设置", rendered)
            self.assertIn("[步骤 5/7] 终端代理设置", rendered)
            self.assertIn("[步骤 7/7] 启动 VPN 并确认状态", rendered)
            self.assertIn("[单独设置] 选择代理模式", rendered)
        finally:
            server.stop()
            service.stop()

    def test_proxy_env_prints_vpn_status_when_sourced(self):
        from clash_tomcat.system_proxy import write_proxy_env_file

        env_path = write_proxy_env_file(True, port=7897, dirs=self.dirs)
        with open(env_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("export http_proxy=http://127.0.0.1:7897", content)
        self.assertIn("[Clash Tomcat]", content)
        self.assertIn("[终端代理]", content)
        self.assertIn("git clone / pip / curl", content)

        # On Linux/Ubuntu with bash, verify sourcing proxy.env prints live 2-line status in both running and stopped states
        bash_bin = shutil.which("bash")
        if bash_bin and os.name != "nt":
            service = AppService(dirs=self.dirs)
            server = WebUIServer(service, host="127.0.0.1", port=0)
            url = server.start()
            try:
                with open(os.path.join(self.dirs["base"], "daemon.json"), "w", encoding="utf-8") as df:
                    json.dump({"pid": os.getpid(), "url": url}, df)
                cmd = (
                    'NO_COLOR=1 CLASH_TOMCAT_HOME="%s" CLASH_TOMCAT_ENV_SHOW=1 bash -c \'source "%s" && echo "HTTP=$http_proxy"\''
                    % (self.dirs["base"], env_path)
                )
                import subprocess
                proc = subprocess.Popen([bash_bin, "-c", cmd], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                out_b, err_b = proc.communicate(timeout=5)
                out = out_b.decode("utf-8", errors="replace")
                self.assertEqual(proc.returncode, 0, err_b.decode("utf-8", errors="replace"))
                self.assertIn("[Clash Tomcat] VPN:", out)
                self.assertIn("[终端代理]", out)
                self.assertIn("git clone / pip / curl", out)
                self.assertIn("HTTP=http://127.0.0.1:7897", out)
            finally:
                server.stop()
                service.stop()

            env_off = write_proxy_env_file(False, port=7897, dirs=self.dirs)
            cmd_off = (
                'NO_COLOR=1 CLASH_TOMCAT_HOME="%s" CLASH_TOMCAT_ENV_SHOW=1 bash -c \'source "%s" && echo "HTTP=${http_proxy:-UNSET}"\''
                % (self.dirs["base"], env_off)
            )
            import subprocess
            proc2 = subprocess.Popen([bash_bin, "-c", cmd_off], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            out2_b, _ = proc2.communicate(timeout=5)
            out2 = out2_b.decode("utf-8", errors="replace")
            self.assertEqual(proc2.returncode, 0)
            self.assertIn("[Clash Tomcat] VPN: 未启动", out2)
            self.assertIn("[终端代理] 未启用", out2)
            self.assertIn("HTTP=UNSET", out2)


if __name__ == "__main__":
    unittest.main()
