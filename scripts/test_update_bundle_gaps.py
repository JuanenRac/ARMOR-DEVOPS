#!/usr/bin/env python3
# ARMOR-DEVOPS - tests of what the update from one signed file refuses: the checks of the file and of its list (scripts/armor_update_bundle.py), how the file is made
# (scripts/update_bundle.py) and how the apps are read from their APK (scripts/apk_info.py). No key, no openssl and no machine: the signature is a stand-in.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import struct
import sys
import tarfile
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from typing import Any
from unittest import mock

HERE = Path(__file__).resolve().parent
MODULES = ("armor_maintenance_agent", "armor_update_bundle", "package_component", "apk_info", "update_bundle")
SIG = b"sig"
PACKAGE = "packages/armor-server-1.2.3.tgz"
APP_FILE = "apps/armor-app-phone-1.2.3.apk"
MAGIC = b"APK Sig Block 42"


def tar_of(members: list[tuple[str, bytes]], kind: bytes | None = None, link: str = "") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for name, content in members:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            if kind is not None:
                info.type = kind
                info.linkname = link
                info.size = 0
                tar.addfile(info)
            else:
                tar.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


def tgz_of(names: list[str], kind: bytes | None = None) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name in names:
            info = tarfile.TarInfo(name)
            if kind is not None:
                info.type, info.linkname = kind, "/etc"
                tar.addfile(info)
            else:
                info.size = 3
                tar.addfile(info, io.BytesIO(b"abc"))
    return buffer.getvalue()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---- a compiled AndroidManifest.xml made by hand --------------------------------------------------------------------------------------------------

def string_pool(strings: list[str], utf8: bool) -> bytes:
    body, offsets = b"", []
    for text in strings:
        offsets.append(len(body))
        if utf8:
            raw = text.encode("utf-8")
            first = bytes([len(text)]) if len(text) < 128 else bytes([0x80 | (len(text) >> 8), len(text) & 0xFF])
            second = bytes([len(raw)]) if len(raw) < 128 else bytes([0x80 | (len(raw) >> 8), len(raw) & 0xFF])
            body += first + second + raw + b"\0"
        elif len(text) < 0x8000:
            body += struct.pack("<H", len(text)) + text.encode("utf-16-le") + b"\0\0"
        else:
            body += struct.pack("<HH", 0x8000 | (len(text) >> 16), len(text) & 0xFFFF) + text.encode("utf-16-le") + b"\0\0"
    table = b"".join(struct.pack("<I", one) for one in offsets)
    start = 28 + len(table)
    size = start + len(body)
    size += (-size) % 4
    body += bytes(size - start - len(body))
    return struct.pack("<HHIIIIII", 0x0001, 28, size, len(strings), 0, 0x100 if utf8 else 0, start, 0) + table + body


def resource_map(ids: list[int]) -> bytes:
    return struct.pack("<HHI", 0x0180, 8, 8 + 4 * len(ids)) + b"".join(struct.pack("<I", one) for one in ids)


def element(name: int, attributes: list[tuple[int, int, int]]) -> bytes:
    """attributes: (index of the name, type of the value, value)."""
    ext = struct.pack("<IIHHHHHH", 0xFFFFFFFF, name, 20, 20, len(attributes), 0, 0, 0)
    body = b"".join(struct.pack("<IIIHBBI", 0xFFFFFFFF, one, 0xFFFFFFFF, 8, 0, kind, data) for one, kind, data in attributes)
    return struct.pack("<HHIII", 0x0102, 16, 16 + len(ext) + len(body), 1, 0xFFFFFFFF) + ext + body


def document(chunks: list[bytes]) -> bytes:
    body = b"".join(chunks)
    return struct.pack("<HHI", 0x0003, 8, 8 + len(body)) + body


def manifest(utf8: bool, package: str = "es.electrohobby3d.armor", name: str = "1.2.3", code: int = 7, watch: bool = False, long_name: str = "") -> bytes:
    strings = ["package", "versionCode", "versionName", "manifest", "uses-feature", "name", package, name, "android.hardware.type.watch", long_name or "pad"]
    # attribute names 1 and 2 and 5 have resource ids; "package" (0) has none
    ids = [0, 0x0101021B, 0x0101021C, 0, 0, 0x01010003]
    chunks = [string_pool(strings, utf8), resource_map(ids),
              element(3, [(0, 3, 6), (1, 0x10, code), (2, 3, 7)])]
    if watch:
        chunks.append(element(4, [(5, 3, 8)]))
    chunks.append(element(4, [(5, 0x10, 5)]))
    return document(chunks)


def apk_file(folder: Path, name: str, content: bytes, signed: bool = True, with_manifest: bool = True) -> Path:
    path = folder / name
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        if with_manifest:
            archive.writestr("AndroidManifest.xml", content)
        else:
            archive.writestr("other.txt", b"x")
        if signed:
            buffer.write(MAGIC)
            archive.start_dir = buffer.tell()
    path.write_bytes(buffer.getvalue())
    return path


class ApkInfoTest(unittest.TestCase):
    apk: Any

    @classmethod
    def setUpClass(cls) -> None:
        spec = importlib.util.spec_from_file_location("apk_info_under_test", HERE / "apk_info.py")
        assert spec and spec.loader
        cls.apk = importlib.util.module_from_spec(spec)
        sys.modules["apk_info_under_test"] = cls.apk
        spec.loader.exec_module(cls.apk)

    @classmethod
    def tearDownClass(cls) -> None:
        sys.modules.pop("apk_info_under_test", None)

    def test_both_kinds_of_string_table_are_read(self) -> None:
        for utf8 in (True, False):
            with self.subTest(utf8=utf8):
                found = self.apk.parse_manifest(manifest(utf8))
                self.assertEqual((found.package, found.version_name, found.version_code, found.watch), ("es.electrohobby3d.armor", "1.2.3", 7, False))

    def test_a_watch_is_told_by_its_feature(self) -> None:
        self.assertTrue(self.apk.parse_manifest(manifest(True, watch=True)).watch)

    def test_long_strings_are_read_in_both_tables(self) -> None:
        for utf8, size in ((True, 300), (False, 40000)):
            with self.subTest(utf8=utf8):
                found = self.apk.parse_manifest(manifest(utf8, name="1.2.3", long_name="é" * size))
                self.assertEqual(found.version_name, "1.2.3")
        self.assertEqual(self.apk._strings(string_pool(["é" * 200], True)), ["é" * 200])
        self.assertEqual(self.apk._strings(string_pool(["a" * 40000], False)), ["a" * 40000])

    def test_what_is_not_a_manifest_is_refused(self) -> None:
        for content in (b"", b"short", struct.pack("<HHI", 0x0002, 8, 8) + b"\0" * 8):
            with self.subTest(size=len(content)), self.assertRaises(ValueError):
                self.apk.parse_manifest(content)

    def test_a_chunk_that_runs_past_the_end_or_is_empty_is_refused(self) -> None:
        good = manifest(True)
        with self.assertRaises(ValueError):
            self.apk.parse_manifest(good[:-6])
        with self.assertRaises(ValueError):
            self.apk.parse_manifest(document([struct.pack("<HHI", 0x0102, 8, 4) + b"\0" * 8]))

    def test_a_manifest_without_its_facts_is_refused(self) -> None:
        for content in (manifest(True, package=""), manifest(True, name=""), manifest(True, code=0)):
            with self.subTest(), self.assertRaises(ValueError):
                self.apk.parse_manifest(content)
        with self.assertRaises(ValueError):
            self.apk.parse_manifest(document([string_pool(["a"], True)]))

    def test_a_signed_apk_is_read_and_what_is_not_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            found = self.apk.read_apk(apk_file(folder, "ok.apk", manifest(True)))
            self.assertEqual((found.package, found.version_code), ("es.electrohobby3d.armor", 7))
            for what, path in (("unsigned", apk_file(folder, "u.apk", manifest(True), signed=False)),
                               ("no manifest", apk_file(folder, "n.apk", b"", with_manifest=False)),
                               ("too large", apk_file(folder, "l.apk", bytes(self.apk.MAX_MANIFEST + 1))),
                               ("damaged manifest", apk_file(folder, "d.apk", b"not a manifest at all")),
                               ("missing", folder / "missing.apk")):
                with self.subTest(what), self.assertRaises(ValueError):
                    self.apk.read_apk(path)
            plain = folder / "plain.apk"
            plain.write_bytes(b"this is not a zip file")
            with self.assertRaises(ValueError):
                self.apk.read_apk(plain)

    def test_the_command_line_prints_what_it_reads(self) -> None:
        with tempfile.TemporaryDirectory() as scratch:
            path = apk_file(Path(scratch), "ok.apk", manifest(True))
            out = io.StringIO()
            with mock.patch.object(sys, "argv", ["apk_info.py", str(path)]), contextlib.redirect_stdout(out):
                self.assertEqual(self.apk.main(), 0)
            self.assertIn("1.2.3", out.getvalue())


def valid_manifest(with_app: bool = False) -> dict[str, Any]:
    names = [PACKAGE, PACKAGE + ".sha256", PACKAGE + ".sig2"] + ([APP_FILE] if with_app else [])
    data: dict[str, Any] = {"schema": "armor-update-bundle/1", "ecosystem": "ARMOR", "name": "spring",
                            "files": [{"name": one, "size": 1, "sha256": "a" * 64} for one in names],
                            "components": [{"component": "server", "version": "1.2.3", "package": PACKAGE, "changes": ["one"]}]}
    if with_app:
        data["apps"] = [{"app": "phone", "version": "1.2.3", "version_code": 5, "file": APP_FILE}]
    return data


class FormatBase(unittest.TestCase):
    fmt: Any

    @classmethod
    def setUpClass(cls) -> None:
        spec = importlib.util.spec_from_file_location("armor_update_bundle_under_test", HERE / "armor_update_bundle.py")
        assert spec and spec.loader
        cls.fmt = importlib.util.module_from_spec(spec)
        sys.modules["armor_update_bundle_under_test"] = cls.fmt
        spec.loader.exec_module(cls.fmt)

    @classmethod
    def tearDownClass(cls) -> None:
        sys.modules.pop("armor_update_bundle_under_test", None)

    def parse(self, data: Any) -> dict[str, Any]:
        return self.fmt.parse_manifest(data if isinstance(data, bytes) else json.dumps(data).encode("utf-8"))

    def refused(self, data: Any, code: str = "bundle_bad_format") -> None:
        with self.assertRaises(self.fmt.Rejected) as caught:
            self.parse(data)
        self.assertEqual(caught.exception.code, code)


class BundleFormatTest(FormatBase):
    def test_a_manifest_in_its_exact_shape_is_taken(self) -> None:
        self.assertEqual(self.parse(valid_manifest())["name"], "spring")
        self.assertEqual(self.parse(valid_manifest(True))["apps"][0]["app"], "phone")

    def test_every_departure_from_the_shape_is_refused(self) -> None:
        def edit(change: Any) -> dict[str, Any]:
            data = valid_manifest(True)
            change(data)
            return data

        extra_app = lambda d: d["apps"].extend([{"app": "watch", "version": "1.2.3", "version_code": 5, "file": "apps/armor-app-watch-1.2.3.apk"}] * 2)
        cases = {
            "not json": b"\xff\xfe",
            "not an object": b"[]",
            "other schema": edit(lambda d: d.update(schema="x")),
            "other ecosystem": edit(lambda d: d.update(ecosystem="URTC")),
            "name is a number": edit(lambda d: d.update(name=5)),
            "name leaves its folder": edit(lambda d: d.update(name="../x")),
            "files is not a list": edit(lambda d: d.update(files={})),
            "components is not a list": edit(lambda d: d.update(components={})),
            "apps is not a list": edit(lambda d: d.update(apps={})),
            "too many apps": edit(extra_app),
            "nothing listed": edit(lambda d: d.update(components=[], apps=[])),
            "a file entry is a string": edit(lambda d: d["files"].append("x")),
            "a file is listed twice": edit(lambda d: d["files"].append(dict(d["files"][0]))),
            "a file of another kind": edit(lambda d: d["files"].append({"name": "evil.sh", "size": 1, "sha256": "a" * 64})),
            "a negative size": edit(lambda d: d["files"][0].update(size=-1)),
            "a size that is a flag": edit(lambda d: d["files"][0].update(size=True)),
            "a hash that is not one": edit(lambda d: d["files"][0].update(sha256="zz")),
            "a program that is a string": edit(lambda d: d["components"].append("x")),
            "an unknown program": edit(lambda d: d["components"][0].update(component="toaster")),
            "a program twice": edit(lambda d: d["components"].append(dict(d["components"][0]))),
            "a version that is not one": edit(lambda d: d["components"][0].update(version="x")),
            "a package that is not the one": edit(lambda d: d["components"][0].update(package="packages/other.tgz")),
            "a signature that is not listed": edit(lambda d: d["files"].pop(2)),
            "changes that are not a list": edit(lambda d: d["components"][0].update(changes="x")),
            "too many changes": edit(lambda d: d["components"][0].update(changes=["x"] * 61)),
            "a change that is too long": edit(lambda d: d["components"][0].update(changes=["x" * 401])),
            "a change that is a number": edit(lambda d: d["components"][0].update(changes=[5])),
            "an app that is a string": edit(lambda d: d.update(apps=["x"])),
            "an unknown app": edit(lambda d: d["apps"][0].update(app="tv")),
            "an app twice": edit(lambda d: d.update(apps=[dict(d["apps"][0]), dict(d["apps"][0])])),
            "an app version that is not one": edit(lambda d: d["apps"][0].update(version="1")),
            "an app code of zero": edit(lambda d: d["apps"][0].update(version_code=0)),
            "an app code that is a flag": edit(lambda d: d["apps"][0].update(version_code=True)),
            "an app code past the limit": edit(lambda d: d["apps"][0].update(version_code=2**31)),
            "an app file that is not its own": edit(lambda d: d["apps"][0].update(file="apps/armor-app-phone-9.9.9.apk")),
            "an app file that is not listed": edit(lambda d: d["files"].pop(3)),
            "a file that belongs to no one": edit(lambda d: d["files"].append({"name": "apps/armor-app-watch-1.2.3.apk", "size": 1, "sha256": "b" * 64})),
        }
        for why, data in cases.items():
            with self.subTest(why):
                self.refused(data)

    def test_a_manifest_without_the_apps_key_is_the_old_shape(self) -> None:
        data = valid_manifest()
        self.assertNotIn("apps", data)
        self.assertEqual(self.parse(data)["components"][0]["component"], "server")


def make_tar(name_to_bytes: dict[str, bytes]) -> bytes:
    return tar_of(list(name_to_bytes.items()))


class BundleFilesTest(FormatBase):
    """The same module, now with real tar files on a disk."""

    def setUp(self) -> None:
        self.scratch = tempfile.TemporaryDirectory()
        self.folder = Path(self.scratch.name)

    def tearDown(self) -> None:
        self.scratch.cleanup()

    def write(self, name: str, data: bytes) -> Path:
        path = self.folder / name
        path.write_bytes(data)
        return path

    def test_the_headers_of_a_plain_bundle_pass(self) -> None:
        self.fmt.check_headers(self.write("ok.tar", make_tar({"bundle.json": b"{}", "bundle.json.sig": SIG})))

    def test_the_headers_of_what_is_not_a_plain_bundle_are_refused(self) -> None:
        block = bytearray(tar_of([("bundle.json", b"{}")])[:512])
        garbage = bytearray(block)
        garbage[124:136] = b"zzzzzzzzzzzz"
        many = make_tar({f"packages/armor-server-1.0.{n}.tgz": b"x" for n in range(self.fmt.MAX_MEMBERS + 1)})
        for why, data in (("a link", tar_of([("bundle.json", b"")], kind=tarfile.SYMTYPE, link="/etc")), ("empty", b""), ("a short block", bytes(block[:100])),
                          ("no size", bytes(garbage) + bytes(512)), ("too many", many), ("only the end", bytes(1024))):
            with self.subTest(why), self.assertRaises(self.fmt.Rejected):
                self.fmt.check_headers(self.write("bad.tar", data))

    def test_what_a_package_holds_is_looked_at_without_unpacking(self) -> None:
        good = self.write("good.tgz", tgz_of(["src/a.py", "src/b.py"]))
        self.assertEqual(self.fmt.check_package(good), 6)
        for why, data in (("a parent folder", tgz_of(["a/../b"])), ("an absolute name", tgz_of(["/etc/x"])), ("a back slash", tgz_of(["a\\b"])), ("a drive", tgz_of(["C:x"])),
                          ("a link", tgz_of(["x"], kind=tarfile.SYMTYPE)), ("not a package", b"nothing")):
            with self.subTest(why), self.assertRaises(self.fmt.Rejected) as caught:
                self.fmt.check_package(self.write("bad.tgz", data))
            self.assertEqual(caught.exception.code, "bundle_unsafe_package")
        with mock.patch.object(self.fmt, "MAX_PACKED_FILES", 1), self.assertRaises(self.fmt.Rejected):
            self.fmt.check_package(good)
        with mock.patch.object(self.fmt, "MAX_UNPACKED_BYTES", 4), self.assertRaises(self.fmt.Rejected):
            self.fmt.check_package(good)

    def members(self, with_app: bool = False, package: bytes | None = None) -> dict[str, bytes]:
        package = package if package is not None else tgz_of(["src/a.py"])
        files = {PACKAGE: package, PACKAGE + ".sha256": f"{sha(package)}  x\n".encode("ascii"), PACKAGE + ".sig2": SIG}
        if with_app:
            files[APP_FILE] = b"apk"
        described = valid_manifest(with_app)
        described["files"] = [{"name": name, "size": len(data), "sha256": sha(data)} for name, data in files.items()]
        return {"bundle.json": json.dumps(described).encode("utf-8"), "bundle.json.sig": SIG, **files}

    def open(self, members: dict[str, bytes], signed: Any = None, message: Any = None, **options: Any) -> dict[str, Any]:
        bundle = self.write("b.tar", make_tar(members))
        return self.fmt.open_bundle(bundle, self.folder / "open", signed or (lambda m, s: s == "sig"), message or (lambda c, v, d: b"pkg"), **{"max_bytes": 1 << 20, **options})

    def refused_open(self, code: str, members: dict[str, bytes], **options: Any) -> None:
        with self.assertRaises(self.fmt.Rejected) as caught:
            self.open(members, **options)
        self.assertEqual(caught.exception.code, code)
        self.assertFalse((self.folder / "open").exists(), "a refused bundle leaves nothing")

    def test_a_good_bundle_is_opened_and_its_files_are_left(self) -> None:
        found = self.open(self.members(with_app=True))
        self.assertEqual(found["name"], "spring")
        self.assertEqual(sorted(found["packages"]), ["server"])
        self.assertTrue(found["app_files"]["phone"].is_file())
        self.assertEqual(found["unpacked"], 3)

    def test_what_is_wrong_with_the_file_is_refused_and_nothing_is_left(self) -> None:
        good = self.members()
        self.refused_open("bundle_too_large", good, max_bytes=1)
        self.refused_open("bundle_unsigned", {k: v for k, v in good.items() if k != "bundle.json.sig"})
        self.refused_open("bundle_bad_format", {**good, "bundle.json.sig": bytes(300)})
        self.refused_open("bundle_bad_format", {**good, "evil.sh": b"x"})
        self.refused_open("bundle_content_mismatch", {**good, PACKAGE.replace("1.2.3", "9.9.9"): b"x"})
        self.refused_open("bundle_content_mismatch", {k: v for k, v in good.items() if k != PACKAGE})
        self.refused_open("bundle_bad_signature", good, signed=lambda m, s: False)
        self.refused_open("bundle_bad_signature", good, signed=lambda m, s: m != b"pkg", message=lambda c, v, d: b"pkg")
        with mock.patch.object(self.fmt.shutil, "disk_usage", return_value=mock.Mock(free=0)):
            self.refused_open("bundle_low_disk", good)
        self.refused_open("bundle_low_disk", good, reserve_bytes=1 << 62)

    def test_a_file_that_does_not_match_what_was_signed_is_refused(self) -> None:
        good = self.members()
        changed = dict(good)
        changed[PACKAGE + ".sig2"] = b"sih"        # the same size, another content: the list holds the hash of the original
        self.refused_open("bundle_content_mismatch", changed)
        wrong = self.members()
        listed = json.loads(wrong["bundle.json"])
        listed["files"][1]["sha256"] = sha(b"0" * 60)
        wrong[PACKAGE + ".sha256"] = b"0" * 60
        listed["files"][1]["size"] = 60
        wrong["bundle.json"] = json.dumps(listed).encode("utf-8")
        self.refused_open("bundle_content_mismatch", wrong)

    def test_a_package_that_leaves_its_folder_is_refused(self) -> None:
        self.refused_open("bundle_unsafe_package", self.members(package=tgz_of(["../escape"])))

    def test_a_file_that_is_not_a_tar_or_is_there_twice_is_refused(self) -> None:
        for why, data in (("not a tar", b"x" * 512 + bytes(1024)), ("empty", b"")):
            with self.subTest(why), self.assertRaises(self.fmt.Rejected):
                self.fmt.open_bundle(self.write("n.tar", data), self.folder / "open", lambda m, s: True, lambda c, v, d: b"x", max_bytes=1 << 20)
        twice = tar_of([("bundle.json", b"{}"), ("bundle.json", b"{}")])
        with self.assertRaises(self.fmt.Rejected):
            self.fmt.open_bundle(self.write("t.tar", twice), self.folder / "open", lambda m, s: True, lambda c, v, d: b"x", max_bytes=1 << 20)
        with self.assertRaises(self.fmt.Rejected):
            self.fmt.open_bundle(self.folder / "missing.tar", self.folder / "open", lambda m, s: True, lambda c, v, d: b"x", max_bytes=1 << 20)

    def test_the_folder_to_open_it_in_must_not_be_there(self) -> None:
        (self.folder / "open").mkdir()
        with self.assertRaises(self.fmt.Rejected):
            self.open(self.members())

    def test_a_folder_without_its_signature_is_unsigned(self) -> None:
        with self.assertRaises(self.fmt.Rejected) as caught:
            self.fmt.check_opened(self.folder, lambda m, s: True, lambda c, v, d: b"x")
        self.assertEqual(caught.exception.code, "bundle_unsigned")

    # ---- what the helper does with the file on the machine, with a stand-in for the helper ----------------------------------------------------------

    def agent(self, written: dict[str, str] | None = None, jobs: dict[str, Any] | None = None) -> Any:
        installed = {"server": "1.0.0", "studio": "2.0.0"}
        return types.SimpleNamespace(PREFIX=str(self.folder / "prefix"), MAINT_ENV="env", ORDER=["server", "studio", "ai"], JOBS=jobs or {},
                                     installed_version=lambda component: installed.get(component, ""),
                                     version_key=lambda version: tuple(int(part) for part in version.split(".")),
                                     read_settings=lambda _path: dict(written or {}))

    def test_the_settings_are_read_every_time_and_held_to_their_limits(self) -> None:
        plain = self.fmt.settings(self.agent())
        self.assertFalse(plain["enabled"])
        self.assertEqual((plain["max_mb"], plain["settle_s"], plain["wait_s"]), (300, 20, 60))
        self.assertEqual(plain["upload"], Path(self.folder / "prefix") / "data" / "update-bundle" / "upload.armorbundle")
        chosen = self.fmt.settings(self.agent({"ARMOR_MAINT_BUNDLE": "1", "ARMOR_MAINT_BUNDLE_MAX_MB": "99999", "ARMOR_MAINT_BUNDLE_SETTLE_S": "abc",
                                               "ARMOR_MAINT_BUNDLE_WAIT_S": "0", "ARMOR_MAINT_BUNDLE_UPLOAD": "/somewhere/else.bin"}))
        self.assertEqual((chosen["enabled"], chosen["max_mb"], chosen["settle_s"], chosen["wait_s"], str(chosen["upload"]).replace("\\", "/")), (True, 2048, 20, 1, "/somewhere/else.bin"))

    def test_what_each_program_would_do_is_told_in_the_order_they_are_installed(self) -> None:
        manifest = {"components": [{"component": "ai", "version": "1.0.0"}, {"component": "studio", "version": "1.0.0", "changes": ["x"]}, {"component": "server", "version": "1.2.3"},
                                   {"component": "voice", "version": "1.0.0"}]}
        rows = self.fmt.rows_of(self.agent(), manifest)
        self.assertEqual([(row["component"], row["action"]) for row in rows], [("server", "update"), ("studio", "downgrade"), ("ai", "not_installed")])
        self.assertEqual(rows[1]["changes"], ["x"])
        self.assertEqual(self.fmt.rows_of(self.agent(), {"components": [{"component": "studio", "version": "2.0.0"}]})[0]["action"], "current")

    def test_an_app_is_never_put_back_to_an_older_version(self) -> None:
        agent = self.agent()
        held = Path(agent.PREFIX) / "app-releases"
        held.mkdir(parents=True)
        (held / "phone.apk").write_bytes(b"apk")
        (held / "phone.json").write_text(json.dumps({"version": "1.0.0", "version_code": 3}), encoding="utf-8")
        (held / "watch.apk").write_bytes(b"apk")
        (held / "watch.json").write_text(json.dumps({"version": "1.0.0", "version_code": "three"}), encoding="utf-8")

        def rows(code: int) -> list[dict[str, Any]]:
            return self.fmt.app_rows_of(agent, {"apps": [{"app": "watch", "version": "1.2.3", "version_code": code}, {"app": "phone", "version": "1.2.3", "version_code": code}]})

        self.assertEqual([(row["app"], row["action"], row["installed"]) for row in rows(5)], [("phone", "update", "1.0.0"), ("watch", "update", "")])
        self.assertEqual(rows(3)[0]["action"], "current")
        self.assertEqual(rows(2)[0]["action"], "older")
        self.assertEqual(self.fmt.app_rows_of(agent, {}), [])

    def test_the_apps_are_left_for_the_server_whole_or_not_at_all(self) -> None:
        agent = self.agent()
        opened = Path(agent.PREFIX) / "update-bundle" / "open"
        opened.mkdir(parents=True)
        (opened / "armor-app-phone-1.2.3.apk").write_bytes(b"apk")
        report = {"apps": [{"app": "phone", "version": "1.2.3", "version_code": 5}, {"app": "watch", "version": "1.2.3", "version_code": 5}]}
        self.assertEqual(self.fmt.publish_apps(agent, report), ["watch"])
        self.assertEqual([row["state"] for row in report["apps"]], ["installed", "failed"])
        target = Path(agent.PREFIX) / "app-releases"
        self.assertEqual((target / "phone.apk").read_bytes(), b"apk")
        self.assertEqual(json.loads((target / "phone.json").read_text(encoding="utf-8")), {"version": "1.2.3", "version_code": 5})
        self.assertFalse((target / "watch.apk").exists())
        self.assertEqual(self.fmt.publish_apps(agent, {}), [])

    def test_what_the_screen_shows_is_the_switch_the_plan_that_waits_and_the_last_report(self) -> None:
        enabled = {"ARMOR_MAINT_BUNDLE": "1"}
        running = types.SimpleNamespace(kind="bundle", state="running", view=lambda: {"id": 1})
        agent = self.agent(enabled, {"a": running, "b": types.SimpleNamespace(kind="other", state="running", view=dict)})
        private = self.fmt._private(agent)
        self.assertEqual(oct(private.stat().st_mode & 0o777) if os.name == "posix" else "0o700", "0o700")
        plan = {"plan_id": "p" * 24, "name": "spring", "components": [], "apps": [], "downgrade": False, "installable": True, "created": 1, "expires": 2**40}
        (private / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (private / "report.json").write_text(json.dumps({"state": "done"}), encoding="utf-8")
        shown = self.fmt.view(agent)
        self.assertEqual((shown["enabled"], shown["plan"]["name"], shown["report"], shown["job"], shown["busy"]), (True, "spring", {"state": "done"}, {"id": 1}, True))
        (private / "plan.json").write_text(json.dumps({**plan, "expires": 1}), encoding="utf-8")
        self.assertIsNone(self.fmt.view(agent)["plan"])
        (private / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        off = self.fmt.view(self.agent({}))
        self.assertEqual((off["enabled"], off["plan"], off["job"]), (False, None, None))

    def test_the_file_the_server_left_is_taken_and_removed(self) -> None:
        upload, copy_to = self.folder / "upload.bin", self.folder / "taken.tar"
        upload.write_bytes(b"x" * 10)
        self.fmt.take_upload(upload, copy_to, 100, 0)
        self.assertEqual(copy_to.read_bytes(), b"x" * 10)
        self.assertFalse(upload.exists())
        self.fmt.discard_upload(upload)             # nothing there: nothing happens

    def test_a_file_that_cannot_be_taken_is_refused_and_still_removed_when_it_can_be(self) -> None:
        upload = self.folder / "upload.bin"
        with self.assertRaises(self.fmt.Rejected) as caught:
            self.fmt.take_upload(upload, self.folder / "t1.tar", 100, 0)
        self.assertEqual(caught.exception.code, "bundle_missing")
        upload.write_bytes(b"x" * 10)
        with self.assertRaises(self.fmt.Rejected) as caught:
            self.fmt.take_upload(upload, self.folder / "t2.tar", 5, 0)
        self.assertEqual(caught.exception.code, "bundle_too_large")
        self.assertFalse(upload.exists())
        upload.write_bytes(b"x" * 10)
        with mock.patch.object(self.fmt.shutil, "disk_usage", return_value=mock.Mock(free=0)), self.assertRaises(self.fmt.Rejected) as caught:
            self.fmt.take_upload(upload, self.folder / "t3.tar", 100, 0)
        self.assertEqual(caught.exception.code, "bundle_low_disk")
        upload.write_bytes(b"x" * 10)
        with mock.patch.object(self.fmt.os, "open", side_effect=PermissionError("no")), self.assertRaises(self.fmt.Rejected) as caught:
            self.fmt.take_upload(upload, self.folder / "t4.tar", 100, 0)
        self.assertEqual(caught.exception.code, "bundle_bad_format")

    @unittest.skipUnless(os.name == "posix", "links and hard links as the server could leave them")
    def test_a_link_or_a_second_name_is_not_taken(self) -> None:
        real = self.folder / "real.bin"
        real.write_bytes(b"x")
        link, twin = self.folder / "link.bin", self.folder / "twin.bin"
        link.symlink_to(real)
        os.link(real, twin)
        for why, path in (("a link", link), ("a second name", twin), ("a folder", self.folder)):
            with self.subTest(why), self.assertRaises(self.fmt.Rejected):
                self.fmt.take_upload(path, self.folder / "t.tar", 100, 0)


class MakerTest(unittest.TestCase):
    maker: Any
    saved_env: dict[str, str]
    saved_modules: dict[str, Any]
    tmp: Any

    @classmethod
    def setUpClass(cls) -> None:
        cls.saved_env = dict(os.environ)
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ.update({"ARMOR_PREFIX": str(Path(cls.tmp.name) / "armor"), "ARMOR_MAINT_DATA": str(Path(cls.tmp.name) / "data"), "ARMOR_MAINT_ENV": str(Path(cls.tmp.name) / "m.env")})
        cls.saved_modules = {name: sys.modules.pop(name) for name in MODULES if name in sys.modules}
        spec = importlib.util.spec_from_file_location("update_bundle", HERE / "update_bundle.py")
        assert spec and spec.loader
        cls.maker = importlib.util.module_from_spec(spec)
        sys.modules["update_bundle"] = cls.maker
        spec.loader.exec_module(cls.maker)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()
        os.environ.clear()
        os.environ.update(cls.saved_env)
        for name in MODULES:
            sys.modules.pop(name, None)
        sys.modules.update(cls.saved_modules)

    def setUp(self) -> None:
        self.scratch = tempfile.TemporaryDirectory()
        self.folder = Path(self.scratch.name)

    def tearDown(self) -> None:
        self.scratch.cleanup()

    def package_beside(self, name: str = "armor-server-1.2.3.tgz", data: bytes = b"package", digest: str | None = None) -> Path:
        path = self.folder / name
        path.write_bytes(data)
        (self.folder / (name + ".sha256")).write_text(f"{digest or sha(data)}  {name}\n", encoding="ascii")
        return path

    def test_the_changes_of_a_repository_are_read_from_its_changelog(self) -> None:
        repo = self.folder / "repo"
        repo.mkdir()
        (repo / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n\n- **One** thing\n  goes on here\n* Two\n\n## [1.2.3] - a name\n\n- Three\n\n## [1.0.0]\n\n- Old\n", encoding="utf-8")
        self.assertEqual(self.maker.changes_of(repo, "1.2.3"), ["One thing goes on here", "Two", "Three"])
        (repo / "CHANGELOG.md").write_text("## [Unreleased]\n\n" + "".join(f"- line {n} " + "x" * 500 + "\n" for n in range(80)), encoding="utf-8")
        found = self.maker.changes_of(repo, "1.2.3")
        self.assertEqual(len(found), self.maker.bundle_format.MAX_CHANGES)
        self.assertTrue(all(len(one) == self.maker.bundle_format.MAX_CHANGE_CHARS and one.endswith("...") for one in found))
        (repo / "CHANGELOG.md").write_bytes(b"\xff\xfe\xfa")
        self.assertEqual(self.maker.changes_of(repo, "1.2.3"), [])
        self.assertEqual(self.maker.changes_of(self.folder / "nowhere", "1.2.3"), [])

    def test_the_commit_of_a_repository_is_a_full_hash_or_nothing(self) -> None:
        self.assertEqual(self.maker.commit_of(self.folder / "nowhere"), "")
        with mock.patch.object(self.maker.subprocess, "run", return_value=mock.Mock(stdout="a" * 40 + "\n", returncode=0)):
            self.assertEqual(self.maker.commit_of(self.folder), "a" * 40)
        with mock.patch.object(self.maker.subprocess, "run", return_value=mock.Mock(stdout="zzz\n", returncode=0)):
            self.assertEqual(self.maker.commit_of(self.folder), "")

    def test_the_signature_must_be_one(self) -> None:
        with mock.patch.object(self.maker.packager, "run_signer", return_value="AB" * 64):
            self.assertEqual(self.maker.signature_of(["x"], "m"), "ab" * 64)
        with mock.patch.object(self.maker.packager, "run_signer", return_value="short"), self.assertRaises(SystemExit):
            self.maker.signature_of(["x"], "m")

    def test_a_package_that_is_given_is_checked_before_it_is_taken(self) -> None:
        stage = self.folder / "stage"
        stage.mkdir()
        found = self.maker.copy_given(self.package_beside(), stage, ["x"])
        self.assertEqual(found[1:3], ("server", "1.2.3"))
        self.assertTrue((stage / "armor-server-1.2.3.tgz.sha256").is_file())
        for why, path in (("a name that is not a package", self.package_beside("whatever.tgz")), ("a program that does not exist", self.package_beside("armor-toaster-1.2.3.tgz")),
                          ("a hash that is not its own", self.package_beside("armor-ai-1.2.3.tgz", digest="0" * 64))):
            with self.subTest(why), self.assertRaises(SystemExit):
                self.maker.copy_given(path, stage, ["x"])
        lonely = self.folder / "armor-studio-1.2.3.tgz"
        lonely.write_bytes(b"x")
        with self.assertRaises(SystemExit):
            self.maker.copy_given(lonely, stage, ["x"])

    def test_an_app_that_is_given_is_read_from_its_file(self) -> None:
        def given(name: str, content: bytes, signed: bool = True, digest: str | None = None) -> Path:
            path = apk_file(self.folder, name, content, signed=signed)
            (self.folder / (name + ".sha256")).write_text(f"{digest or sha(path.read_bytes())}  {name}\n", encoding="ascii")
            return path

        entry, data = self.maker.app_of(given("phone.apk", manifest(True)))
        self.assertEqual((entry["app"], entry["version"], entry["version_code"], entry["file"]), ("phone", "1.2.3", 7, "apps/armor-app-phone-1.2.3.apk"))
        self.assertTrue(data.endswith(MAGIC + data[-22:]) or MAGIC in data)
        self.assertEqual(self.maker.app_of(given("watch.apk", manifest(True, watch=True)))[0]["app"], "watch")
        lonely = apk_file(self.folder, "lonely.apk", manifest(True))
        for why, path in (("no .sha256", lonely), ("not its hash", given("h.apk", manifest(True), digest="0" * 64)), ("not an APK", given("n.apk", b"nonsense")),
                          ("unsigned", given("u.apk", manifest(True), signed=False)), ("another app", given("o.apk", manifest(True, package="com.example.other"))),
                          ("a version that is not a release", given("v.apk", manifest(True, name="1.2.3-beta")))):
            with self.subTest(why), self.assertRaises(SystemExit):
                self.maker.app_of(path)

    def make(self, name: str = "spring", components: list[str] | None = None, packages: list[Path] | None = None, apks: list[Path] | None = None, public: str = "k") -> Path:
        def signer(_signer: list[str], arguments: list[str]) -> str:
            return public if arguments == ["--public"] else "c" * 128

        with mock.patch.object(self.maker.packager, "run_signer", side_effect=signer), mock.patch.object(self.maker.packager, "trusted_key", return_value="k"):
            return self.maker.make(name, self.folder / "work", self.folder / "out", ["x"], components or [], packages or [], apks)

    def test_a_bundle_that_cannot_be_made_is_not_started(self) -> None:
        package = self.package_beside()
        out = self.folder / "out"
        out.mkdir()
        (out / "armor-bundle-taken.tar").write_bytes(b"x")
        for why, call in (("a name with a slash", lambda: self.make(name="a/b")), ("a key that is not trusted", lambda: self.make(packages=[package], public="other")),
                          ("nothing to put in", lambda: self.make()), ("a name already taken", lambda: self.make(name="taken", packages=[package])),
                          ("an unknown program", lambda: self.make(components=["toaster"]))):
            with self.subTest(why), self.assertRaises(SystemExit):
                call()

    def test_a_program_given_twice_is_refused(self) -> None:
        def sign(package: Path, *_rest: Any) -> None:
            package.with_name(package.name + ".sig2").write_bytes(b"s")

        with mock.patch.object(self.maker.packager, "sign_package", side_effect=sign), self.assertRaises(SystemExit) as caught:
            self.make(packages=[self.package_beside(), self.package_beside("armor-server-1.2.4.tgz")])
        self.assertIn("twice", str(caught.exception))

    def test_an_app_given_twice_is_refused(self) -> None:
        def given(name: str) -> Path:
            path = apk_file(self.folder, name, manifest(True))
            (self.folder / (name + ".sha256")).write_text(f"{sha(path.read_bytes())}  {name}\n", encoding="ascii")
            return path

        with self.assertRaises(SystemExit) as caught:
            self.make(apks=[given("a.apk"), given("b.apk")])
        self.assertIn("twice", str(caught.exception))

    def test_a_bundle_that_would_be_refused_by_the_machine_is_not_left(self) -> None:
        with mock.patch.object(self.maker, "check", side_effect=self.maker.bundle_format.Rejected("bundle_bad_format", "no")), self.assertRaises(SystemExit):
            self.make(apks=[self.apk_given()])
        self.assertEqual(list((self.folder / "out").glob("*")), [])

    def apk_given(self) -> Path:
        path = apk_file(self.folder, "g.apk", manifest(True))
        (self.folder / "g.apk.sha256").write_text(f"{sha(path.read_bytes())}  g.apk\n", encoding="ascii")
        return path

    def test_a_bundle_of_one_app_is_written_with_its_hash(self) -> None:
        with mock.patch.object(self.maker, "check", return_value={}):
            target = self.make(apks=[self.apk_given()])
        self.assertTrue(target.is_file())
        with tarfile.open(target) as tar:
            self.assertEqual(tar.getnames()[:2], ["bundle.json", "bundle.json.sig"])
            described = json.loads(tar.extractfile("bundle.json").read())  # type: ignore[union-attr]
        self.assertEqual(described["apps"][0]["app"], "phone")
        self.assertEqual(described["components"], [])
        self.assertTrue(target.with_name(target.name + ".sha256").read_text(encoding="ascii").startswith(sha(target.read_bytes())))

    def test_the_command_line_checks_and_makes(self) -> None:
        found = {"name": "spring", "components": [{"component": "server", "version": "1.2.3"}], "apps": [{"app": "phone", "version": "1.2.3", "version_code": 5}]}
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(self.maker, "check", return_value=found), mock.patch.object(self.maker.packager, "trusted_key", return_value="k"), contextlib.redirect_stdout(out):
            self.assertEqual(self.maker.main(["verify", str(self.folder / "x.tar")]), 0)
        self.assertIn("BUNDLE=OK spring", out.getvalue())
        self.assertIn("app phone 1.2.3 (5)", out.getvalue())
        refused = self.maker.bundle_format.Rejected("bundle_bad_signature", "no")
        with mock.patch.object(self.maker, "check", side_effect=refused), mock.patch.object(self.maker.packager, "trusted_key", return_value="k"), contextlib.redirect_stderr(err):
            self.assertEqual(self.maker.main(["verify", str(self.folder / "x.tar")]), 1)
        self.assertIn("BUNDLE=REFUSED", err.getvalue())
        with self.assertRaises(SystemExit):
            self.maker.main(["make", "--name", "n", "--component", "server", "--key", str(self.folder / "nokey.pem")])
        with mock.patch.object(self.maker.packager, "find_signer", return_value=None), self.assertRaises(SystemExit):
            self.maker.main(["make", "--name", "n", "--component", "server"])
        target = self.folder / "armor-bundle-n.tar"
        target.with_name(target.name + ".sha256").write_text("ab  x\n", encoding="ascii")
        key = self.folder / "key.pem"
        key.write_text("k", encoding="ascii")
        out = io.StringIO()
        with mock.patch.object(self.maker.packager, "find_signer", return_value=["x"]), mock.patch.object(self.maker, "make", return_value=target), contextlib.redirect_stdout(out):
            self.assertEqual(self.maker.main(["make", "--name", "n", "--component", "server", "--out", str(self.folder), "--key", str(key)]), 0)
        self.assertIn("ab", out.getvalue())


if __name__ == "__main__":
    unittest.main()
