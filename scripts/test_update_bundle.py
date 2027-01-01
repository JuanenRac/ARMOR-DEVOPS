#!/usr/bin/env python3
# ARMOR-DEVOPS - tests of the update from one signed file: how the file is made (scripts/update_bundle.py), what is refused, what the maintenance helper says it would
# change, how it installs it and how everything goes back (scripts/armor_update_bundle.py).
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
# Nothing real is touched: a temporary prefix, stand-ins for systemctl, systemd-run and the health address, and a throwaway key made with openssl. Needs Linux, macOS or WSL.
from __future__ import annotations

import hashlib
import http.client
import http.server
import importlib.util
import io
import json
import os
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
TOKEN = "b" * 32
MODULES = ("armor_maintenance_agent", "armor_update_bundle", "package_component", "apk_info", "update_bundle")

SIGNER = """import os, subprocess, sys, tempfile
key = os.environ["TEST_SIGNING_KEY"]
if sys.argv[1] == "--public":
    der = subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-outform", "DER"], check=True, capture_output=True).stdout
    print(der[-32:].hex())
else:
    with tempfile.NamedTemporaryFile(delete=False) as message:
        message.write(sys.argv[2].encode())
    print(subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey", key, "-in", message.name], check=True, capture_output=True).stdout.hex())
    os.unlink(message.name)
"""


def tgz(files: dict[str, bytes], link: str = "") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        if link:
            info = tarfile.TarInfo(link)
            info.type, info.linkname = tarfile.SYMTYPE, "/etc"
            tar.addfile(info)
    return buffer.getvalue()


def plain_tar(members: list[tuple[str, bytes]], extra: list[tarfile.TarInfo] | None = None) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for name, content in members:
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        for info in extra or []:
            tar.addfile(info)
    return buffer.getvalue()


def read_tar(data: bytes) -> list[tuple[str, bytes]]:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        return [(member.name, tar.extractfile(member).read()) for member in tar.getmembers()]      # type: ignore[union-attr]


def apk(version: str, code: int, watch: bool = False, package: str = "es.electrohobby3d.armor", signed: bool = True) -> bytes:
    """A zip with a compiled manifest and the mark of an APK signing block before its list of files."""
    def chunk(kind: int, head: bytes, body: bytes) -> bytes:
        return struct.pack("<HHI", kind, 8 + len(head), 8 + len(head) + len(body)) + head + body

    strings = ["versionCode", "versionName", "name", "package", "manifest", "uses-feature", package, version, "android.hardware.type.watch"]
    data, offsets = b"", []
    for one in strings:
        offsets.append(len(data))
        data += struct.pack("<H", len(one)) + one.encode("utf-16-le") + b"\0\0"
    data += bytes(-len(data) % 4)
    pool = chunk(0x0001, struct.pack("<IIIII", len(strings), 0, 0, 28 + 4 * len(strings), 0), struct.pack(f"<{len(strings)}I", *offsets) + data)
    ids = chunk(0x0180, b"", struct.pack("<III", 0x0101021B, 0x0101021C, 0x01010003))

    def attribute(name: int, kind: int, value: int) -> bytes:
        return struct.pack("<IIIHBBI", 0xFFFFFFFF, name, value if kind == 3 else 0xFFFFFFFF, 8, 0, kind, value)

    def element(name: int, attributes: list[bytes]) -> bytes:
        return chunk(0x0102, struct.pack("<II", 1, 0xFFFFFFFF), struct.pack("<IIHHHHHH", 0xFFFFFFFF, name, 20, 20, len(attributes), 0, 0, 0) + b"".join(attributes))

    body = pool + ids + element(4, [attribute(0, 0x10, code), attribute(1, 3, 7), attribute(3, 3, 6)]) + (element(5, [attribute(2, 3, 8)]) if watch else b"")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("AndroidManifest.xml", struct.pack("<HHI", 0x0003, 8, 8 + len(body)) + body)
        start = buffer.tell()
    whole = buffer.getvalue()
    if not signed:
        return whole
    end = len(whole) - 22
    return whole[:start] + b"APK Sig Block 42" + whole[start:end + 16] + struct.pack("<I", start + 16) + whole[end + 20:]


class Health(http.server.BaseHTTPRequestHandler):
    # decides, each time it is asked, whether the server answers well
    well: Any = None

    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        body = b'{"ok":true}' if Health.well() else b'{"ok":false}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str) -> None:
        super().__init__("localhost")
        self.path_ = path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.path_)


@unittest.skipIf(os.name != "posix" or not shutil.which("openssl"), "needs Linux, macOS or WSL with openssl")
class UpdateBundleTest(unittest.TestCase):
    agent: Any
    bundle: Any
    maker: Any
    tmp: Any
    root: Path
    prefix: Path
    maint_env: Path
    down: Path
    calls: Path
    httpd: Any
    saved_env: dict[str, str]
    saved_modules: dict[str, Any]
    public: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.saved_env = dict(os.environ)
        cls.tmp = tempfile.TemporaryDirectory()
        root = cls.root = Path(cls.tmp.name)
        cls.prefix = root / "armor"
        cls.prefix.mkdir()
        tools = root / "tools"
        tools.mkdir()
        cls.calls = root / "systemctl.log"
        cls.down = root / "down"
        cls.down.mkdir()
        # a stand-in systemctl: it records what it is asked; a unit is active unless there is a file with its name in `down`
        fake = tools / "systemctl"
        fake.write_text(f'#!/bin/sh\necho "$@" >> "{cls.calls}"\nif [ "$1" = "is-active" ]; then if [ -e "{cls.down}/$2" ]; then echo failed; else echo active; fi; fi\nexit 0\n', encoding="utf-8")
        run = tools / "systemd-run"
        run.write_text(f'#!/bin/sh\necho "systemd-run $@" >> "{cls.calls}"\nexit 0\n', encoding="utf-8")
        for script in (fake, run):
            script.chmod(script.stat().st_mode | stat.S_IEXEC)
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Health)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.maint_env = root / "armor.maint.env"
        for name in ("releases", "other"):
            subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", str(root / f"{name}.pem")], check=True, capture_output=True)
        (root / "signer.py").write_text(SIGNER, encoding="utf-8")
        os.environ.update({"ARMOR_PREFIX": str(cls.prefix), "ARMOR_SYSTEMCTL": str(fake), "ARMOR_HEALTH_URL": f"http://127.0.0.1:{cls.httpd.server_address[1]}/healthz",
                           "ARMOR_MAINT_DATA": str(root / "data"), "ARMOR_MAINT_ENV": str(cls.maint_env), "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
                           "TEST_SIGNING_KEY": str(root / "releases.pem")})
        cls.saved_modules = {name: sys.modules.pop(name) for name in MODULES if name in sys.modules}       # other tests keep theirs
        spec = importlib.util.spec_from_file_location("update_bundle", HERE / "update_bundle.py")
        assert spec and spec.loader
        cls.maker = importlib.util.module_from_spec(spec)
        sys.modules["update_bundle"] = cls.maker
        spec.loader.exec_module(cls.maker)
        cls.agent, cls.bundle = cls.maker.agent, cls.maker.bundle_format
        cls.public = cls.maker.packager.run_signer(cls.signer(), ["--public"])
        cls.agent.PACKAGE_PUBLIC_KEY = cls.public                           # the tests trust their own throwaway key
        cls.maker.packager.trusted_key = lambda: cls.public

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.tmp.cleanup()
        os.environ.clear()
        os.environ.update(cls.saved_env)
        for name in MODULES:
            sys.modules.pop(name, None)
        sys.modules.update(cls.saved_modules)

    @classmethod
    def signer(cls) -> list[str]:
        return [sys.executable, str(cls.root / "signer.py")]

    def setUp(self) -> None:
        deadline = time.time() + 30
        while any(job.state == "running" for job in self.agent.JOBS.values()) and time.time() < deadline:
            time.sleep(0.1)
        self.agent.JOBS.clear()
        for entry in self.prefix.iterdir():
            if entry.is_symlink():
                entry.unlink()
            else:
                shutil.rmtree(entry)
        for entry in self.down.iterdir():
            entry.unlink()
        Health.well = lambda: True
        os.environ["TEST_SIGNING_KEY"] = str(self.root / "releases.pem")
        self.calls.write_text("", encoding="utf-8")
        self.agent.DISK_USAGE = lambda path: type("Usage", (), {"free": 10**12})()
        self.write_settings()
        release = self.prefix / "releases" / "20260101-000000"
        self.put(release / "server" / "package.json", '{"version": "0.5.4"}')
        self.put(release / "server" / "dist" / "server.mjs", "old server")
        self.put(release / "studio" / "dist" / "version.json", '{"version": "0.7.1"}')
        (self.prefix / "current").symlink_to(release)
        self.put(self.prefix / "apps" / "ARMOR-NETWORK" / "armor.project.json", '{"version": "0.0.6"}')
        self.put(self.prefix / "apps" / "ARMOR-NETWORK" / "src" / "armor_network" / "__init__.py", '__version__ = "0.0.6"\n')
        (self.prefix / "data" / "update-bundle").mkdir(parents=True)

    def put(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def write_settings(self, enabled: str = "1", extra: str = "") -> None:
        self.maint_env.write_text(f"ARMOR_MAINT_BUNDLE={enabled}\nARMOR_MAINT_BUNDLE_SETTLE_S=0\nARMOR_MAINT_BUNDLE_WAIT_S=1\nARMOR_MAINT_MIN_FREE_MB=0\n{extra}", encoding="utf-8")

    # ---- making files ----
    def package(self, folder: Path, component: str, version: str, files: dict[str, bytes] | None = None, link: str = "") -> Path:
        if files is None:
            if component == "server":
                files = {"server/dist/server.mjs": b"new server", "server/package.json": json.dumps({"version": version}).encode()}
            elif component == "studio":
                files = {"studio/dist/version.json": json.dumps({"version": version}).encode(), "studio/dist/index.html": b"new"}
            else:
                files = {"armor.project.json": json.dumps({"version": version}).encode(), "src/armor_network/__init__.py": f'__version__ = "{version}"\n'.encode()}
        data = tgz(files, link)
        path = folder / f"armor-{component}-{version}.tgz"
        path.write_bytes(data)
        (folder / (path.name + ".sha256")).write_text(f"{hashlib.sha256(data).hexdigest()}  {path.name}\n", encoding="ascii")
        return path

    def make(self, programs: dict[str, str], name: str = "spring", **options: Any) -> Path:
        work = Path(tempfile.mkdtemp(dir=self.root))
        workspace = work / "repos"
        self.put(workspace / "ARMOR-SERVER" / "CHANGELOG.md", "# Changelog\n\n## [Unreleased]\n\n- **A new thing** the server does.\n\n## [0.0.1] - old\n\n- old\n")
        packages = [self.package(work, component, version, **options) for component, version in programs.items()]
        return self.maker.make(name, workspace, work / "out", self.signer(), [], packages)

    def apk_file(self, data: bytes) -> Path:
        path = Path(tempfile.mkdtemp(dir=self.root)) / "app-release.apk"
        path.write_bytes(data)
        (path.parent / (path.name + ".sha256")).write_text(f"{hashlib.sha256(data).hexdigest()} *{path.name}\n", encoding="ascii")
        return path

    def make_with_apps(self, programs: dict[str, str], apps: list[bytes], **options: Any) -> Path:
        work = Path(tempfile.mkdtemp(dir=self.root))
        packages = [self.package(work, component, version, **options) for component, version in programs.items()]
        return self.maker.make("apps", work / "repos", work / "out", self.signer(), [], packages, [self.apk_file(data) for data in apps])

    def held(self) -> dict[str, bytes]:
        folder = self.prefix / "app-releases"
        return {path.stem: path.read_bytes() for path in folder.glob("*.apk")} if folder.is_dir() else {}

    def upload(self, data: bytes) -> None:
        (self.prefix / "data" / "update-bundle" / "upload.armorbundle").write_bytes(data)

    def refused(self, call: Any) -> str:
        with self.assertRaises(self.agent.Refused) as context:
            call()
        return str(context.exception.code)

    def look(self, file: Path) -> dict[str, Any]:
        self.upload(file.read_bytes())
        return self.bundle.plan(self.agent)

    def run_install(self, plan: dict[str, Any], **extra: Any) -> dict[str, Any]:
        job = self.bundle.install(self.agent, {"plan_id": plan["plan_id"], **extra})
        deadline = time.time() + 60
        while job.state == "running" and time.time() < deadline:
            time.sleep(0.1)
        self.assertNotEqual(job.state, "running", "the job did not finish")
        return json.loads((self.prefix / "update-bundle" / "report.json").read_text(encoding="utf-8"))

    def versions(self) -> dict[str, str]:
        return {component: self.agent.installed_version(component) for component in ("server", "studio", "network")}

    OLD = {"server": "0.5.4", "studio": "0.7.1", "network": "0.0.6"}
    NEW = {"server": "0.5.5", "studio": "0.7.2", "network": "0.0.7"}

    # ---- the file ----
    def test_a_bundle_that_is_made_passes_its_own_checks_and_carries_the_changes(self) -> None:
        file = self.make(self.NEW)
        found = self.maker.check(file, self.public, 100)
        self.assertEqual({item["component"]: item["version"] for item in found["components"]}, self.NEW)
        server = next(item for item in found["components"] if item["component"] == "server")
        self.assertEqual(server["changes"], ["A new thing the server does."])
        self.assertTrue(file.with_name(file.name + ".sha256").is_file())

    def test_a_bundle_is_never_written_over(self) -> None:
        file = self.make({"server": "0.5.5"})
        with self.assertRaises(SystemExit):
            self.maker.make("spring", self.root, file.parent, self.signer(), [], [self.package(self.root, "server", "0.5.5")])

    def test_another_key_makes_nothing(self) -> None:
        os.environ["TEST_SIGNING_KEY"] = str(self.root / "other.pem")
        with self.assertRaises(SystemExit):
            self.make({"server": "0.5.5"})

    def assert_refused(self, data: bytes, code: str) -> None:
        self.upload(data)
        self.assertEqual(self.refused(lambda: self.bundle.plan(self.agent)), code)
        private = self.prefix / "update-bundle"
        self.assertFalse((private / "open").exists(), "something of a refused file was left")
        self.assertFalse((private / "plan.json").exists())
        self.assertFalse((private / "incoming.tar").exists())
        self.assertFalse((self.prefix / "data" / "update-bundle" / "upload.armorbundle").exists())
        self.assertEqual(self.versions(), self.OLD)

    def test_without_a_signature_nothing_is_taken(self) -> None:
        members = [item for item in read_tar(self.make(self.NEW).read_bytes()) if item[0] != "bundle.json.sig"]
        self.assert_refused(plain_tar(members), "bundle_unsigned")

    def test_a_signature_of_another_key_is_refused_even_with_the_override_of_the_releases(self) -> None:
        members = dict(read_tar(self.make(self.NEW).read_bytes()))
        os.environ["TEST_SIGNING_KEY"] = str(self.root / "other.pem")
        message = self.bundle.signed_message(members["bundle.json"]).decode()
        members["bundle.json.sig"] = self.maker.signature_of(self.signer(), message).encode()
        self.write_settings(extra="ARMOR_MAINT_ALLOW_UNSIGNED=1\n")
        self.assert_refused(plain_tar(list(members.items())), "bundle_bad_signature")

    def test_a_changed_list_is_refused(self) -> None:
        members = dict(read_tar(self.make(self.NEW).read_bytes()))
        members["bundle.json"] = members["bundle.json"].replace(b"0.5.5", b"0.5.6")
        self.assert_refused(plain_tar(list(members.items())), "bundle_bad_signature")

    def test_a_changed_package_is_refused(self) -> None:
        members = dict(read_tar(self.make(self.NEW).read_bytes()))
        name = "packages/armor-server-0.5.5.tgz"
        members[name] = members[name][:-1] + bytes([members[name][-1] ^ 1])
        self.assert_refused(plain_tar(list(members.items())), "bundle_content_mismatch")

    def test_links_other_names_and_extra_files_are_refused(self) -> None:
        good = read_tar(self.make(self.NEW).read_bytes())
        link = tarfile.TarInfo("packages/armor-voice-1.0.0.tgz")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        self.assert_refused(plain_tar(good, [link]), "bundle_bad_format")
        for name in ("../escape", "/etc/passwd", "packages/../../escape", "notes.txt"):
            self.assert_refused(plain_tar([*good, (name, b"x")]), "bundle_bad_format")
        self.assert_refused(plain_tar([*good, good[0]]), "bundle_bad_format")
        self.assert_refused(plain_tar([*good, ("packages/armor-voice-1.0.0.tgz", b"x")]), "bundle_content_mismatch")

    def test_what_is_not_a_tar_or_is_too_large_is_refused(self) -> None:
        self.assert_refused(b"this is not a bundle" * 100, "bundle_bad_format")
        self.assert_refused(b"", "bundle_bad_format")
        self.write_settings(extra="ARMOR_MAINT_BUNDLE_MAX_MB=1\n")
        self.assert_refused(bytes(2 * 1048576), "bundle_too_large")

    def test_a_signed_package_that_holds_a_link_or_leaves_its_folder_is_refused(self) -> None:
        with self.assertRaises(SystemExit):                                         # the maker refuses it first
            self.make({"server": "0.5.5"}, link="server/dist/link")
        with self.assertRaises(SystemExit):
            self.make({"server": "0.5.5"}, name="out", files={"../outside": b"x"})
        self.assertFalse((self.root / "outside").exists())

    def test_no_room_on_the_disk_refuses_it(self) -> None:
        self.maint_env.write_text("ARMOR_MAINT_BUNDLE=1\nARMOR_MAINT_MIN_FREE_MB=9999999\n", encoding="utf-8")
        self.assert_refused(self.make(self.NEW).read_bytes(), "bundle_low_disk")

    def test_a_link_where_the_upload_should_be_is_not_followed(self) -> None:
        secret = self.root / "secret"
        secret.write_bytes(b"keep me")
        (self.prefix / "data" / "update-bundle" / "upload.armorbundle").symlink_to(secret)
        self.assertEqual(self.refused(lambda: self.bundle.plan(self.agent)), "bundle_bad_format")
        self.assertEqual(secret.read_bytes(), b"keep me")

    def test_it_is_off_unless_the_settings_file_says_so(self) -> None:
        self.write_settings(enabled="0")
        self.upload(self.make(self.NEW).read_bytes())
        self.assertEqual(self.refused(lambda: self.bundle.plan(self.agent)), "bundle_off")
        self.assertFalse((self.prefix / "data" / "update-bundle" / "upload.armorbundle").exists())
        self.assertEqual(self.refused(lambda: self.bundle.install(self.agent, {"plan_id": "0" * 24})), "bundle_off")
        self.assertFalse(self.bundle.view(self.agent)["enabled"])

    # ---- the look ----
    def test_the_look_says_what_would_change_and_installs_nothing(self) -> None:
        plan = self.look(self.make({**self.NEW, "voice": "1.0.0"}))
        actions = {row["component"]: row["action"] for row in plan["components"]}
        self.assertEqual(actions, {"server": "update", "studio": "update", "network": "update", "voice": "not_installed"})
        self.assertFalse(plan["downgrade"])
        self.assertTrue(plan["installable"])
        self.assertEqual(self.versions(), self.OLD)
        self.assertEqual(self.calls.read_text(encoding="utf-8").count("restart"), 0)
        self.assertEqual(self.bundle.view(self.agent)["plan"]["plan_id"], plan["plan_id"])

    # ---- installing ----
    def test_it_installs_every_program_and_reports_it(self) -> None:
        plan = self.look(self.make(self.NEW))
        report = self.run_install(plan)
        self.assertEqual(report["state"], "done", report)
        self.assertEqual(self.versions(), self.NEW)
        self.assertEqual({row["state"] for row in report["components"]}, {"installed"})
        self.assertIsNone(self.bundle.view(self.agent)["plan"])
        self.assertFalse((self.prefix / "update-bundle" / "journal.json").exists())
        self.assertEqual(self.refused(lambda: self.bundle.install(self.agent, {"plan_id": plan["plan_id"]})), "plan_changed")

    def test_another_identifier_or_a_machine_that_changed_since_the_look_installs_nothing(self) -> None:
        plan = self.look(self.make(self.NEW))
        self.assertEqual(self.refused(lambda: self.bundle.install(self.agent, {"plan_id": "0" * 24})), "plan_changed")
        self.put(self.prefix / "apps" / "ARMOR-NETWORK" / "armor.project.json", '{"version": "0.0.8"}')
        self.assertEqual(self.refused(lambda: self.bundle.install(self.agent, {"plan_id": plan["plan_id"]})), "plan_changed")

    def test_a_server_that_does_not_answer_afterwards_takes_everything_back(self) -> None:
        # the server is well until Studio, which goes in after it, is the new one: only the final look sees it
        Health.well = lambda: self.agent.installed_version("studio") != "0.7.2"
        report = self.run_install(self.look(self.make(self.NEW)))
        self.assertEqual(report["state"], "rolled_back", report)
        self.assertEqual(report["error"], "unhealthy")
        self.assertIn("armor-server", report["detail"])
        self.assertEqual(self.versions(), self.OLD)
        self.assertEqual({row["state"] for row in report["components"]}, {"rolled_back"})
        self.assertEqual((self.prefix / "current" / "server" / "dist" / "server.mjs").read_text(encoding="utf-8"), "old server")
        undone = [folder for folder in (self.prefix / "releases").iterdir() if (folder / self.agent.FAILED_MARK).exists()]
        self.assertTrue(undone)                                            # "go back" never picks what was undone
        self.assertNotIn((self.prefix / "current").resolve(), [folder.resolve() for folder in undone])

    def test_a_service_that_fails_in_the_middle_takes_back_what_went_in_before(self) -> None:
        # the network watcher stops as soon as its new files are in
        fake = self.root / "tools" / "systemctl"
        original = fake.read_text(encoding="utf-8")
        marker = self.prefix / "apps" / "ARMOR-NETWORK" / "armor.project.json"
        fake.write_text(original.replace("#!/bin/sh\n", f'#!/bin/sh\nif [ "$1" = "is-active" ] && [ "$2" = "armor-network" ] && grep -q 0.0.7 "{marker}"; then echo failed; exit 0; fi\n'), encoding="utf-8")
        self.addCleanup(fake.write_text, original, encoding="utf-8")
        report = self.run_install(self.look(self.make(self.NEW)))
        self.assertEqual(report["state"], "rolled_back", report)
        self.assertEqual(self.versions(), self.OLD)

    def test_a_service_that_was_already_down_does_not_undo_the_update(self) -> None:
        (self.down / "armor-studio").write_text("", encoding="utf-8")
        report = self.run_install(self.look(self.make({"server": "0.5.5"})))
        self.assertEqual(report["state"], "done", report)

    def test_when_going_back_is_not_enough_it_says_so_and_keeps_the_copies(self) -> None:
        asked = iter([True, True])                                      # well before the update and while the server goes in, never again
        Health.well = lambda: next(asked, False)
        report = self.run_install(self.look(self.make(self.NEW)))
        self.assertEqual(report["state"], "rollback_failed", report)
        self.assertEqual(self.versions(), self.OLD)

    def test_an_older_version_needs_to_be_confirmed(self) -> None:
        plan = self.look(self.make({"network": "0.0.5"}))
        self.assertTrue(plan["downgrade"])
        self.assertEqual(self.refused(lambda: self.bundle.install(self.agent, {"plan_id": plan["plan_id"]})), "downgrade_not_confirmed")
        self.assertEqual(self.versions(), self.OLD)
        report = self.run_install(plan, downgrade_confirmed=True)
        self.assertEqual(report["state"], "done", report)
        self.assertEqual(self.versions()["network"], "0.0.5")

    def test_the_versions_that_are_there_are_not_installed_again(self) -> None:
        plan = self.look(self.make(self.OLD))
        self.assertFalse(plan["installable"])
        self.assertEqual(self.refused(lambda: self.bundle.install(self.agent, {"plan_id": plan["plan_id"]})), "nothing_to_install")

    def test_one_at_a_time(self) -> None:
        plan = self.look(self.make(self.NEW))
        job = self.agent.Job("update", [("a", "a")])
        self.agent.remember(job)
        self.assertEqual(self.refused(lambda: self.bundle.install(self.agent, {"plan_id": plan["plan_id"]})), "busy")
        self.upload(b"x")
        self.assertEqual(self.refused(lambda: self.bundle.plan(self.agent)), "busy")
        job.finish()

    def test_a_run_that_was_cut_is_undone_when_the_helper_starts(self) -> None:
        private = self.prefix / "update-bundle"
        private.mkdir()
        entry = self.bundle.take_backup(self.agent, "network")
        self.put(self.prefix / "apps" / "ARMOR-NETWORK" / "armor.project.json", '{"version": "0.0.7"}')
        (private / "journal.json").write_text(json.dumps({"phase": "installing", "at": int(time.time()), "before": ["armor-network"], "entries": [entry]}), encoding="utf-8")
        (private / "report.json").write_text(json.dumps({"name": "spring", "state": "installing", "components": [{"component": "network", "state": "installing"}]}), encoding="utf-8")
        self.assertEqual(self.bundle.recover(self.agent), "rolled_back")
        self.assertEqual(self.versions(), self.OLD)
        self.assertEqual(self.bundle.view(self.agent)["report"]["error"], "run_interrupted")
        self.assertEqual(self.bundle.recover(self.agent), "")

    def cut_while_restarting(self, boot: str) -> Path:
        private = self.prefix / "update-bundle"
        private.mkdir()
        boot_file = self.root / "boot_id"
        boot_file.write_text("this-start\n", encoding="ascii")
        os.environ["ARMOR_BOOT_ID_FILE"] = str(boot_file)
        self.addCleanup(lambda: os.environ.pop("ARMOR_BOOT_ID_FILE", None))
        (private / "journal.json").write_text(json.dumps({"phase": "restarting_helper", "at": int(time.time()), "boot": boot, "before": [], "entries": []}), encoding="utf-8")
        (private / "report.json").write_text(json.dumps({"name": "spring", "state": "restarting_helper", "components": []}), encoding="utf-8")
        return private / "journal.json"

    def test_a_restart_of_the_machine_while_the_helper_is_watched_closes_the_run(self) -> None:
        journal = self.cut_while_restarting("another-start")
        self.assertEqual(self.bundle.recover(self.agent), "done")          # the watcher did not outlive the machine
        self.assertFalse(journal.exists())

    def test_a_watcher_that_disappears_is_not_waited_for_for_ever(self) -> None:
        original = self.bundle.WATCH_STALE_SECONDS
        self.addCleanup(lambda: setattr(self.bundle, "WATCH_STALE_SECONDS", original))
        self.bundle.WATCH_STALE_SECONDS = 2
        journal = self.cut_while_restarting("this-start")
        self.assertEqual(self.bundle.recover(self.agent), "")
        deadline = time.time() + 15
        while journal.exists() and time.time() < deadline:
            time.sleep(0.2)
        self.assertFalse(journal.exists(), "the helper looks again once the time of the watcher is over")

    def test_the_settings_and_the_data_are_copied_aside_before_a_bundle_changes_a_program(self) -> None:
        self.put(self.prefix / "data" / "state.json", "{}")
        self.assertEqual(self.run_install(self.look(self.make(self.NEW)))["state"], "done")
        self.assertEqual(len(list((self.prefix / "backups-update").glob("before-update-*.tar.gz"))), 1)

    # ---- the helper scripts replace the helper ----
    def scripts(self, version: str, helper: bytes | None = None) -> dict[str, bytes]:
        return {"scripts/armor_maintenance_agent.py": helper or (HERE / "armor_maintenance_agent.py").read_bytes(),
                "scripts/armor_update_bundle.py": (HERE / "armor_update_bundle.py").read_bytes(), "scripts/VERSION": (version + "\n").encode()}

    def install_old_scripts(self) -> None:
        self.put(self.prefix / "bin" / "VERSION", "0.1.0\n")
        for name in ("armor_maintenance_agent.py", "armor_update_bundle.py"):
            shutil.copy2(HERE / name, self.prefix / "bin" / name)

    def test_new_helper_scripts_are_watched_and_kept_when_the_helper_stays_up(self) -> None:
        self.install_old_scripts()
        report = self.run_install(self.look(self.make({"devops": "0.2.0"}, files=self.scripts("0.2.0"))))
        self.assertEqual(report["state"], "restarting_helper", report)
        self.assertIn("systemd-run", self.calls.read_text(encoding="utf-8"))
        self.assertTrue((self.prefix / "update-bundle" / "watch" / "armor_update_bundle.py").is_file())
        self.assertEqual(self.bundle.recover(self.agent), "")               # the new helper starting leaves the decision to the watcher
        self.assertEqual(self.bundle.watch(self.agent, pause_s=0), "done")
        self.assertEqual(self.agent.installed_version("devops"), "0.2.0")

    def test_a_new_helper_that_does_not_stay_up_is_taken_back(self) -> None:
        self.install_old_scripts()
        self.run_install(self.look(self.make({"devops": "0.2.0"}, files=self.scripts("0.2.0"))))
        (self.down / "armor-maintenance").write_text("", encoding="utf-8")
        self.assertEqual(self.bundle.watch(self.agent, pause_s=0), "rolled_back")
        self.assertEqual(self.agent.installed_version("devops"), "0.1.0")
        self.assertEqual(self.bundle.view(self.agent)["report"]["state"], "rolled_back")

    def test_helper_scripts_that_cannot_even_start_never_replace_the_running_ones(self) -> None:
        self.install_old_scripts()
        report = self.run_install(self.look(self.make({"devops": "0.2.0"}, files=self.scripts("0.2.0", b"def broken(:\n"))))
        self.assertEqual(report["state"], "rolled_back", report)
        self.assertEqual(report["error"], "scripts_broken")
        self.assertEqual(self.agent.installed_version("devops"), "0.1.0")

    # ---- the Android apps ----
    def test_apps_travel_in_the_file_and_are_left_where_the_server_reads_them(self) -> None:
        phone, watch = apk("0.8.1.6", 78), apk("0.0.6", 6, watch=True)
        plan = self.look(self.make_with_apps(self.NEW, [phone, watch]))
        self.assertEqual([(row["app"], row["version"], row["version_code"], row["action"]) for row in plan["apps"]], [("phone", "0.8.1.6", 78, "update"), ("watch", "0.0.6", 6, "update")])
        self.assertEqual(self.held(), {}, "nothing is left before it is asked")
        report = self.run_install(plan)
        self.assertEqual(report["state"], "done", report)
        self.assertEqual([row["state"] for row in report["apps"]], ["installed", "installed"])
        self.assertEqual(self.held(), {"phone": phone, "watch": watch})
        self.assertEqual(stat.S_IMODE((self.prefix / "app-releases" / "phone.apk").stat().st_mode), 0o644)
        self.assertEqual(stat.S_IMODE((self.prefix / "app-releases").stat().st_mode), 0o755)

    def test_a_file_with_only_apps_touches_no_service(self) -> None:
        report = self.run_install(self.look(self.make_with_apps({}, [apk("0.8.1.6", 78)])))
        self.assertEqual(report["state"], "done", report)
        self.assertEqual(self.versions(), self.OLD)
        self.assertEqual(self.calls.read_text(encoding="utf-8").count("restart"), 0)
        self.assertEqual(list(self.held()), ["phone"])

    def test_an_app_never_goes_back_to_an_older_version(self) -> None:
        self.run_install(self.look(self.make_with_apps({}, [apk("0.8.1.6", 78)])))
        plan = self.look(self.make_with_apps({}, [apk("0.8.1.5", 77)]))
        self.assertEqual((plan["apps"][0]["action"], plan["apps"][0]["installed"], plan["installable"]), ("older", "0.8.1.6", False))
        self.assertEqual(self.refused(lambda: self.bundle.install(self.agent, {"plan_id": plan["plan_id"], "downgrade_confirmed": True})), "nothing_to_install")
        self.assertEqual(self.look(self.make_with_apps({}, [apk("0.8.1.6", 78)]))["apps"][0]["action"], "current")

    def test_when_a_service_is_not_well_the_apps_are_not_left_either(self) -> None:
        plan = self.look(self.make_with_apps({"server": "0.5.5"}, [apk("0.8.1.6", 78)]))
        Health.well = lambda: "new server" not in (self.prefix / "current" / "server" / "dist" / "server.mjs").read_text(encoding="utf-8")
        report = self.run_install(plan)
        self.assertEqual(report["state"], "rolled_back", report)
        self.assertEqual(report["apps"][0]["state"], "rolled_back")
        self.assertEqual(self.held(), {})

    def test_with_new_helper_scripts_the_apps_wait_for_the_watch(self) -> None:
        self.install_old_scripts()
        self.run_install(self.look(self.make_with_apps({"devops": "0.2.0"}, [apk("0.8.1.6", 78)], files=self.scripts("0.2.0"))))
        self.assertEqual(self.held(), {})
        self.assertEqual(self.bundle.watch(self.agent, pause_s=0), "done")
        self.assertEqual(list(self.held()), ["phone"])

    def test_a_changed_app_is_refused(self) -> None:
        members = dict(read_tar(self.make_with_apps(self.NEW, [apk("0.8.1.6", 78)]).read_bytes()))
        name = "apps/armor-app-phone-0.8.1.6.apk"
        members[name] = members[name][:-1] + bytes([members[name][-1] ^ 1])
        self.assert_refused(plain_tar(list(members.items())), "bundle_content_mismatch")

    def test_what_is_not_a_signed_app_of_ours_is_never_packed(self) -> None:
        for data in (apk("0.8.1.6", 78, signed=False), apk("0.8.1.6", 78, package="com.example.other"), b"not an apk"):
            with self.assertRaises(SystemExit):
                self.make_with_apps({}, [data])
        with self.assertRaises(SystemExit):
            self.make_with_apps({}, [apk("0.8.1.6", 78), apk("0.8.1.7", 79)])
        wrong = self.apk_file(apk("0.8.1.6", 78))
        (wrong.parent / (wrong.name + ".sha256")).write_text("0" * 64, encoding="ascii")
        with self.assertRaises(SystemExit):
            self.maker.make("wrong", self.root, wrong.parent / "out", self.signer(), [], [], [wrong])

    # ---- through the helper ----
    def test_the_helper_serves_it_and_installing_is_a_sensitive_call(self) -> None:
        self.assertTrue(self.agent.is_sensitive("POST", ["bundle", "install"]))
        path = str(self.root / "maint.sock")
        Path(path).unlink(missing_ok=True)
        self.agent.Handler.token = TOKEN
        server = self.agent.UnixServer(path, self.agent.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def call(method: str, route: str, body: object = None) -> tuple[int, dict[str, Any]]:
            connection = UnixConnection(path)
            connection.request(method, route, None if body is None else json.dumps(body), {"X-Armor-Maint-Token": TOKEN})
            answer = connection.getresponse()
            return answer.status, json.loads(answer.read())

        self.assertEqual(call("GET", "/v1/bundle")[1]["enabled"], True)
        self.upload(self.make(self.NEW).read_bytes())
        status, plan = call("POST", "/v1/bundle/plan")
        self.assertEqual((status, plan["name"]), (200, "spring"))
        self.assertEqual(call("POST", "/v1/bundle/plan"), (422, {"error": "bundle_missing"}))
        self.assertEqual(call("POST", "/v1/bundle/install", {"plan_id": "x"})[0], 409)


if __name__ == "__main__":
    unittest.main()
