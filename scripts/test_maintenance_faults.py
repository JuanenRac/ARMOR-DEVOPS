#!/usr/bin/env python3
# ARMOR-DEVOPS - more tests of scripts/armor_maintenance_agent.py: settings and codes that are written in a way nobody meant (digits of other alphabets, garbage, out-of-range numbers)
# and the start-up checks of the program.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
# It reuses the stand-ins of test_maintenance_agent.py (a temporary prefix, a stand-in GitHub and systemctl); nothing real is touched. Needs Linux, macOS or WSL.
from __future__ import annotations

from typing import Any

import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_maintenance_agent as base  # noqa: E402


class Harness(unittest.TestCase):
    """The stand-ins of test_maintenance_agent.py without its tests."""

    agent: Any
    tmp: Any
    base: Any
    httpd: Any

    @classmethod
    def setUpClass(cls) -> None:
        base.MaintenanceTest.setUpClass.__func__(cls)  # type: ignore[attr-defined]

    @classmethod
    def tearDownClass(cls) -> None:
        base.MaintenanceTest.tearDownClass.__func__(cls)  # type: ignore[attr-defined]
        cls.httpd.server_close()   # the listening socket of the stand-in GitHub, so no descriptor stays open for the tests that run after this one


class WrittenOddly(Harness):
    def test_a_code_with_digits_of_another_alphabet_is_refused_and_does_not_raise(self) -> None:
        for code in ("１２３４５６", "١٢٣٤٥٦", "12345²", "12 456", "", "12345", "1234567", None, 123456):
            with self.subTest(code=code):
                self.assertFalse(self.agent.totp_accepts("JBSWY3DPEHPK3PXP", code))  # type: ignore[arg-type]

    def test_a_minimum_interval_is_read_as_a_whole_number_in_range_or_the_default(self) -> None:
        default = float(self.agent.UPDATER_MIN_INTERVAL_DEFAULT)
        cases = {"30": 30.0, "0": 0.0, "100000": 86400.0, "": default, "abc": default, "-5": default, "1.5": default, "²": default, "٣٠": default}
        for text, expected in cases.items():
            with self.subTest(text=text), mock.patch.dict(os.environ, {"ARMOR_MAINT_UPDATER_MIN_INTERVAL_S": text}):
                self.assertEqual(self.agent.updater_interval(), expected)

    def test_the_users_allowed_to_make_sensitive_calls_are_the_numbers_in_the_list(self) -> None:
        with mock.patch.dict(os.environ, {"ARMOR_MAINT_PEER_UIDS": ""}):
            self.assertIsNone(self.agent.peer_uids())
        with mock.patch.dict(os.environ, {"ARMOR_MAINT_PEER_UIDS": " 0, 1000 ,x,,²,٣,-4,1.5"}):
            self.assertEqual(self.agent.peer_uids(), [0, 1000])


class StartUp(Harness):
    def run_main(self, argv: list[str], **env: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        clean = {key: value for key, value in os.environ.items() if key != "ARMOR_MAINT_TOKEN"}
        clean.update(env)
        with mock.patch.dict(os.environ, clean, clear=True), mock.patch.object(sys, "argv", ["armor_maintenance_agent.py", *argv]), mock.patch.object(self.agent, "serve") as served, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.agent.main()
        self.served = served
        return code, out.getvalue(), err.getvalue()

    def test_a_token_that_is_missing_or_short_stops_the_start(self) -> None:
        for token in (None, "", "short", "x" * 23):
            with self.subTest(token=token):
                code, out, err = self.run_main([], **({} if token is None else {"ARMOR_MAINT_TOKEN": token}))
                self.assertEqual((code, out), (2, ""))
                self.assertIn("at least 24 characters", err)
                self.served.assert_not_called()

    def test_the_enrolment_of_the_authenticator_prints_the_secret_once_and_needs_no_token(self) -> None:
        with mock.patch.object(self.agent, "totp_enroll", return_value="SECRETFORTHEAUTHENTICATOR"):
            code, out, _ = self.run_main(["--totp-enroll"])
        self.assertEqual((code, out.strip()), (0, "SECRETFORTHEAUTHENTICATOR"))
        self.served.assert_not_called()

    def test_with_a_good_token_the_socket_and_the_group_are_handed_to_the_server(self) -> None:
        code, _, _ = self.run_main(["--socket", "/run/x.sock", "--group", "armor-ops"], ARMOR_MAINT_TOKEN="m" * 24)
        self.assertEqual(code, 0)
        self.served.assert_called_once_with("/run/x.sock", "m" * 24, "armor-ops")


class WhatGoesWrong(Harness):
    def setUp(self) -> None:
        self.agent._cache.clear()
        self.addCleanup(self.agent._cache.clear)

    def test_a_json_file_that_is_missing_broken_or_not_an_object_reads_as_empty(self) -> None:
        folder = Path(self.tmp.name)
        (folder / "list.json").write_text("[1, 2]", encoding="utf-8")
        (folder / "broken.json").write_text("{nope", encoding="utf-8")
        (folder / "good.json").write_text('{"a": 1}', encoding="utf-8")
        self.assertEqual([self.agent.read_json(folder / name) for name in ("list.json", "broken.json", "missing.json")], [{}, {}, {}])
        self.assertEqual(self.agent.read_json(folder / "good.json"), {"a": 1})

    def test_a_component_that_is_not_installed_has_no_version_whatever_its_kind(self) -> None:
        with mock.patch.object(self.agent, "PREFIX", Path(self.tmp.name) / "empty-prefix"):
            versions = {name: self.agent.installed_version(name) for name in self.agent.COMPONENTS}
        self.assertTrue(versions)
        self.assertEqual(set(versions.values()), {""})

    def test_an_answer_of_github_that_is_not_a_release_is_a_failure_to_reach_it(self) -> None:
        component = next(iter(self.agent.COMPONENTS))
        with mock.patch.object(self.agent, "http_get", return_value=b"[1, 2]"):
            self.assertEqual(self.agent.latest_release(component, force=True), {"error": "github_unreachable"})

    def test_a_release_without_a_tag_is_no_release_and_the_answer_is_remembered(self) -> None:
        component = next(iter(self.agent.COMPONENTS))
        with mock.patch.object(self.agent, "http_get", return_value=b'{"tag_name": "", "assets": [3, {"name": "a", "browser_download_url": "u"}]}') as asked:
            self.assertEqual(self.agent.latest_release(component, force=True), {"error": "no_release"})
            self.assertEqual(self.agent.latest_release(component), {"error": "no_release"})
        self.assertEqual(asked.call_count, 1, "the second answer comes from the memory")

    def test_the_assets_of_a_release_skip_what_is_not_an_object(self) -> None:
        component = next(iter(self.agent.COMPONENTS))
        body = b'{"tag_name": "v1.2.3", "published_at": "x", "assets": ["junk", 5, {"name": "a.tgz", "browser_download_url": "http://x/a.tgz"}], "body": "notes"}'
        with mock.patch.object(self.agent, "http_get", return_value=body):
            release = self.agent.latest_release(component, force=True)
        self.assertEqual((release["version"], release["assets"]), ("1.2.3", {"a.tgz": "http://x/a.tgz"}))

    def test_a_history_that_cannot_be_removed_is_a_500_and_not_a_crash(self) -> None:
        with mock.patch.object(Path, "unlink", side_effect=PermissionError("read-only")), self.assertRaises(self.agent.Refused) as caught:
            self.agent.clear_history()
        self.assertEqual((caught.exception.status, caught.exception.code), (500, "history_not_cleared"))

    def test_a_download_that_is_larger_than_the_limit_is_stopped_and_refused(self) -> None:
        base.FakeGitHub.assets["big.bin"] = b"x" * 5000
        job = self.agent.Job("test", [("download", "Download")])
        target = Path(self.tmp.name) / "big.bin"
        with mock.patch.object(self.agent, "MAX_DOWNLOAD", 1000), self.assertRaises(self.agent.Refused) as caught:
            self.agent.download(job, "download", self.base + "/assets/big.bin", target)
        self.assertEqual((caught.exception.status, caught.exception.code), (413, "download_too_large"))

    def test_the_log_of_a_job_keeps_only_the_newest_lines_and_says_so(self) -> None:
        job = self.agent.Job("test", [("a", "A")])
        with mock.patch.object(self.agent, "MAX_LOG_LINES", 5):
            for number in range(12):
                job.say(f"line {number}")
        self.assertEqual(job.log[0], "... (older lines left out)")
        self.assertTrue(job.log[-1].endswith("line 11"))
        self.assertLessEqual(len(job.log), 6)

    def test_a_checksum_file_that_is_missing_or_does_not_hold_a_hash_is_refused(self) -> None:
        release = {"assets": {"a.tgz": "http://x/a.tgz"}}
        with self.assertRaises(self.agent.Refused) as caught:
            self.agent.expected_hash(release, "a.tgz")
        self.assertEqual(caught.exception.code, "no_checksum")
        release = {"assets": {"a.tgz": "http://x/a.tgz", "a.tgz.sha256": "http://x/a.tgz.sha256"}}
        for text in (b"", b"not a hash", b"abc123 a.tgz", ("g" * 64).encode()):
            with self.subTest(text=text), mock.patch.object(self.agent, "http_get", return_value=text), self.assertRaises(self.agent.Refused) as caught:
                self.agent.expected_hash(release, "a.tgz")
            self.assertEqual((caught.exception.status, caught.exception.code), (422, "no_checksum"))
        with mock.patch.object(self.agent, "http_get", return_value=(("AB" * 32) + "  a.tgz\n").encode()):
            self.assertEqual(self.agent.expected_hash(release, "a.tgz"), "ab" * 32)

    def test_files_on_two_disks_are_copied_when_they_cannot_be_linked(self) -> None:
        folder = Path(self.tmp.name)
        source, destination = folder / "src.txt", folder / "dst.txt"
        source.write_text("hello", encoding="utf-8")
        destination.unlink(missing_ok=True)
        with mock.patch.object(os, "link", side_effect=OSError("cross-device link")):
            self.assertEqual(self.agent.link_or_copy(str(source), str(destination)), str(destination))
        self.assertEqual(destination.read_text(encoding="utf-8"), "hello")

    def test_old_folders_are_pruned_to_the_newest_and_a_nearly_full_disk_removes_more(self) -> None:
        folder = Path(self.tmp.name) / "old-releases"
        for name in ("r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "other"):
            (folder / name).mkdir(parents=True)
        with mock.patch.object(self.agent, "min_free_bytes", return_value=0):
            self.agent.prune_old(folder, prefix="r", protect=(folder / "r1",))
        left = sorted(entry.name for entry in folder.iterdir())
        self.assertIn("other", left, "what does not start with the prefix is never touched")
        self.assertIn("r1", left, "a protected folder is never removed")
        self.assertIn("r8", left)
        self.assertNotIn("r2", left)
        with mock.patch.object(self.agent, "min_free_bytes", return_value=10**12), mock.patch.object(self.agent, "DISK_USAGE", lambda _path: type("U", (), {"free": 0})()):
            self.agent.prune_old(folder, prefix="r")
        self.assertIn("r8", [entry.name for entry in folder.iterdir()], "the newest one always stays")

    def test_a_folder_that_cannot_be_listed_is_not_an_error(self) -> None:
        self.agent.prune_old(Path(self.tmp.name) / "no-such-folder", prefix="r")


class FakeSocketServer:
    """Stands in for the server of the socket: it makes the socket file, returns from serve_forever at once and remembers that it was closed."""

    made: list["FakeSocketServer"] = []

    def __init__(self, path: str, handler: Any) -> None:
        self.path, self.handler, self.closed = path, handler, False
        Path(path).touch()
        FakeSocketServer.made.append(self)

    def serve_forever(self) -> None:
        return

    def server_close(self) -> None:
        self.closed = True


class ServeFunction(Harness):
    def setUp(self) -> None:
        FakeSocketServer.made.clear()
        self.folder = Path(self.tmp.name) / "serve"
        self.folder.mkdir(exist_ok=True)
        self.socket_path = str(self.folder / "sub" / "agent.sock")

    def serve(self, group: str | None = None) -> str:
        out = io.StringIO()
        with mock.patch.object(self.agent, "UnixServer", FakeSocketServer), mock.patch.object(self.agent, "auto_provision") as provision, mock.patch.object(self.agent, "auto_loop"), \
                contextlib.redirect_stdout(out):
            self.agent.serve(self.socket_path, "m" * 24, group)
        provision.assert_called_once()
        return out.getvalue()

    def test_the_socket_is_made_announced_and_removed_when_the_server_ends(self) -> None:
        said = self.serve()
        self.assertIn(f"listening on {self.socket_path}", said)
        self.assertEqual(self.agent.Handler.token, "m" * 24)
        self.assertTrue(FakeSocketServer.made[0].closed)
        self.assertFalse(Path(self.socket_path).exists(), "the socket file is removed at the end")

    def test_a_socket_file_left_by_an_earlier_run_is_replaced(self) -> None:
        Path(self.socket_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.socket_path).write_text("left over", encoding="utf-8")
        self.serve()
        self.assertEqual(len(FakeSocketServer.made), 1)

    def test_a_group_is_given_the_socket_and_an_unknown_group_stops_the_start(self) -> None:
        import grp

        class Found:
            gr_gid = 4242

        with mock.patch.object(grp, "getgrnam", return_value=Found()), mock.patch.object(os, "chown") as chown:
            self.serve("armor")
        chown.assert_called_once_with(self.socket_path, 0, 4242)
        with mock.patch.object(grp, "getgrnam", side_effect=KeyError("no such group")), mock.patch.object(os, "chown"):
            with self.assertRaises(KeyError):
                self.serve("nogroup")
        self.assertTrue(FakeSocketServer.made[-1].path == self.socket_path)


if __name__ == "__main__":
    unittest.main()
