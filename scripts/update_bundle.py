#!/usr/bin/env python3
# =============================================================================
# A.R.M.O.R. - ARMOR-DEVOPS/scripts/update_bundle.py
# Makes, signs and checks the one file that updates a machine without GitHub: it is made on the computer of the maintainer and uploaded in Studio.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
#   python update_bundle.py make --name spring --component server --component studio
#   python update_bundle.py make --name spring --component network --package downloads/armor-voice-0.4.0.tgz --key D:/keys/releases.pem --out C:/somewhere
#   python update_bundle.py make --name spring --apk ../ARMOR-ANDROID-CONTROL/dist/release-X.Y.Z/ARMOR-ANDROID-CONTROL-release.apk --apk ../ARMOR-WATCH/dist/release-X.Y.Z/ARMOR-WATCH-release.apk
#   python update_bundle.py verify dist/bundle-spring/armor-bundle-spring.tar
#
# Each --component is packed from its repository next to this one, the way package_component.py does it (the server and Studio must be built first); --package takes
# a package that already exists, with its .sha256 beside it. Everything is signed by the same signer and key as the releases (default `node ~/.armor/sign.mjs`,
# which reads ~/.armor/firmware_ed25519.pem; --key names another key file). The key is never read, copied or printed by this program.
# The format and the checks are those of armor_update_bundle.py, which is what runs on the machine. Standard library only.
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent


def _load(name: str) -> Any:
    loaded = sys.modules.get(name)
    if loaded is not None:
        return loaded
    spec = importlib.util.spec_from_file_location(name, HERE / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


agent = _load("armor_maintenance_agent")
bundle_format = _load("armor_update_bundle")
packager = _load("package_component")
apk_info = _load("apk_info")


def changes_of(repo: Path, version: str) -> list[str]:
    """The entries of the CHANGELOG of a repository that this package brings: what is under [Unreleased] and under [version]."""
    try:
        text = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    lines: list[str] = []
    taking = False
    for line in text.splitlines():
        if line.startswith("## "):
            head = line[3:].strip().lower()
            taking = head.startswith("[unreleased]") or head.startswith(f"[{version}]")
        elif taking and line.startswith(("- ", "* ")):
            lines.append(line[2:].replace("**", "").strip())
        elif taking and line.startswith("  ") and line.strip() and lines:
            lines[-1] = f"{lines[-1]} {line.strip()}"
    limit = bundle_format.MAX_CHANGE_CHARS
    return [one if len(one) <= limit else one[: limit - 3] + "..." for one in lines[: bundle_format.MAX_CHANGES]]


def commit_of(repo: Path) -> str:
    done = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    found = done.stdout.strip()
    return found if done.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", found) else ""


def signature_of(signer: list[str], message: str) -> str:
    signature = packager.run_signer(signer, ["--message", message]).lower()
    if not re.fullmatch(r"[0-9a-f]{128}", signature):
        raise SystemExit("the signer did not give a signature")
    return signature


def copy_given(given: Path, stage: Path, signer: list[str]) -> tuple[Path, str, str, str]:
    """A package that already exists: its name says what it is, its .sha256 must be its hash, and it is signed here (a signature it brought is not trusted blindly)."""
    match = re.fullmatch(r"armor-([a-z]+)-([0-9]+\.[0-9]+\.[0-9]+(?:\.[0-9]+)?)\.tgz", given.name)
    if not match or match.group(1) not in packager.LAYOUT:
        raise SystemExit(f"{given.name} is not a package named armor-<component>-<version>.tgz")
    component, version = match.groups()
    beside = given.parent / (given.name + ".sha256")
    if not given.is_file() or not beside.is_file():
        raise SystemExit(f"{given.name}: the package and its .sha256 must both be there")
    digest = hashlib.sha256(given.read_bytes()).hexdigest()
    if not beside.read_text(encoding="utf-8").lower().startswith(digest):
        raise SystemExit(f"{given.name} does not match its .sha256")
    package = stage / given.name
    shutil.copyfile(given, package)
    shutil.copyfile(beside, stage / (given.name + ".sha256"))
    return package, component, version, digest


def app_of(given: Path) -> tuple[dict[str, Any], bytes]:
    """A signed APK of the phone or watch app, with its .sha256 beside it, as its entry of the bundle. Which of the two, and the version, are read from the file."""
    beside = given.parent / (given.name + ".sha256")
    if not given.is_file() or not beside.is_file():
        raise SystemExit(f"{given.name}: the APK and its .sha256 must both be there")
    data = given.read_bytes()
    if not beside.read_text(encoding="utf-8").lower().startswith(hashlib.sha256(data).hexdigest()):
        raise SystemExit(f"{given.name} does not match its .sha256")
    try:
        found = apk_info.read_apk(given)
    except ValueError as error:
        raise SystemExit(f"{given.name}: {error}") from None
    if found.package != apk_info.APP_PACKAGE:
        raise SystemExit(f"{given.name} is not an A.R.M.O.R. app ({found.package})")
    if not bundle_format.VERSION.fullmatch(found.version_name):
        raise SystemExit(f"{given.name}: its version {found.version_name!r} is not a release version")
    app = "watch" if found.watch else "phone"
    return {"app": app, "version": found.version_name, "version_code": found.version_code, "file": f"apps/armor-app-{app}-{found.version_name}.apk"}, data


def make(name: str, workspace: Path, out: Path, signer: list[str], components: list[str], packages: list[Path], apks: list[Path] | None = None) -> Path:
    if not bundle_format.NAME.fullmatch(name):
        raise SystemExit("the name may only hold letters, digits, dot, dash and underscore")
    public = packager.run_signer(signer, ["--public"]).lower()
    if public != packager.trusted_key():
        raise SystemExit("the key that would sign is not the one the machine trusts: it would refuse the bundle")
    if not components and not packages and not apks:
        raise SystemExit("a bundle holds at least one program or app: give --component, --package or --apk")
    target = out / f"armor-bundle-{name}.tar"
    if target.exists():
        raise SystemExit(f"{target} is already there: a bundle is never written over (choose another name)")
    with tempfile.TemporaryDirectory(prefix="armor-bundle-") as scratch:
        stage = Path(scratch)
        ready: list[tuple[Path, str, str, str]] = []
        for component in components:
            if component not in packager.LAYOUT:
                raise SystemExit(f"unknown program {component!r}; known: {', '.join(sorted(packager.LAYOUT))}")
            package, version, digest = packager.build(component, workspace / packager.LAYOUT[component][0], stage)
            ready.append((package, component, version, digest))
        for given in packages:
            ready.append(copy_given(given, stage, signer))
        entries: list[dict[str, Any]] = []
        members: list[tuple[str, bytes]] = []
        for package, component, version, digest in ready:
            if any(item["component"] == component for item in entries):
                raise SystemExit(f"{component} is given twice")
            packager.sign_package(package, component, version, digest, signer, True)
            repo = workspace / bundle_format.REPOSITORIES[component]
            inside = f"packages/{package.name}"
            entries.append({"component": component, "repository": bundle_format.REPOSITORIES[component], "version": version, "commit": commit_of(repo), "package": inside,
                            "changes": changes_of(repo, version)})
            for suffix in ("", ".sha256", ".sig2"):
                members.append((inside + suffix, (package.parent / (package.name + suffix)).read_bytes()))
        apps: list[dict[str, Any]] = []
        for given in apks or []:
            entry, data = app_of(given)
            if any(item["app"] == entry["app"] for item in apps):
                raise SystemExit(f"the {entry['app']} app is given twice")
            apps.append(entry)
            members.append((entry["file"], data))
        files = [{"name": inside, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()} for inside, data in members]
        # A bundle without apps is written as before, so that a helper that does not know them still takes it.
        described = {"schema": bundle_format.SCHEMA, "ecosystem": bundle_format.ECOSYSTEM, "name": name, "components": entries, **({"apps": apps} if apps else {}), "files": files}
        manifest = (json.dumps(described, indent=2, ensure_ascii=True) + "\n").encode("ascii")
        signature = (signature_of(signer, bundle_format.signed_message(manifest).decode("ascii")) + "\n").encode("ascii")
        out.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        with tarfile.open(partial, "w", format=tarfile.GNU_FORMAT) as tar:
            for inside, data in [("bundle.json", manifest), ("bundle.json.sig", signature), *members]:
                info = tarfile.TarInfo(inside)
                info.size, info.mode = len(data), 0o644
                tar.addfile(info, io.BytesIO(data))
        # What the machine will do with it is done here first: a bundle it would refuse is never left behind.
        try:
            check(partial, public, 2048)
        except bundle_format.Rejected as error:
            partial.unlink(missing_ok=True)
            raise SystemExit(f"the bundle does not pass its own checks: {error}") from None
        partial.replace(target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_name(target.name + ".sha256").write_text(f"{digest}  {target.name}\n", encoding="ascii", newline="\n")
    return target


def check(file: Path, public: str, max_mb: int) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="armor-bundle-") as scratch:
        found = bundle_format.open_bundle(file, Path(scratch) / "open", lambda message, signature: bool(agent._signature_ok(message, signature, public)), agent.manifest_message, max_bytes=max_mb * 1048576)
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make, sign and check the file that updates an A.R.M.O.R. machine without GitHub")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("make", help="pack and sign a bundle")
    build.add_argument("--name", required=True, help="the name of the bundle, shown in Studio")
    build.add_argument("--workspace", type=Path, default=HERE.parent.parent, help="the folder that holds the A.R.M.O.R. repositories")
    build.add_argument("--component", action="append", default=[], help="a program to pack from its repository: server, studio, network, ai, voice or devops (repeat)")
    build.add_argument("--package", action="append", default=[], type=Path, help="a package already built, with its .sha256 beside it (repeat)")
    build.add_argument("--apk", action="append", default=[], type=Path, help="a signed APK of the phone or watch app, with its .sha256 beside it (repeat)")
    build.add_argument("--out", type=Path, help="the folder it is written to (default: dist/bundle-<name> of this repository)")
    build.add_argument("--key", type=Path, help="the private key file (default: the one the signer reads)")
    build.add_argument("--signer", help="the command that signs (default: node ~/.armor/sign.mjs); it is given --public or --message <text>")
    verify = commands.add_parser("verify", help="check a bundle without installing anything")
    verify.add_argument("bundle", type=Path)
    verify.add_argument("--max-mb", type=int, default=2048)
    arguments = parser.parse_args(argv)
    if arguments.command == "verify":
        try:
            found = check(arguments.bundle.resolve(), packager.trusted_key(), arguments.max_mb)
        except bundle_format.Rejected as error:
            print(f"BUNDLE=REFUSED {error}", file=sys.stderr)
            return 1
        print(f"BUNDLE=OK {found['name']}")
        for item in found["components"]:
            print(f"  {item['component']} {item['version']}")
        for item in found.get("apps", []):
            print(f"  app {item['app']} {item['version']} ({item['version_code']})")
        return 0
    if arguments.key:
        if not arguments.key.is_file():
            raise SystemExit(f"the key file {arguments.key} is not there")
        os.environ["ARMOR_FIRMWARE_KEY"] = str(arguments.key.resolve())
    signer = packager.find_signer(arguments.signer)
    if signer is None:
        raise SystemExit("there is no signer: it needs node and ~/.armor/sign.mjs, or --signer")
    out = (arguments.out or HERE.parent / "dist" / f"bundle-{arguments.name}").resolve()
    target = make(arguments.name, arguments.workspace.resolve(), out, signer, arguments.component, [item.resolve() for item in arguments.package], [item.resolve() for item in arguments.apk])
    print(f"{target}  {target.with_name(target.name + '.sha256').read_text(encoding='ascii').split()[0]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
