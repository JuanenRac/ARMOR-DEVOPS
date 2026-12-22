#!/usr/bin/env python3
# ARMOR-DEVOPS - tests of the form of a version and of a package name wherever the scripts read one: three or four numbers written with the digits 0 to 9 only (the digits of
# other scripts are numbers to Python's \d and to int(), so a version in them would pass as a number), nothing before or after, and no line break at the end.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
from __future__ import annotations

import importlib.util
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




class BundleFormTest(Isolated):
    fmt: Any

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.fmt = load("armor_update_bundle")

    def test_the_versions_with_three_or_four_numbers_of_up_to_six_digits_are_taken(self) -> None:
        for version in ("0.8.1", "0.8.1.2", "999999.999999.999999", "999999.999999.999999.999999", "000001.0.0"):
            self.assertTrue(self.fmt.VERSION.fullmatch(version), version)

    def test_a_package_or_an_app_in_the_file_has_one_exact_name(self) -> None:
        for suffix in ("", ".sha256", ".sig2"):
            for component in ("server", "studio", "network", "ai", "voice", "devops"):
                self.assertTrue(self.fmt.PACKAGE_MEMBER.fullmatch(f"packages/armor-{component}-0.8.1.2.tgz{suffix}"), component + suffix)
        for app in ("phone", "watch"):
            self.assertTrue(self.fmt.APP_MEMBER.fullmatch(f"apps/armor-app-{app}-0.8.1.apk"), app)




class PackageNameTest(Isolated):
    packager: Any

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.packager = load("package_component")

    def test_a_name_with_a_line_break_or_a_wrong_component_is_refused_to_be_signed(self) -> None:
        for name in ("armor-voice-0.2.6.tgz\n", "armor-other-0.2.6.tgz", "armor-voice-0.2.tgz", "armor-voice-0.2.6.tar.gz", "armor-Voice-0.2.6.tgz", "armor-voice-1.2.3.4.5.tgz"):
            with self.assertRaises(SystemExit, msg=name) as stop:
                self.packager.sign_existing(Path(name), None, False)
            self.assertIn("is not a package named", str(stop.exception))




if __name__ == "__main__":
    unittest.main()
