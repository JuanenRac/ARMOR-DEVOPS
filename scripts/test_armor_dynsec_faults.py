#!/usr/bin/env python3
# ARMOR-DEVOPS - more tests of armor_dynsec.py: every way a password file or an ACL file can be wrong is refused with a sentence that names the line, the two ways of deciding
# agree on the wildcards, a converted file that was changed afterwards is caught, and the command line reports a failure instead of raising.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import armor_dynsec as dyn  # noqa: E402


def hashed_line(user: str, password: str = "secret", salt: bytes = b"0123456789ab") -> str:
    digest = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 101, dklen=64)
    return f"{user}:$7$101${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def cli(*argv: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = dyn.main(list(argv))
    return code, out.getvalue()


class PasswordFileTests(unittest.TestCase):
    def test_comments_and_blank_lines_are_skipped_and_the_hash_is_carried_over(self) -> None:
        users = dyn.parse_passwd("# managed\n\n  \n" + hashed_line("alice") + "\n")
        self.assertEqual(list(users), ["alice"])
        salt, digest, iterations = users["alice"]
        self.assertEqual((salt, iterations, len(digest)), (b"0123456789ab", 101, 64))

    def test_a_hash_of_another_kind_is_refused_with_its_line_number(self) -> None:
        for bad in ("alice", "alice:", "alice:plain", "alice:$6$101$c2FsdA==$aGFzaA==", "alice:$7$101$c2FsdA==", "alice:7$101$c2FsdA==$aGFzaA==", "alice:$7$101$a$b$c"):
            with self.subTest(bad=bad), self.assertRaisesRegex(dyn.ConvertError, r"passwd line 2: only the \$7\$"):
                dyn.parse_passwd("# first\n" + bad + "\n")

    def test_a_field_that_is_not_base64_or_not_a_number_is_refused(self) -> None:
        for bad in ("alice:$7$101$not base64!$aGFzaA==", "alice:$7$101$c2FsdA==$%%%%", "alice:$7$many$c2FsdA==$aGFzaA==", "alice:$7$$c2FsdA==$aGFzaA=="):
            with self.subTest(bad=bad), self.assertRaisesRegex(dyn.ConvertError, "passwd line 1: the hash is not valid base64"):
                dyn.parse_passwd(bad)

    def test_an_identity_that_appears_twice_is_refused(self) -> None:
        with self.assertRaisesRegex(dyn.ConvertError, "passwd line 2: the identity appears twice"):
            dyn.parse_passwd(hashed_line("alice") + "\n" + hashed_line("alice", "other") + "\n")


class AclFileTests(unittest.TestCase):
    def test_readwrite_gives_both_sides_once_and_a_repeated_rule_is_not_doubled(self) -> None:
        blocks = dyn.parse_acl("user a\ntopic readwrite x/#\ntopic read x/#\ntopic write x/#\n")
        self.assertEqual(blocks, {"a": [("read", "x/#"), ("write", "x/#")]})

    def test_a_user_block_without_a_name_is_refused(self) -> None:
        for text in ("user\n", "user   \n"):
            with self.subTest(text=text), self.assertRaisesRegex(dyn.ConvertError, "acl line 1: a user block without a name"):
                dyn.parse_acl(text)

    def test_a_topic_before_any_user_is_refused_because_anonymous_rules_are_not_carried_over(self) -> None:
        with self.assertRaisesRegex(dyn.ConvertError, "acl line 2: a topic before any user block"):
            dyn.parse_acl("# c\ntopic read x\n")

    def test_a_topic_line_that_cannot_be_carried_over_is_refused(self) -> None:
        for bad in ("topic", "topic read", "topic read   ", "topic subscribe x", "topic deny x/#"):
            with self.subTest(bad=bad), self.assertRaisesRegex(dyn.ConvertError, "acl line 2: only 'topic read"):
                dyn.parse_acl("user a\n" + bad + "\n")

    def test_a_word_the_broker_files_do_not_use_is_refused(self) -> None:
        for word in ("pattern read x/%u", "acl_file x", "user_x y", "TOPIC read x"):
            with self.subTest(word=word), self.assertRaisesRegex(dyn.ConvertError, "cannot be carried over"):
                dyn.parse_acl("user a\n" + word + "\n")

    def test_a_second_block_of_the_same_user_adds_to_the_first(self) -> None:
        blocks = dyn.parse_acl("user a\ntopic read x\nuser b\ntopic write y\nuser a\ntopic write z\n")
        self.assertEqual(blocks["a"], [("read", "x"), ("write", "z")])


class ConversionTests(unittest.TestCase):
    ACL = "user alice\ntopic read a/+/c\ntopic write a/#\n"

    def test_the_administrator_name_is_reserved_in_either_file(self) -> None:
        with self.assertRaisesRegex(dyn.ConvertError, "is reserved"):
            dyn.convert(hashed_line(dyn.ADMIN_USER), "", "pw")
        with self.assertRaisesRegex(dyn.ConvertError, "is reserved"):
            dyn.convert(hashed_line("alice"), f"user {dyn.ADMIN_USER}\ntopic read x\n", "pw")

    def test_an_identity_with_rules_and_no_password_is_refused_and_named(self) -> None:
        with self.assertRaisesRegex(dyn.ConvertError, "without a password: bob, carol"):
            dyn.convert(hashed_line("alice"), self.ACL + "user carol\ntopic read x\nuser bob\ntopic read y\n", "pw")

    def test_an_identity_with_a_password_and_no_rules_keeps_no_role(self) -> None:
        document = dyn.convert(hashed_line("alice") + "\n" + hashed_line("dave"), self.ACL, "pw")
        dave = next(c for c in document["clients"] if c["username"] == "dave")
        self.assertEqual(dave["roles"], [])
        self.assertFalse(dyn.dynsec_allows(document, "dave", "read", "a/b/c"))

    def test_the_converted_file_allows_exactly_what_the_acl_allows(self) -> None:
        document = dyn.convert(hashed_line("alice"), self.ACL, "pw")
        self.assertEqual(dyn.differences(dyn.parse_acl(self.ACL), document), [])

    def test_a_converted_file_that_was_widened_afterwards_is_caught(self) -> None:
        document = dyn.convert(hashed_line("alice"), self.ACL, "pw")
        role = next(r for r in document["roles"] if r["rolename"] == "alice")
        role["acls"].append({"acltype": "publishClientSend", "topic": "#", "allow": True})
        found = dyn.differences(dyn.parse_acl(self.ACL), document)
        self.assertTrue(any(line.startswith("alice write") for line in found), found)

    def test_a_client_that_was_removed_afterwards_is_caught_and_an_unknown_user_is_denied(self) -> None:
        document = dyn.convert(hashed_line("alice"), self.ACL, "pw")
        document["clients"] = [c for c in document["clients"] if c["username"] != "alice"]
        self.assertTrue(dyn.differences(dyn.parse_acl(self.ACL), document))
        self.assertFalse(dyn.dynsec_allows(document, "alice", "write", "a/b"))

    def test_reading_needs_both_the_subscription_and_the_delivery(self) -> None:
        document = dyn.convert(hashed_line("alice"), self.ACL, "pw")
        role = next(r for r in document["roles"] if r["rolename"] == "alice")
        role["acls"] = [a for a in role["acls"] if a["acltype"] != "publishClientReceive"]
        self.assertFalse(dyn.dynsec_allows(document, "alice", "read", "a/x/c"))
        self.assertTrue(dyn.differences(dyn.parse_acl(self.ACL), document))

    def test_a_denying_rule_is_not_an_allowance(self) -> None:
        document = dyn.convert(hashed_line("alice"), self.ACL, "pw")
        for role in document["roles"]:
            for acl in role["acls"]:
                acl["allow"] = False
        self.assertFalse(dyn.dynsec_allows(document, "alice", "write", "a/b"))
        self.assertFalse(dyn.dynsec_allows(document, "alice", "read", "a/x/c"))


class WildcardTests(unittest.TestCase):
    def test_the_two_wildcards_of_mqtt(self) -> None:
        cases = [
            ("a/+/c", "a/b/c", True), ("a/+/c", "a/b/d", False), ("a/+/c", "a/b/c/d", False), ("a/+/c", "a//c", True), ("a/+", "a", False),
            ("a/#", "a", True), ("a/#", "a/b/c", True), ("#", "x/y", True), ("a/#", "b/c", False), ("a/b", "a/b", True), ("a/b", "a/b/c", False),
        ]
        for pattern, topic, expected in cases:
            with self.subTest(pattern=pattern, topic=topic):
                self.assertIs(dyn.topic_matches(pattern, topic), expected)

    def test_a_hash_in_the_middle_never_matches_more_than_it_should(self) -> None:
        self.assertFalse(dyn.topic_matches("a/#/c", "a/b/c"))

    def test_the_probes_include_a_topic_nobody_was_given(self) -> None:
        found = dyn.probes({"alice": [("read", "a/+/c"), ("write", "a/#")]})
        self.assertIn("$SYS/broker/uptime", found)
        self.assertIn("a/+/c", found)
        self.assertEqual(found, sorted(set(found)))


class CommandLineTests(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.folder = Path(holder.name)
        self.users_file = self.folder / "passwd"
        self.acl = self.folder / "acl"
        self.users_file.write_text(hashed_line("alice") + "\n", encoding="utf-8")
        self.acl.write_text("user alice\ntopic read a/#\ntopic write a/b\n", encoding="utf-8")
        self.out = self.folder / "dynsec.json"
        self.admin = self.folder / "admin.pw"

    def convert(self) -> tuple[int, str]:
        return cli("convert", "--passwd", str(self.users_file), "--acl", str(self.acl), "--out", str(self.out), "--admin-password-file", str(self.admin))

    def test_a_conversion_passes_and_never_prints_the_administrator_password(self) -> None:
        code, text = self.convert()
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("DYNSEC=PASS 2 identities, 2 roles"), text)
        password = self.admin.read_text(encoding="utf-8").strip()
        self.assertGreaterEqual(len(password), 32)
        self.assertNotIn(password, text)

    def test_the_check_of_the_converted_file_passes_and_then_fails_when_it_is_widened(self) -> None:
        self.assertEqual(self.convert()[0], 0)
        self.assertEqual(cli("check", "--passwd", str(self.users_file), "--acl", str(self.acl), "--dynsec", str(self.out))[0], 0)
        document = json.loads(self.out.read_text(encoding="utf-8"))
        document["roles"][0]["acls"].append({"acltype": "publishClientSend", "topic": "#", "allow": True})
        self.out.write_text(json.dumps(document), encoding="utf-8")
        code, text = cli("check", "--passwd", str(self.users_file), "--acl", str(self.acl), "--dynsec", str(self.out))
        self.assertEqual(code, 1)
        self.assertRegex(text, r"DYNSEC=FAIL \d+ differences, first: alice write")

    def test_a_conversion_whose_result_differs_from_the_acl_fails_loudly(self) -> None:
        with mock.patch.object(dyn, "differences", return_value=["alice write x"] * 7):
            code, text = self.convert()
        self.assertEqual(code, 1)
        self.assertIn("DYNSEC=FAIL the converted file differs from the ACL: alice write x", text)
        self.assertEqual(text.count("alice write x"), 5, "only the first five differences are listed")

    def test_files_that_are_missing_or_wrong_fail_with_a_message_and_never_raise(self) -> None:
        self.users_file.write_text("alice:plain\n", encoding="utf-8")
        code, text = self.convert()
        self.assertEqual((code, text.startswith("DYNSEC=FAIL passwd line 1")), (1, True))
        self.users_file.unlink()
        self.assertEqual(self.convert()[0], 1)
        self.users_file.write_text(hashed_line("alice") + "\n", encoding="utf-8")
        self.out.write_text("{not json", encoding="utf-8")
        self.assertEqual(cli("check", "--passwd", str(self.users_file), "--acl", str(self.acl), "--dynsec", str(self.out))[0], 1)
        self.out.write_text("{}", encoding="utf-8")
        self.assertEqual(cli("check", "--passwd", str(self.users_file), "--acl", str(self.acl), "--dynsec", str(self.out))[0], 1, "a document without clients is a KeyError, reported not raised")

    def test_the_configuration_lines_for_the_broker_are_printed(self) -> None:
        code, text = cli("conf")
        self.assertEqual(code, 0)
        self.assertEqual(text.splitlines(), [f"plugin {dyn.DEFAULT_PLUGIN}", f"plugin_opt_config_file {dyn.DEFAULT_CONFIG}"])
        self.assertIn("plugin /x.so", cli("conf", "--plugin", "/x.so", "--config-file", "/y.json")[1])


if __name__ == "__main__":
    unittest.main()
