#!/usr/bin/env python3
# ARMOR-DEVOPS - tests of scripts/armor_admin_agent.py: what it refuses, what it does to the files and what it asks of systemctl and the identity script.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
# Nothing real is touched: a temporary prefix, a stand-in systemctl and a stand-in identity script. Needs a system with Unix sockets (Linux, macOS, WSL).
from __future__ import annotations

from typing import Any

import contextlib
import http.client
import importlib.util
import io
import json
import os
import socket
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
TOKEN = "t" * 32


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str) -> None:
        super().__init__("localhost")
        self._path = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self._path)


class AgentTest(unittest.TestCase):
    agent: Any
    calls: Any
    prefix: Any
    sock: Any
    tmp: Any
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.prefix = root / "armor"
        (cls.prefix / "etc/mosquitto").mkdir(parents=True)
        (cls.prefix / "etc/armor.env").write_text("ARMOR_STUDIO_PASSWORD=secret-one\nARMOR_PORT=18080\n", encoding="utf-8")
        (cls.prefix / "etc/mosquitto/acl").write_text(
            "user armor-server\ntopic write armor/server/alert\ntopic read armor/node/+/telemetry\n\n"
            "user field-node-north-1\ntopic write armor/node/north-1/telemetry\ntopic read armor/node/north-1/command\n", encoding="utf-8")
        cls.calls = root / "systemctl.log"
        systemctl = root / "systemctl"
        systemctl.write_text(
            f"#!/bin/sh\necho \"$@\" >> '{cls.calls}'\n"
            "case \"$1\" in show) echo LoadState=loaded; echo ActiveState=active; echo SubState=running; echo UnitFileState=enabled; echo MainPID=42; echo ActiveEnterTimestamp=today;; esac\n"
            "exit 0\n", encoding="utf-8")
        systemctl.chmod(0o755)
        identity = root / "identity.sh"
        identity.write_text(
            f"#!/bin/bash\necho \"$@\" >> '{root}/identity.log'\n"
            "case \"$1\" in\n"
            "  rotate) if [ \"$3\" = ghost ]; then echo 'field-node-ghost does not exist' >&2; exit 1; fi; echo \"user: field-node-$3\"; echo 'password: pw456';;\n"
            "  add) if [ \"$3\" = taken ]; then echo 'field-node-taken already exists' >&2; exit 1; fi; echo \"user: field-node-$3\"; echo 'password: pw123';;\n"
            "  remove) echo removed;;\n"
            "  battery-write) if [ \"$2\" = ghost ]; then echo \"solar-node-ghost does not exist (add solar-node ghost first)\" >&2; exit 1; fi; echo \"solar-node-$2 now has: $3\";;\n"
            "  alarm-state-relay) echo \"armor-server now has: $2\";;\n"
            "esac\n", encoding="utf-8")
        os.environ.update(ARMOR_PREFIX=str(cls.prefix), ARMOR_SYSTEMCTL=str(systemctl), ARMOR_MQTT_IDENTITY=str(identity),
                          ARMOR_ADMIN_EXTRA_SERVICES="extra=armor-extra,bad key=x")
        spec = importlib.util.spec_from_file_location("armor_admin_agent", HERE / "armor_admin_agent.py")
        assert spec and spec.loader
        cls.agent = importlib.util.module_from_spec(spec)
        sys.modules["armor_admin_agent"] = cls.agent
        spec.loader.exec_module(cls.agent)
        cls.sock = str(root / "agent.sock")
        threading.Thread(target=cls.agent.serve, args=(cls.sock, TOKEN, None), daemon=True).start()
        for _ in range(100):
            if Path(cls.sock).exists():
                break
            threading.Event().wait(0.05)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def call(self, method: str, path: str, body: object | None = None, token: str | None = TOKEN, extra: dict[str, str] | None = None) -> tuple[int, dict]:
        connection = UnixConnection(self.sock)
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["X-Armor-Admin-Token"] = token
        headers.update(extra or {})
        connection.request(method, path, json.dumps(body) if body is not None else None, headers)
        response = connection.getresponse()
        data = json.loads(response.read().decode("utf-8"))
        connection.close()
        return response.status, data

    def test_refuses_without_the_token(self) -> None:
        self.assertEqual(self.call("GET", "/v1/services", token=None)[0], 401)
        self.assertEqual(self.call("GET", "/v1/services", token="x" * 32)[0], 401)
        connection = UnixConnection(self.sock)
        connection.putrequest("PUT", "/v1/files/server.env")
        connection.putheader("Content-Length", "2")
        connection.endheaders()
        threading.Event().wait(0.3)   # the refusal is decided before the body arrives: sending it must not fail
        connection.send(b"{}")
        self.assertEqual(connection.getresponse().status, 401)
        connection.close()

    def test_lists_the_services_and_knows_the_extra_one_only_when_its_name_is_valid(self) -> None:
        status, data = self.call("GET", "/v1/services")
        self.assertEqual(status, 200)
        self.assertEqual([item["id"] for item in data["services"]], ["server", "studio", "mosquitto", "network", "ai", "voice", "backup", "extra"])
        self.assertTrue(all(item["active"] == "active" and item["installed"] for item in data["services"]))

    def test_a_service_can_be_paused_and_resumed_but_not_the_console_itself(self) -> None:
        self.assertEqual(self.call("POST", "/v1/services/mosquitto/pause")[0], 200)
        self.assertEqual(self.call("POST", "/v1/services/mosquitto/resume")[0], 200)
        log = self.calls.read_text(encoding="utf-8")
        self.assertIn("kill --signal=SIGSTOP --kill-whom=main armor-mosquitto", log)
        self.assertIn("kill --signal=SIGCONT --kill-whom=main armor-mosquitto", log)
        for service_id in ("server", "studio"):          # a paused console could not be used to resume itself
            self.assertEqual(self.call("POST", f"/v1/services/{service_id}/pause")[1], {"error": "cannot_pause"})
        status, data = self.call("GET", "/v1/services")
        self.assertTrue(all(item["paused"] is False for item in data["services"]))

    def test_service_actions_go_to_systemctl_and_only_the_allowed_ones(self) -> None:
        self.assertEqual(self.call("POST", "/v1/services/mosquitto/restart")[0], 200)
        self.assertEqual(self.call("POST", "/v1/services/server/restart")[0], 200)
        log = self.calls.read_text(encoding="utf-8")
        self.assertIn("restart armor-mosquitto", log)
        self.assertIn("--no-block restart armor-server", log)        # the server cannot wait for its own restart
        self.assertEqual(self.call("POST", "/v1/services/mosquitto/format")[1], {"error": "unknown_action"})
        self.assertEqual(self.call("POST", "/v1/services/sshd/stop")[1], {"error": "unknown_service"})
        self.assertEqual(self.call("POST", "/v1/services/../stop")[0], 404)

    def test_reads_and_writes_a_file_with_a_copy_and_the_same_mode(self) -> None:
        env = self.prefix / "etc/armor.env"
        env.chmod(0o640)
        for earlier in env.parent.glob("armor.env.bak-*"):      # the copies other tests left in the shared folder are not this test's
            earlier.unlink()
        status, data = self.call("GET", "/v1/files/server.env")
        self.assertEqual((status, data["exists"], data["format"]), (200, True, "env"))
        self.assertIn("ARMOR_PORT=18080", data["content"])
        status, _ = self.call("PUT", "/v1/files/server.env", {"content": "ARMOR_PORT=19090\n", "expect_mtime": data["mtime"]})
        self.assertEqual(status, 200)
        self.assertEqual(env.read_text(encoding="utf-8"), "ARMOR_PORT=19090\n")
        self.assertEqual(stat.S_IMODE(env.stat().st_mode), 0o640)
        self.assertEqual(len(list(env.parent.glob("armor.env.bak-*"))), 1)
        self.assertEqual(self.call("PUT", "/v1/files/server.env", {"content": "ARMOR_PORT=1\n", "expect_mtime": data["mtime"] - 100})[1], {"error": "file_changed"})

    def test_checks_the_format_and_never_takes_a_path_from_the_request(self) -> None:
        self.assertEqual(self.call("PUT", "/v1/files/server.env", {"content": "not an env line\n"})[1], {"error": "invalid_line:1"})
        self.assertEqual(self.call("PUT", "/v1/files/mosquitto.acl", {"content": "rm -rf /\n"})[1], {"error": "invalid_line:1"})
        self.assertEqual(self.call("PUT", "/v1/files/server.env", {"content": "A=1\x00\n"})[1], {"error": "invalid_content"})
        self.assertEqual(self.call("PUT", "/v1/files/server.env", {"content": "A=" + "x" * 70000})[0], 413)
        self.assertEqual(self.call("GET", "/v1/files/..%2Fetc%2Fpasswd")[1], {"error": "unknown_file"})
        self.assertEqual(self.call("PUT", "/v1/files/reach.txt", {"content": "http://203.0.113.7:2601=http://203.0.113.7:2600\n"})[0], 200)
        self.assertEqual(self.call("PUT", "/v1/files/reach.txt", {"content": "javascript:alert(1)\n"})[1], {"error": "invalid_line:1"})
        self.assertEqual(self.call("GET", "/v1/files/passwd")[1], {"error": "unknown_file"})   # the hashed passwords are never offered

    def test_a_file_that_does_not_exist_yet_can_be_created_and_the_service_restarted(self) -> None:
        status, data = self.call("GET", "/v1/files/mqtt.env")
        self.assertEqual((status, data["exists"]), (200, False))
        status, saved = self.call("PUT", "/v1/files/mqtt.env", {"content": "ARMOR_MQTT_URL=mqtt://127.0.0.1:18883\n", "restart": True})
        self.assertEqual((status, saved["restarted"]), (200, ["server"]))
        self.assertTrue((self.prefix / "etc/armor.mqtt.env").is_file())

    def test_lists_the_broker_accounts_with_their_role_and_what_each_may_do(self) -> None:
        status, data = self.call("GET", "/v1/mqtt/accounts")
        self.assertEqual(status, 200)
        by_user = {item["user"]: item for item in data["accounts"]}
        self.assertFalse(by_user["armor-server"]["manageable"])
        node = by_user["field-node-north-1"]
        self.assertEqual((node["role"], node["name"], node["manageable"]), ("field-node", "north-1", True))
        self.assertIn("topic read armor/node/north-1/command", node["topics"])

    def test_adds_and_removes_an_account_through_the_identity_script_only(self) -> None:
        status, data = self.call("POST", "/v1/mqtt/accounts", {"role": "node", "name": "south-2"})
        self.assertEqual((status, data), (200, {"ok": True, "user": "field-node-south-2", "password": "pw123"}))
        self.assertEqual(self.call("POST", "/v1/mqtt/accounts", {"role": "node", "name": "taken"})[0], 409)
        self.assertEqual(self.call("POST", "/v1/mqtt/accounts", {"role": "root", "name": "x"})[1], {"error": "unknown_role"})
        self.assertEqual(self.call("POST", "/v1/mqtt/accounts", {"role": "node", "name": "Bad Name"})[1], {"error": "invalid_name"})
        self.assertEqual(self.call("DELETE", "/v1/mqtt/accounts/field-node-south-2")[0], 200)
        self.assertEqual(self.call("DELETE", "/v1/mqtt/accounts/armor-server")[1], {"error": "invalid_user"})   # the server's own identity cannot be removed from here
        log = (Path(self.tmp.name) / "identity.log").read_text(encoding="utf-8")
        self.assertIn("add node south-2", log)
        self.assertIn("remove field-node-south-2", log)
        self.assertNotIn("armor-server", log)

    def test_the_account_of_a_screen_node_can_be_made_and_removed(self) -> None:
        self.assertEqual(self.call("POST", "/v1/mqtt/accounts", {"role": "hmi-node", "name": "hall-1"})[0], 200)
        self.assertEqual(self.call("DELETE", "/v1/mqtt/accounts/hmi-node-hall-1")[0], 200)

    def test_a_broker_kept_in_the_dynamic_security_plugin_is_not_edited_through_its_old_files(self) -> None:
        marker = self.prefix / "etc/mosquitto/dynamic-security.json"
        self.assertEqual(self.call("GET", "/v1/status")[1]["broker_auth"], "acl")
        marker.write_text("{}", encoding="utf-8")
        self.addCleanup(lambda: marker.unlink(missing_ok=True))
        acl = self.prefix / "etc/mosquitto/acl"
        before = acl.read_text(encoding="utf-8")
        self.assertEqual(self.call("GET", "/v1/status")[1]["broker_auth"], "dynsec")
        for method, path, body in (("POST", "/v1/mqtt/accounts", {"role": "node", "name": "west-3"}), ("DELETE", "/v1/mqtt/accounts/field-node-north-1", None),
                                   ("PUT", "/v1/files/mosquitto.acl", {"content": "user x\n"})):
            self.assertEqual(self.call(method, path, body), (409, {"error": "broker_uses_dynsec"}), path)
        with self.assertRaises(self.agent.Refused) as caught:                    # the switches ask for a code first, so the function itself is asked
            self.agent.set_relay("alarm-state-relay", "", "on")
        self.assertEqual((caught.exception.status, caught.exception.code), (409, "broker_uses_dynsec"))
        self.assertEqual(acl.read_text(encoding="utf-8"), before)

    def test_an_account_that_exists_gets_a_new_password_in_one_step_through_the_script(self) -> None:
        status, data = self.call("POST", "/v1/mqtt/accounts", {"role": "node", "name": "taken", "rotate": True})
        self.assertEqual((status, data), (200, {"ok": True, "user": "field-node-taken", "password": "pw456"}))
        self.assertEqual(self.call("POST", "/v1/mqtt/accounts", {"role": "node", "name": "ghost", "rotate": True})[0], 502)       # an identity that was never made is not made by a rotation
        self.assertEqual(self.call("POST", "/v1/mqtt/accounts", {"role": "node", "name": "taken", "rotate": "yes"})[0], 409)     # only a real true asks for it
        self.assertEqual(self.call("POST", "/v1/mqtt/accounts", {"role": "root", "name": "x", "rotate": True})[1], {"error": "unknown_role"})
        log = (Path(self.tmp.name) / "identity.log").read_text(encoding="utf-8")
        self.assertIn("rotate node taken", log)
        self.assertNotIn("remove field-node-taken", log)

    def raw(self, method: str, path: str, headers: dict[str, str], body: bytes = b"") -> tuple[int, dict]:
        connection = UnixConnection(self.sock)
        connection.putrequest(method, path)
        for key, value in headers.items():
            connection.putheader(key, value)
        connection.endheaders(body)
        response = connection.getresponse()
        data = json.loads(response.read().decode("utf-8"))
        connection.close()
        return response.status, data

    def test_the_request_body_is_checked_before_anything_is_done(self) -> None:
        token = {"X-Armor-Admin-Token": TOKEN}
        self.assertEqual(self.raw("PUT", "/v1/files/server.env", {**token, "Content-Length": "-5"}), (400, {"error": "bad_length"}))
        self.assertEqual(self.raw("PUT", "/v1/files/server.env", {**token, "Content-Length": "abc"}), (400, {"error": "bad_length"}))
        self.assertEqual(self.raw("PUT", "/v1/files/server.env", {**token, "Content-Length": str(10 * 1024 * 1024)}), (413, {"error": "body_too_large"}))
        self.assertEqual(self.raw("PUT", "/v1/files/server.env", {**token, "Content-Length": "5"}, b"{nope"), (400, {"error": "invalid_json"}))
        self.assertEqual(self.raw("PUT", "/v1/files/server.env", {**token, "Content-Length": "2"}, b"[]"), (400, {"error": "invalid_json"}))
        self.assertEqual(self.call("PUT", "/v1/files/server.env", {"content": 5})[1], {"error": "invalid_content"})
        self.assertEqual(self.call("PUT", "/v1/files/server.env", {})[1], {"error": "invalid_content"})

    def test_a_token_that_is_nearly_right_or_in_another_case_is_refused(self) -> None:
        for token in (TOKEN[:-1], TOKEN + "t", TOKEN.upper(), ""):
            self.assertEqual(self.call("GET", "/v1/services", token=token)[0], 401, repr(token))

    def test_unknown_routes_and_methods_are_not_found_only_with_the_token(self) -> None:
        self.assertEqual(self.call("GET", "/v2/services", token=None)[0], 401)          # nothing is learned without the token
        for method, path in (("GET", "/v2/services"), ("GET", "/services"), ("GET", "/v1/nothing"), ("DELETE", "/v1/services"), ("POST", "/v1/files/server.env"), ("GET", "/v1/mqtt/accounts/x")):
            self.assertEqual(self.call(method, path)[1], {"error": "not_found"}, (method, path))

    def test_the_list_of_files_never_carries_their_contents(self) -> None:
        status, data = self.call("GET", "/v1/files")
        self.assertEqual(status, 200)
        self.assertEqual([item["id"] for item in data["files"]], ["server.env", "mqtt.env", "network.env", "reach.txt", "mosquitto.conf", "mosquitto.acl"])
        self.assertTrue(all("content" not in item for item in data["files"]))
        self.assertNotIn("secret-one", json.dumps(data))

    def test_an_unknown_file_is_not_found_and_a_stamp_that_is_not_a_number_is_a_change(self) -> None:
        self.assertEqual(self.call("PUT", "/v1/files/passwd", {"content": "x=1\n"}), (404, {"error": "unknown_file"}))
        env = self.prefix / "etc/armor.env"
        before = env.read_text(encoding="utf-8")
        connection = UnixConnection(self.sock)
        connection.request("PUT", "/v1/files/server.env", '{"content": "ARMOR_PORT=7\\n", "expect_mtime": NaN}', {"Content-Type": "application/json", "X-Armor-Admin-Token": TOKEN})
        response = connection.getresponse()
        self.assertEqual((response.status, json.loads(response.read())), (409, {"error": "file_changed"}))
        connection.close()
        self.assertEqual(env.read_text(encoding="utf-8"), before)
        env.write_text(before, encoding="utf-8")

    def test_the_copy_of_a_file_is_private_from_its_first_byte(self) -> None:
        old_umask = os.umask(0o000)         # the worst case: a machine whose default would leave the copy open to everybody
        try:
            seen: list[int] = []
            real_chmod = os.chmod
            def spy_chmod(path, mode, *a, **k):  # type: ignore[no-untyped-def]
                if ".bak-" in str(path):
                    seen.append(stat.S_IMODE(os.stat(path).st_mode))
                return real_chmod(path, mode, *a, **k)

            with mock.patch.object(os, "chmod", spy_chmod):
                self.agent.write_file("reach.txt", "http://c.example:1=http://c.example:2\n", None)
            self.assertEqual(seen, [0o600], "the copy was already private when its mode was set")
        finally:
            os.umask(old_umask)

    def test_only_the_newest_copies_of_a_file_are_kept_and_they_are_private(self) -> None:
        path = self.prefix / "etc/armor.reach"
        path.write_text("http://a.example:1=http://a.example:2\n", encoding="utf-8")
        for index in range(8):
            for old in path.parent.glob("armor.reach.bak-*"):
                os.rename(old, old.with_name(old.name.replace("bak-", f"bak-0000{index}-")))   # distinct names without waiting a second
            self.agent.write_file("reach.txt", f"http://b.example:{index + 10}=http://b.example:{index + 20}\n", None)
        copies = sorted(path.parent.glob("armor.reach.bak-*"))
        self.assertEqual(len(copies), self.agent.KEEP_BACKUPS)
        self.assertTrue(all(stat.S_IMODE(copy.stat().st_mode) == 0o600 for copy in copies))
        self.assertFalse(list(path.parent.glob(".armor.reach.*")))                       # no temporary file is left behind

    def test_the_broker_configuration_can_be_given_the_protection_of_the_rules_and_a_closed_list_of_directives(self) -> None:
        current = "listener 1883\nallow_anonymous false\npassword_file /etc/mosquitto/passwd\nacl_file /etc/mosquitto/acl\npersistence true\n"
        check = self.agent.check_broker_conf
        check(current, current)
        check(current.replace("persistence true", "persistence false\nlog_dest stderr"), current)
        for bad, code in (
            (current.replace("allow_anonymous false", "allow_anonymous true"), "anonymous_access_not_allowed"),
            (current + "plugin /tmp/evil.so\n", "directive_not_allowed:plugin"),
            (current + "auth_plugin /tmp/evil.so\n", "directive_not_allowed:auth_plugin"),
            (current + "include_dir /tmp/more\n", "directive_not_allowed:include_dir"),
            (current.replace("acl_file /etc/mosquitto/acl", "acl_file /tmp/open.acl"), "acl_file_cannot_change"),
            (current.replace("password_file /etc/mosquitto/passwd\n", ""), "password_file_cannot_be_removed"),
            (current.replace("acl_file /etc/mosquitto/acl\n", ""), "acl_file_cannot_be_removed"),
        ):
            with self.assertRaises(self.agent.Refused, msg=bad) as caught:
                check(bad, current)
            self.assertEqual((caught.exception.status, caught.exception.code), (422, code))

    def test_with_the_protection_of_the_broker_configuration_on_it_is_a_sensitive_file(self) -> None:
        self.assertFalse(self.agent.is_sensitive_file("mosquitto.conf"), "off by default: as it always was")
        self.agent.Sensitive.conf = True
        try:
            self.assertTrue(self.agent.is_sensitive_file("mosquitto.conf"))
            self.assertTrue(self.agent.sensitive_status()["conf_protected"])
        finally:
            self.agent.Sensitive.conf = False

    def test_every_format_refuses_what_it_does_not_understand(self) -> None:
        check = self.agent.check_content
        for fmt, good, bad in (("env", "A_B=1\n# c\n\n", "1A=2"), ("acl", "user x\ntopic read a/b\npattern read a/%u\n", "allow all"),
                               ("reach", "http://a.example:1=https://b.example:2\n", "http://a.example:1"), ("conf", "listener 1883\nallow_anonymous false\n", "=1")):
            check(fmt, good)
            with self.assertRaises(self.agent.Refused) as caught:
                check(fmt, bad)
            self.assertEqual(caught.exception.status, 422)
        with self.assertRaises(self.agent.Refused) as caught:
            check("env", "A=" + "x" * 1100)
        self.assertEqual(caught.exception.code, "line_too_long:1")
        with self.assertRaises(self.agent.Refused) as caught:
            check("env", "A=1\nB=2\nbad line\n")
        self.assertEqual(caught.exception.code, "invalid_line:3")

    def test_a_failing_systemctl_is_a_bad_gateway_not_a_success(self) -> None:
        failing = Path(self.tmp.name) / "systemctl-fails"
        failing.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        failing.chmod(0o755)
        original = self.agent.SYSTEMCTL
        self.agent.SYSTEMCTL = str(failing)
        try:
            with self.assertRaises(self.agent.Refused) as caught:
                self.agent.service_action("mosquitto", "restart")
        finally:
            self.agent.SYSTEMCTL = original
        self.assertEqual((caught.exception.status, caught.exception.code), (502, "systemctl_failed"))

    def test_a_process_is_paused_only_when_its_state_says_stopped(self) -> None:
        self.assertFalse(self.agent.is_stopped_by_signal(0))
        self.assertFalse(self.agent.is_stopped_by_signal(-4))
        self.assertFalse(self.agent.is_stopped_by_signal(os.getpid()))            # this process is running
        self.assertFalse(self.agent.is_stopped_by_signal(4194000))                # a process that does not exist

    def test_accounts_of_unknown_shape_are_listed_but_not_manageable(self) -> None:
        accounts = self.agent.parse_accounts("user armor-server\ntopic read a\n\nuser bridge-cnc\npattern read x/%u\n\nuser alarm-front-door\n# comment\ntopic write y\n")
        by_user = {item["user"]: item for item in accounts}
        self.assertEqual((by_user["armor-server"]["manageable"], by_user["armor-server"]["role"]), (False, "other"))
        self.assertEqual((by_user["bridge-cnc"]["role"], by_user["bridge-cnc"]["name"], by_user["bridge-cnc"]["topics"]), ("bridge", "cnc", ["pattern read x/%u"]))
        self.assertEqual((by_user["alarm-front-door"]["role"], by_user["alarm-front-door"]["name"]), ("alarm", "front-door"))
        self.assertEqual(self.agent.parse_accounts(""), [])

    def test_an_identity_script_that_fails_is_not_reported_as_success(self) -> None:
        broken = Path(self.tmp.name) / "identity-broken.sh"
        broken.write_text("#!/bin/bash\necho 'boom' >&2\nexit 3\n", encoding="utf-8")
        original = self.agent.IDENTITY_SCRIPT
        self.agent.IDENTITY_SCRIPT = broken
        try:
            with self.assertRaises(self.agent.Refused) as caught:
                self.agent.add_account("node", "north-9")
            self.assertEqual((caught.exception.status, caught.exception.code), (502, "identity_failed"))
            with self.assertRaises(self.agent.Refused) as caught:
                self.agent.remove_account("field-node-north-9")
            self.assertEqual((caught.exception.status, caught.exception.code), (502, "identity_failed"))
        finally:
            self.agent.IDENTITY_SCRIPT = original

    def test_the_agent_does_not_start_without_a_long_enough_token(self) -> None:
        for token in ("", "short", "x" * 23):
            with mock.patch.dict(os.environ, {"ARMOR_ADMIN_TOKEN": token}), mock.patch.object(sys, "argv", ["armor_admin_agent.py", "--socket", str(Path(self.tmp.name) / "never.sock")]):
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(self.agent.main(), 2, token)
            self.assertIn("ARMOR_ADMIN_TOKEN", err.getvalue())
            self.assertFalse((Path(self.tmp.name) / "never.sock").exists())

    def with_sensitive(self, mode: str, token: str = "") -> None:
        self.addCleanup(self.agent.configure_sensitive, "open", "")
        self.assertIsNone(self.agent.configure_sensitive(mode, token, TOKEN))

    def test_by_default_the_broker_rules_and_the_env_files_stay_writable_with_the_admin_token_alone(self) -> None:
        status, data = self.call("GET", "/v1/status")
        self.assertEqual((status, data["sensitive_writes"]["mode"], data["sensitive_writes"]["warning"]), (200, "open", "open"))
        self.assertEqual(self.call("PUT", "/v1/files/server.env", {"content": "ARMOR_PORT=18080\n"})[0], 200)

    def test_with_a_second_secret_the_sensitive_files_and_accounts_need_it_and_the_rest_does_not(self) -> None:
        second = "s" * 32
        self.with_sensitive("second_token", second)
        status, data = self.call("GET", "/v1/status")
        self.assertEqual((data["sensitive_writes"]["mode"], data["sensitive_writes"]["protected"], data["sensitive_writes"]["warning"]), ("second_token", True, ""))
        for file_id, text in (("mosquitto.acl", "user x\n"), ("server.env", "A=1\n"), ("mqtt.env", "A=1\n"), ("network.env", "A=1\n")):
            self.assertEqual(self.call("PUT", f"/v1/files/{file_id}", {"content": text}), (403, {"error": "sensitive_token_required"}), file_id)
            self.assertEqual(self.call("PUT", f"/v1/files/{file_id}", {"content": text}, extra={"X-Armor-Admin-Sensitive-Token": TOKEN})[1], {"error": "sensitive_token_required"})
        self.assertEqual(self.call("POST", "/v1/mqtt/accounts", {"role": "node", "name": "north-2"})[1], {"error": "sensitive_token_required"})
        self.assertEqual(self.call("DELETE", "/v1/mqtt/accounts/field-node-north-1")[1], {"error": "sensitive_token_required"})
        self.assertEqual(self.call("PUT", "/v1/files/server.env", {"content": "ARMOR_PORT=18080\n"}, extra={"X-Armor-Admin-Sensitive-Token": second})[0], 200)
        self.assertEqual(self.call("PUT", "/v1/files/reach.txt", {"content": ""}, extra={"X-Armor-Admin-Sensitive-Token": second})[0], 200)   # the addresses of the console are sensitive too
        self.assertIn("reach.txt", self.call("GET", "/v1/status")[1]["sensitive_writes"]["files"])
        self.assertEqual(self.call("GET", "/v1/files/server.env")[0], 200)                       # reading is not locked

    def test_read_only_refuses_every_sensitive_write_even_with_a_secret(self) -> None:
        self.with_sensitive("read_only")
        self.assertEqual(self.call("PUT", "/v1/files/mosquitto.acl", {"content": "user x\n"}, extra={"X-Armor-Admin-Sensitive-Token": "s" * 32}), (403, {"error": "sensitive_read_only"}))
        self.assertEqual(self.call("POST", "/v1/mqtt/accounts", {"role": "node", "name": "n"})[0], 403)
        self.assertEqual(self.call("GET", "/v1/status")[1]["sensitive_writes"]["mode"], "read_only")

    def test_a_bad_protection_setting_is_never_taken_as_open(self) -> None:
        self.addCleanup(self.agent.configure_sensitive, "open", "")
        self.assertEqual(self.agent.configure_sensitive("nonsense", "", TOKEN), "unknown_mode")
        self.assertEqual(self.agent.configure_sensitive("second_token", "short", TOKEN), "second_token_missing_or_equal")
        self.assertEqual(self.agent.configure_sensitive("second_token", TOKEN, TOKEN), "second_token_missing_or_equal")
        for env in ({"ARMOR_ADMIN_SENSITIVE": "nonsense"}, {"ARMOR_ADMIN_SENSITIVE": "second_token"}):
            with mock.patch.dict(os.environ, {"ARMOR_ADMIN_TOKEN": TOKEN, **env}), mock.patch.object(sys, "argv", ["armor_admin_agent.py", "--socket", str(Path(self.tmp.name) / "never.sock")]):
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(self.agent.main(), 2)
            self.assertIn("ARMOR_ADMIN_SENSITIVE", err.getvalue())

    def test_an_env_file_never_leaves_with_a_secret_and_a_mask_gets_the_value_back(self) -> None:
        path = self.prefix / "etc/armor.network.env"
        original = "ARMOR_STUDIO_PASSWORD=secret-two\nARMOR_PORT=18080\nARMOR_MQTT_URL=mqtt://armor:s3cret@broker:18883\n"
        path.write_text(original, encoding="utf-8")
        status, data = self.call("GET", "/v1/files/network.env")
        self.assertEqual(status, 200)
        self.assertIs(data["masked"], True)
        self.assertNotIn("secret-two", json.dumps(data))
        self.assertNotIn("s3cret", json.dumps(data))
        self.assertIn("ARMOR_STUDIO_PASSWORD=********", data["content"])
        self.assertIn("mqtt://armor:***@broker:18883", data["content"])
        self.assertNotIn("masked", self.call("GET", "/v1/files/mosquitto.acl")[1])            # only the env files are masked
        self.agent.write_file("network.env", data["content"].replace("18080", "19090").replace("@broker", "@other"), None)
        self.assertEqual(path.read_text(encoding="utf-8"), "ARMOR_STUDIO_PASSWORD=secret-two\nARMOR_PORT=19090\nARMOR_MQTT_URL=mqtt://armor:s3cret@other:18883\n")
        with self.assertRaises(self.agent.Refused) as refused:
            self.agent.write_file("network.env", "NEW_TOKEN=********\n", None)
        self.assertEqual(refused.exception.code, "masked_value_without_original:NEW_TOKEN")
        self.assertIn("secret-two", path.read_text(encoding="utf-8"), "a refused save changes nothing")

    def test_the_masking_rules_are_the_shared_ones(self) -> None:
        shared = HERE.parent.parent / "ARMOR-COMMON" / "src" / "armor_common" / "env_masking.json"
        copy = json.loads((HERE / "env_masking.json").read_text(encoding="utf-8"))
        if shared.exists():
            self.assertEqual(copy, json.loads(shared.read_text(encoding="utf-8")), "copy ARMOR-COMMON/src/armor_common/env_masking.json to scripts/env_masking.json")
        self.assertEqual(self.agent.ENV_MASK, copy["mask"])
        self.assertEqual(self.agent.ENV_SECRET_KEY.pattern, copy["secret_key_pattern"])
        for case in copy["mask_vectors"]:
            self.assertEqual(self.agent.mask_env(case["input"]), case["output"], case["name"])
        for case in copy["unmask_vectors"]:
            got = self.agent.unmask_env(case["edited"], case["current"])
            self.assertEqual(got, {"missing": case["missing"]} if "missing" in case else {"content": case["content"]}, case["name"])

    def test_the_patterns_of_an_env_file_take_no_longer_for_a_long_run(self) -> None:
        # a run of spaces that ends where the pattern cannot: read once, not once for each of its characters (which took minutes)
        start = time.monotonic()
        self.assertIsNone(self.agent.ENV_LINE.match("A=" + "\t" * 60000 + "\n\n"))
        for value in ("://!" * 20000, "://" + "a" * 100000, "x://" + "@" * 100000, "A=" + " " * 100000 + "x"):
            self.agent.mask_env(value)
            self.agent.unmask_env(value, value)
        self.assertLess(time.monotonic() - start, 10)

    def test_the_value_and_the_login_of_a_line_are_cut_where_they_were(self) -> None:
        for line, groups in (("A=", ("A", "=", "", "")), ("A=\r", ("A", "=", "", "\r")), ("A = \t x y \r", ("A", " = \t ", "x y ", "\r")), ("A=\r\r", ("A", "=", "\r", "\r")), ("# export A=1", ("A", "=", "1", ""))):
            self.assertEqual(self.agent.ENV_LINE.match(line).groups()[1:], groups, repr(line))
        for bad in ("1A=2", "A B=2", "=2", "plain"):
            self.assertIsNone(self.agent.ENV_LINE.match(bad), bad)
        for value, shown in (("mqtt://u:p@h", "mqtt://u:***@h"), ("a://u:p@q@h b@c", "a://u:***@h b@c"), ("a://t@h,b://u:p@i", "a://***@h,b://u:***@i"), ("a://b://u:p@h", "a://b://u:***@h"), ("a:///u:p@h", "a:///u:***@h"),
                             ("https://h/@me", "https://h/@me"), ("://@h", "://@h"), ("mqtt://h me@x", "mqtt://h me@x"), ("u:p@h", "u:p@h")):
            self.assertEqual(self.agent.hide_login(value), shown, value)

    def test_totp_follows_rfc_6238(self) -> None:
        vector_key = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"                     # "12345678901234567890", the vector_key of the RFC
        self.assertEqual(self.agent.totp_code(vector_key, 59 // 30), "287082")
        self.assertEqual(self.agent.totp_code(vector_key, 1111111109 // 30), "081804")
        self.assertTrue(self.agent.totp_accepts(vector_key, "287082", now=59.0))
        self.agent._totp_last_counter[0] = 0

    def test_wrong_codes_close_the_door_for_a_growing_time(self) -> None:
        env = {"ARMOR_MAINT_TOTP_FAILURES": "2", "ARMOR_MAINT_TOTP_LOCK_S": "30", "ARMOR_MAINT_TOTP_LOCK_MAX_S": "3600", "ARMOR_MAINT_TOTP_FILE": str(Path(self.tmp.name) / "lock.totp")}
        Path(env["ARMOR_MAINT_TOTP_FILE"]).write_text("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ\n", encoding="ascii")
        self.agent._totp_failures.update(count=0, until=0.0)
        self.agent._totp_last_counter[0] = 0
        try:
            with mock.patch.dict(os.environ, env), mock.patch.object(self.agent.time, "time", return_value=59.0):
                with self.assertRaises(self.agent.Refused) as caught:
                    self.agent.require_approval("000000")
                self.assertEqual(caught.exception.code, "totp_invalid")
                with self.assertRaises(self.agent.Refused):
                    self.agent.require_approval("000000")
                self.assertEqual(self.agent.totp_lock_wait(), 31)
                with self.assertRaises(self.agent.Refused) as caught:
                    self.agent.require_approval("287082")   # even the right code waits
                self.assertEqual((caught.exception.status, caught.exception.code), (429, "totp_locked"))
            with mock.patch.dict(os.environ, env), mock.patch.object(self.agent.time, "time", return_value=59.0 + 40):
                self.assertEqual(self.agent.totp_lock_wait(), 0)
        finally:
            self.agent._totp_failures.update(count=0, until=0.0)
            self.agent._totp_last_counter[0] = 0

    def test_the_two_switches_of_the_broker_rules_need_the_authenticator_and_say_what_is_on(self) -> None:
        totp = Path(self.tmp.name) / "maint.totp"
        acl = self.prefix / "etc/mosquitto/acl"
        acl.write_text("user armor-server\ntopic write armor/solar/bat-1/maintenance/command\ntopic write armor/alarm/+/state\n\nuser solar-node-bat-1\n", encoding="utf-8")
        self.agent.configure_sensitive("open", "")
        with mock.patch.dict(os.environ, {"ARMOR_MAINT_TOTP_FILE": str(totp)}):
            status, data = self.call("GET", "/v1/mqtt/relays")
            self.assertEqual((status, data["battery_write"], data["alarm_state_relay"], data["approval"]), (200, ["bat-1"], True, "not_enrolled"))
            self.assertEqual(self.call("POST", "/v1/mqtt/relays/battery-write", {"node": "bat-1", "state": "off"}), (403, {"error": "totp_not_enrolled"}))
            self.assertEqual(self.call("POST", "/v1/mqtt/relays/alarm-state-relay", {"state": "off"}), (403, {"error": "totp_not_enrolled"}))
            self.assertEqual(self.call("GET", "/v1/status")[1]["approval"], "not_enrolled")
            vector_key = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
            totp.write_text(vector_key + "\n", encoding="ascii")
            try:
                self.assertEqual(self.call("GET", "/v1/status")[1]["approval"], "totp")
                now = int(time.time() // 30)
                self.agent._totp_last_counter[0] = 0
                self.assertEqual(self.call("POST", "/v1/mqtt/relays/battery-write", {"node": "bat-1", "state": "off"}), (401, {"error": "totp_required"}))
                self.assertEqual(self.call("POST", "/v1/mqtt/relays/battery-write", {"node": "bat-1", "state": "off"}, extra={"X-Armor-Maint-Totp": "000000"}), (401, {"error": "totp_invalid"}))
                good = self.agent.totp_code(vector_key, now)
                status, data = self.call("POST", "/v1/mqtt/relays/battery-write", {"node": "bat-1", "state": "on"}, extra={"X-Armor-Maint-Totp": good})
                self.assertEqual((status, data["ok"], data["relay"], data["state"], data["approval"]), (200, True, "battery-write", "on", "totp"))
                self.assertEqual(self.call("POST", "/v1/mqtt/relays/battery-write", {"node": "bat-1", "state": "on"}, extra={"X-Armor-Maint-Totp": good})[1], {"error": "totp_invalid"}, "a code is good once")
                self.agent._totp_last_counter[0] = 0
                code = self.agent.totp_code(vector_key, now)
                self.assertEqual(self.call("POST", "/v1/mqtt/relays/alarm-state-relay", {"state": "maybe"}, extra={"X-Armor-Maint-Totp": code}), (422, {"error": "invalid_state"}))
                self.agent._totp_last_counter[0] = 0
                self.assertEqual(self.call("POST", "/v1/mqtt/relays/battery-write", {"node": "Bad Name", "state": "on"}, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)}), (422, {"error": "invalid_name"}))
                self.agent._totp_last_counter[0] = 0
                self.assertEqual(self.call("POST", "/v1/mqtt/relays/battery-write", {"node": "ghost", "state": "on"}, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)})[0], 409)
                self.agent._totp_last_counter[0] = 0
                self.assertEqual(self.call("POST", "/v1/mqtt/relays/alarm-state-relay", {"state": "on"}, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)})[0], 200)
                # the same code also guards the rewriting of the broker rules file, and only while the authenticator is set up
                self.agent._totp_last_counter[0] = 0
                self.assertEqual(self.call("PUT", "/v1/files/mosquitto.acl", {"content": "user x\n"})[1], {"error": "totp_required"})
                self.assertEqual(self.call("PUT", "/v1/files/mosquitto.acl", {"content": "user x\n"}, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)})[0], 200)
            finally:
                totp.unlink(missing_ok=True)
                self.agent._totp_last_counter[0] = 0
            self.assertEqual(self.call("PUT", "/v1/files/mosquitto.acl", {"content": "user x\n"})[0], 200, "without an authenticator the rules file is as it always was")
        self.assertIn("battery-write bat-1 on", (Path(self.tmp.name) / "identity.log").read_text(encoding="utf-8"))
        self.assertIn("alarm-state-relay on", (Path(self.tmp.name) / "identity.log").read_text(encoding="utf-8"))

    def test_the_field_http_switch_of_the_firewall_needs_the_authenticator_and_loaded_rules(self) -> None:
        totp = Path(self.tmp.name) / "fw.totp"
        fw_dir = Path(self.tmp.name) / "fw"
        fw_dir.mkdir(exist_ok=True)
        stand_in = Path(self.tmp.name) / "firewall_stand_in.sh"
        log = Path(self.tmp.name) / "firewall.log"
        stand_in.write_text(f"#!/bin/sh\necho \"$@\" >> '{log}'\n[ \"$FAIL_FIREWALL\" = 1 ] && exit 3\n"
                            f"if [ \"$2\" = on ]; then printf -- '--field\\n10.0.0.0/24\\n--field-http\\n' > \"$ARMOR_FIREWALL_DIR/firewall.options\"; "
                            f"else printf -- '--field\\n10.0.0.0/24\\n' > \"$ARMOR_FIREWALL_DIR/firewall.options\"; fi\n", encoding="utf-8")
        vector_key = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        self.agent.configure_sensitive("open", "")
        env = {"ARMOR_MAINT_TOTP_FILE": str(totp), "ARMOR_FIREWALL_DIR": str(fw_dir)}
        with mock.patch.dict(os.environ, env), mock.patch.object(self.agent, "FIREWALL_SCRIPT", stand_in):
            self.assertEqual(self.call("GET", "/v1/firewall")[1]["installed"], False, "no rules loaded by apply yet")
            self.assertEqual(self.call("POST", "/v1/firewall/field-http", {"state": "on"}), (403, {"error": "totp_not_enrolled"}))
            totp.write_text(vector_key + "\n", encoding="ascii")
            try:
                now = int(time.time() // 30)
                self.agent._totp_last_counter[0] = 0
                self.assertEqual(self.call("POST", "/v1/firewall/field-http", {"state": "on"}), (401, {"error": "totp_required"}))
                self.agent._totp_last_counter[0] = 0
                self.assertEqual(self.call("POST", "/v1/firewall/field-http", {"state": "maybe"}, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)}), (422, {"error": "invalid_state"}))
                self.agent._totp_last_counter[0] = 0
                self.assertEqual(self.call("POST", "/v1/firewall/field-http", {"state": "on"}, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)}), (409, {"error": "firewall_not_loaded"}))
                self.assertFalse(log.exists(), "nothing is run when there are no rules to change")
                (fw_dir / "firewall.options").write_text("--field\n10.0.0.0/24\n", encoding="utf-8")
                self.agent._totp_last_counter[0] = 0
                status, data = self.call("POST", "/v1/firewall/field-http", {"state": "on"}, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)})
                self.assertEqual((status, data["ok"], data["state"], data["installed"], data["field_http"]), (200, True, "on", True, True))
                self.assertEqual(self.call("GET", "/v1/firewall")[1]["field_http"], True)
                self.agent._totp_last_counter[0] = 0
                status, data = self.call("POST", "/v1/firewall/field-http", {"state": "off"}, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)})
                self.assertEqual((status, data["field_http"]), (200, False))
                self.agent._totp_last_counter[0] = 0
                with mock.patch.dict(os.environ, {"FAIL_FIREWALL": "1"}):
                    self.assertEqual(self.call("POST", "/v1/firewall/field-http", {"state": "on"}, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)}), (502, {"error": "firewall_failed"}))
            finally:
                totp.unlink(missing_ok=True)
                self.agent._totp_last_counter[0] = 0
        self.assertEqual(log.read_text(encoding="utf-8").split("\n")[:2], ["field-http on", "field-http off"])

    def test_the_lan_authority_orders_need_the_authenticator_check_their_input_and_never_show_a_key(self) -> None:
        totp = Path(self.tmp.name) / "lan.totp"
        log = Path(self.tmp.name) / "lan.log"
        stand_in = Path(self.tmp.name) / "lan_cert_stand_in.py"
        stand_in.write_text("import os, sys\n"
                            f"open({str(log)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n"
                            "if os.environ.get('FAIL_LAN') == '1': sys.exit(3)\n"
                            "if sys.argv[1] == 'status':\n"
                            "    print('switch: on'); print('renew_days: 30')\n"
                            "    print('authority: 3000 days left, SHA-256 AA:BB:CC'); print('certificate: 12 days left, SHA-256 DD:EE:FF')\n", encoding="utf-8")
        vector_key = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        self.agent.configure_sensitive("open", "")
        with mock.patch.dict(os.environ, {"ARMOR_MAINT_TOTP_FILE": str(totp)}), mock.patch.object(self.agent, "LAN_CERT_SCRIPT", stand_in):
            status, data = self.call("GET", "/v1/lan-ca")
            self.assertEqual((status, data["enabled"], data["authority"], data["certificate"], data["renew_days"]), (200, True, {"days_left": 3000, "sha256": "AA:BB:CC"}, {"days_left": 12, "sha256": "DD:EE:FF"}, 30))
            self.assertEqual(data["expiring"], ["certificate"], "the certificate is within renew_days of its end, the authority is not")
            order: dict[str, object] = {"action": "setup", "ip": "192.168.0.180", "names": ["armor.lan"]}
            self.assertEqual(self.call("POST", "/v1/lan-ca", order), (403, {"error": "totp_not_enrolled"}))
            totp.write_text(vector_key + "\n", encoding="ascii")
            try:
                now = int(time.time() // 30)
                def ask(body: dict[str, object]) -> tuple[int, Any]:
                    self.agent._totp_last_counter[0] = 0
                    return self.call("POST", "/v1/lan-ca", body, extra={"X-Armor-Maint-Totp": self.agent.totp_code(vector_key, now)})
                self.agent._totp_last_counter[0] = 0
                self.assertEqual(self.call("POST", "/v1/lan-ca", order), (401, {"error": "totp_required"}))
                self.assertEqual(ask({**order, "action": "burn"}), (422, {"error": "invalid_action"}))
                self.assertEqual(ask({**order, "ip": "192.168.0.1; rm -rf /"}), (422, {"error": "invalid_ip"}))
                self.assertEqual(ask({**order, "names": ["armor.com"]}), (422, {"error": "invalid_names"}))
                self.assertEqual(ask({**order, "names": ["a.lan"] * 5}), (422, {"error": "invalid_names"}))
                self.assertFalse(log.exists() and "setup" in log.read_text(encoding="utf-8"), "a refused order runs nothing")
                status, data = ask(order)
                self.assertEqual((status, data["ok"], data["devices_must_reinstall"]), (200, True, False))
                status, data = ask({**order, "action": "renew"})
                self.assertEqual((status, data["action"]), (200, "renew"))
                status, data = ask({**order, "action": "rotate"})
                self.assertEqual((status, data["devices_must_reinstall"]), (200, True))
                with mock.patch.dict(os.environ, {"FAIL_LAN": "1"}):
                    self.assertEqual(ask(order), (502, {"error": "lan_ca_failed"}))
            finally:
                totp.unlink(missing_ok=True)
                self.agent._totp_last_counter[0] = 0
        lines = [line for line in log.read_text(encoding="utf-8").splitlines() if not line.startswith("status")]
        self.assertEqual(lines[:4], ["setup --ip 192.168.0.180 --enable --name armor.lan", "setup --ip 192.168.0.180 --enable --name armor.lan --force", "remove", "setup --ip 192.168.0.180 --enable --name armor.lan"])
        self.assertNotIn("KEY", log.read_text(encoding="utf-8").upper().replace("--KEY", ""), "no key is passed or printed")

    def test_the_socket_is_not_open_to_everybody(self) -> None:
        mode = stat.S_IMODE(os.stat(self.sock).st_mode)
        self.assertEqual(mode & 0o007, 0, oct(mode))                                # nothing for "others"


if __name__ == "__main__":
    unittest.main(verbosity=2)
