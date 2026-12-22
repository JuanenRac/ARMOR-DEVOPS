#!/usr/bin/env python3
# ARMOR-DEVOPS - tests of the form of a version and of a package name wherever the scripts read one: three or four numbers written with the digits 0 to 9 only (the digits of
# other scripts are numbers to Python's \d and to int(), so a version in them would pass as a number), nothing before or after, and no line break at the end.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
MODULES = ("armor_maintenance_agent", "armor_update_bundle", "package_component", "apk_info", "update_bundle")

ARABIC = "\u0661.\u0662.\u0663"            # 1.2.3 in Arabic-Indic digits
FULLWIDTH = "\uff11.\uff12.\uff13"         # 1.2.3 in full-width digits
BENGALI = "\u09e7.\u09e8.\u09e9.\u09ea"    # 1.2.3.4 in Bengali digits
MIXED = "1.\u0662.3"
OTHER_SCRIPTS = (ARABIC, FULLWIDTH, BENGALI, MIXED)


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name + "_ascii_under_test", HERE / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Isolated(unittest.TestCase):
    """The scripts read their folders from the environment when they are loaded: a temporary one, and the other tests' copies of the modules put aside."""

    saved_env: dict[str, str]
    saved_modules: dict[str, Any]
    tmp: tempfile.TemporaryDirectory[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.saved_env = dict(os.environ)
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ.update({"ARMOR_PREFIX": str(Path(cls.tmp.name) / "armor"), "ARMOR_MAINT_DATA": str(Path(cls.tmp.name) / "data"), "ARMOR_MAINT_ENV": str(Path(cls.tmp.name) / "m.env")})
        cls.saved_modules = {name: sys.modules.pop(name) for name in MODULES if name in sys.modules}

    @classmethod
    def tearDownClass(cls) -> None:
        for name in [key for key in sys.modules if key.endswith("_ascii_under_test")]:
            sys.modules.pop(name)
        sys.modules.update(cls.saved_modules)
        cls.tmp.cleanup()
        os.environ.clear()
        os.environ.update(cls.saved_env)


class MaintenanceVersionTest(Isolated):
    agent: Any

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.agent = load("armor_maintenance_agent")

    def test_a_version_is_read_as_four_numbers(self) -> None:
        self.assertEqual(self.agent.version_key("0.8.1"), (0, 8, 1, 0))
        self.assertEqual(self.agent.version_key("0.8.1.2"), (0, 8, 1, 2))
        self.assertEqual(self.agent.version_key("1.2.3.4.5"), (1, 2, 3, 4))
        self.assertEqual(self.agent.version_key(""), (0, 0, 0, 0))
        self.assertLess(self.agent.version_key("0.8.1.9"), self.agent.version_key("0.8.2.0"))
        self.assertEqual(self.agent.version_key("0.8.1"), self.agent.version_key("0.8.1.0"))

    def test_the_digits_of_other_scripts_are_not_numbers(self) -> None:
        self.assertEqual(self.agent.version_key(ARABIC), (0, 0, 0, 0))
        self.assertEqual(self.agent.version_key(FULLWIDTH), (0, 0, 0, 0))
        self.assertEqual(self.agent.version_key(MIXED), (1, 3, 0, 0))

    def test_the_version_in_a_text_is_the_first_one_of_three_or_four_numbers(self) -> None:
        self.assertEqual(self.agent.clean_version("v1.2.3.4-rc"), "1.2.3.4")
        self.assertEqual(self.agent.clean_version("armor 10.20.30 x 1.2.3"), "10.20.30")
        for text in ("", "1.2", "1", "a.b.c"):
            self.assertEqual(self.agent.clean_version(text), "", text)
        for text in OTHER_SCRIPTS:
            self.assertEqual(self.agent.clean_version(text), "", text)


class BundleFormTest(Isolated):
    fmt: Any

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.fmt = load("armor_update_bundle")

    def test_the_versions_with_three_or_four_numbers_of_up_to_six_digits_are_taken(self) -> None:
        for version in ("0.8.1", "0.8.1.2", "999999.999999.999999", "999999.999999.999999.999999", "000001.0.0"):
            self.assertTrue(self.fmt.VERSION.fullmatch(version), version)

    def test_the_other_forms_of_a_version_are_not(self) -> None:
        for version in ("", "1", "1.2", "1.2.3.4.5", "1000000.0.0", "1.2.3.", ".1.2.3", "1..2.3", "v1.2.3", "1.2.3-rc1", " 1.2.3", "1.2.3 ", "1.2.3\n", "1.2.3\r\n", *OTHER_SCRIPTS):
            self.assertFalse(self.fmt.VERSION.fullmatch(version), repr(version))

    def test_a_package_or_an_app_in_the_file_has_one_exact_name(self) -> None:
        for suffix in ("", ".sha256", ".sig2"):
            for component in ("server", "studio", "network", "ai", "voice", "devops"):
                self.assertTrue(self.fmt.PACKAGE_MEMBER.fullmatch(f"packages/armor-{component}-0.8.1.2.tgz{suffix}"), component + suffix)
        for app in ("phone", "watch"):
            self.assertTrue(self.fmt.APP_MEMBER.fullmatch(f"apps/armor-app-{app}-0.8.1.apk"), app)

    def test_the_names_that_are_not_those_are_refused(self) -> None:
        for name in ("packages/armor-server-0.8.1.tgz\n", "packages/armor-other-0.8.1.tgz", "packages/armor-server-0.8.tgz", "packages/armor-server-0.8.1.tgz.sig", "packages/armor-server-0.8.1.tar",
                     "packages/../armor-server-0.8.1.tgz", "/packages/armor-server-0.8.1.tgz", "packages/armor-server-0.8.1.tgz.sha256.sig2", "packages/armor-server-1000000.0.0.tgz",
                     *(f"packages/armor-server-{version}.tgz" for version in OTHER_SCRIPTS)):
            self.assertFalse(self.fmt.PACKAGE_MEMBER.fullmatch(name), repr(name))
        for name in ("apps/armor-app-phone-0.8.1.apk\n", "apps/armor-app-tv-0.8.1.apk", "apps/armor-app-phone-0.8.apk", "apps/armor-app-phone-0.8.1.apk.sha256", "apps/../armor-app-phone-0.8.1.apk",
                     *(f"apps/armor-app-watch-{version}.apk" for version in OTHER_SCRIPTS)):
            self.assertFalse(self.fmt.APP_MEMBER.fullmatch(name), repr(name))

    def test_the_manifest_of_a_file_with_a_version_in_other_digits_is_refused(self) -> None:
        def manifest(version: str) -> bytes:
            package = f"packages/armor-server-{version}.tgz"
            files = [{"name": one, "size": 1, "sha256": "a" * 64} for one in (package, package + ".sha256", package + ".sig2")]
            return json.dumps({"schema": "armor-update-bundle/1", "ecosystem": "ARMOR", "name": "spring", "files": files,
                               "components": [{"component": "server", "version": version, "package": package, "changes": []}]}).encode("utf-8")

        self.assertEqual(self.fmt.parse_manifest(manifest("1.2.3"))["components"][0]["version"], "1.2.3")
        for version in OTHER_SCRIPTS:
            with self.assertRaises(self.fmt.Rejected, msg=version) as caught:
                self.fmt.parse_manifest(manifest(version))
            self.assertEqual(caught.exception.code, "bundle_bad_format")


class PackageNameTest(Isolated):
    packager: Any

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.packager = load("package_component")

    def test_a_package_that_is_not_named_by_numbers_is_refused_to_be_packed_from_an_artifact(self) -> None:
        for version in OTHER_SCRIPTS:
            folder = Path(self.tmp.name) / ("artifact" + str(abs(hash(version))))
            folder.mkdir()
            (folder / f"armor-voice-{version}.tgz").write_bytes(b"x")
            with self.assertRaises(SystemExit, msg=version) as stop:
                self.packager.from_actions(folder, folder / "out")
            self.assertIn("is not a package named", str(stop.exception))

    def test_a_package_that_is_not_named_by_numbers_is_refused_to_be_signed(self) -> None:
        for version in OTHER_SCRIPTS:
            with self.assertRaises(SystemExit, msg=version) as stop:
                self.packager.sign_existing(Path(f"armor-voice-{version}.tgz"), None, False)
            self.assertIn("is not a package named", str(stop.exception))

    def test_a_name_with_a_line_break_or_a_wrong_component_is_refused_to_be_signed(self) -> None:
        for name in ("armor-voice-0.2.6.tgz\n", "armor-other-0.2.6.tgz", "armor-voice-0.2.tgz", "armor-voice-0.2.6.tar.gz", "armor-Voice-0.2.6.tgz", "armor-voice-1.2.3.4.5.tgz"):
            with self.assertRaises(SystemExit, msg=name) as stop:
                self.packager.sign_existing(Path(name), None, False)
            self.assertIn("is not a package named", str(stop.exception))

    def test_the_version_of_a_repository_is_three_or_four_numbers(self) -> None:
        for version, good in (("0.2.6", True), ("0.8.1.2", True), ("0.2", False), ("1.2.3.4.5", False), ("0.2.6\n", False), ("v0.2.6", False), (ARABIC, False), (FULLWIDTH, False), ("", False)):
            repo = Path(self.tmp.name) / ("repo" + str(abs(hash(version))))
            repo.mkdir(exist_ok=True)
            (repo / "armor.project.json").write_text(json.dumps({"version": version}), encoding="utf-8")
            if good:
                self.assertEqual(self.packager.version_of(repo), version)
            else:
                with self.assertRaises(SystemExit, msg=repr(version)):
                    self.packager.version_of(repo)


if __name__ == "__main__":
    unittest.main()
