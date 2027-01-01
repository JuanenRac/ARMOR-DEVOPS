#!/usr/bin/env python3
# =============================================================================
# A.R.M.O.R. - ARMOR-DEVOPS/scripts/armor_update_bundle.py
# Updating the machine from one signed file, without GitHub: how the file is checked, what it would change, how it is installed and how the machine goes back.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# The file `armor-bundle-<name>.tar` (made by update_bundle.py on the computer of the maintainer, uploaded in Studio) is a plain, not compressed, tar that holds
# these files and nothing else:
#   * bundle.json and bundle.json.sig: the list of every other file with its size and SHA-256, and for each program its version and what changes. The signature is
#     Ed25519, by the key of the releases, of the text `armor-bundle/1|<sha256 of bundle.json>`;
#   * packages/armor-<component>-<version>.tgz with its .sha256 and .sig2: the same signed package the maintenance helper installs from a release;
#   * apps/armor-app-<phone|watch>-<version>.apk, optional: the Android apps the server offers to the phones of the house. They are held to the signed size and SHA-256,
#     and are put in <prefix>/app-releases only when everything else went well. A bundle may hold apps and no program.
# The file is treated as hostile: within the size limit, only plain files with these names, the signature checked before anything else of it is read, every file
# compared with the signed size and SHA-256, and every package's own signature and content checked before anything is unpacked or run. The override that lets an
# unsigned release in (ARMOR_MAINT_ALLOW_UNSIGNED) does not count here.
#
# The maintenance helper (armor_maintenance_agent.py) does the work with this module: `plan` (check and say what would change; nothing is installed) and `install`
# (one at a time; when anything fails, or a service that was well before is not well afterwards, EVERY program of the file goes back to what was there). The helper
# scripts replace the helper itself, so its restart is watched by a second, short-lived run of the old code (`--watch`), which also puts everything back if needed.
#
# Off unless armor.maint.env says ARMOR_MAINT_BUNDLE=1. Standard library only.
from __future__ import annotations

import argparse
import hashlib
import hmac
import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
from pathlib import Path
from typing import Any, Callable

SCHEMA = "armor-update-bundle/1"
ECOSYSTEM = "ARMOR"
SIGNED_PREFIX = "armor-bundle/1|"
UPLOAD_NAME = "upload.armorbundle"
REPOSITORIES = {"server": "ARMOR-SERVER", "studio": "ARMOR-STUDIO", "network": "ARMOR-NETWORK", "ai": "ARMOR-SERVER-AI", "voice": "ARMOR-VOICE-AI", "devops": "ARMOR-DEVOPS"}
TOP_FILES = ("bundle.json", "bundle.json.sig")
PACKAGE_MEMBER = re.compile(r"^packages/armor-(?:server|studio|network|ai|voice|devops)-[0-9]{1,6}(?:\.[0-9]{1,6}){2,3}\.tgz(?:\.sha256|\.sig2)?$")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,60}$")
VERSION = re.compile(r"^[0-9]{1,6}(\.[0-9]{1,6}){2,3}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
PLAN_ID = re.compile(r"^[0-9a-f]{24}$")
APPS = ("phone", "watch")
APP_MEMBER = re.compile(r"^apps/armor-app-(?:phone|watch)-[0-9]{1,6}(?:\.[0-9]{1,6}){2,3}\.apk$")
MAX_MEMBERS = len(TOP_FILES) + 3 * len(REPOSITORIES) + len(APPS)
MAX_MANIFEST_BYTES = 512 * 1024
MAX_CHANGES = 60
MAX_CHANGE_CHARS = 400
MAX_PACKED_FILES = 20000
MAX_UNPACKED_BYTES = 2 * 1024 * 1024 * 1024
PLAN_SECONDS = 3600
# A run that stopped while the helper was restarting and was never closed by its watcher is taken as finished after this long: the helper that reads it is alive.
WATCH_STALE_SECONDS = 600
# What each kind of program changes on the disk, so that it can be copied before and put back.
PYTHON_PARTS = ("src", "armor.project.json", "pyproject.toml")

ACTIONS_THAT_INSTALL = ("update", "downgrade")
_plan_lock = threading.Lock()


class Rejected(Exception):
    """A file that must not be installed. `code` is a short name Studio has a sentence for."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail = code, detail


# ---- the file -------------------------------------------------------------------------------------------------------------------------------------

def signed_message(manifest: bytes) -> bytes:
    return (SIGNED_PREFIX + hashlib.sha256(manifest).hexdigest()).encode("ascii")


def check_headers(bundle: Path) -> None:
    """Looks at the raw headers before any tar library does: only plain files, and not more of them than a bundle can hold. Long-name and extended headers,
    links, folders and devices are refused here."""
    count = 0
    with open(bundle, "rb") as handle:
        while True:
            block = handle.read(512)
            if not block or block == bytes(512):
                break
            if len(block) != 512 or block[156:157] not in (b"0", b"\0"):
                raise Rejected("bundle_bad_format", "it holds something that is not a plain file")
            count += 1
            if count > MAX_MEMBERS:
                raise Rejected("bundle_bad_format", "it holds too many files")
            size = block[124:136].strip(b" \0")
            if not re.fullmatch(rb"[0-7]{1,11}", size):
                raise Rejected("bundle_bad_format", "a header gives no size")
            handle.seek((int(size, 8) + 511) // 512 * 512, os.SEEK_CUR)
    if not count:
        raise Rejected("bundle_bad_format", "the file is not a bundle")


def parse_manifest(content: bytes) -> dict[str, Any]:
    """bundle.json held to its exact shape. It is read only after its signature was checked."""
    def bad(why: str) -> Rejected:
        return Rejected("bundle_bad_format", why)

    try:
        data = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise bad("bundle.json is not JSON") from error
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("ecosystem") != ECOSYSTEM:
        raise bad(f"bundle.json is not a {SCHEMA} file")
    if not isinstance(data.get("name"), str) or not NAME.fullmatch(data["name"]):
        raise bad("the name of the bundle is not a plain name")
    files, components, apps = data.get("files"), data.get("components"), data.get("apps", [])
    if not isinstance(files, list) or not isinstance(components, list) or not isinstance(apps, list) or len(components) > len(REPOSITORIES) or len(apps) > len(APPS) or not (components or apps):
        raise bad("bundle.json lists nothing, or too much")
    listed: set[str] = set()
    for item in files:
        name = item.get("name") if isinstance(item, dict) else None
        if not isinstance(name, str) or name in listed or not (PACKAGE_MEMBER.fullmatch(name) or APP_MEMBER.fullmatch(name)):
            raise bad("the list of files names something a bundle does not hold")
        if type(item.get("size")) is not int or item["size"] < 0 or not isinstance(item.get("sha256"), str) or not SHA256.fullmatch(item["sha256"]):
            raise bad(f"{name} has no size or SHA-256")
        listed.add(name)
    seen: set[str] = set()
    used: set[str] = set()
    for item in components:
        if not isinstance(item, dict):
            raise bad("a program of the list is not described")
        component, version = item.get("component"), item.get("version")
        if not isinstance(component, str) or component not in REPOSITORIES or component in seen or not isinstance(version, str) or not VERSION.fullmatch(version):
            raise bad("a program of the list is unknown, listed twice or without a version")
        seen.add(component)
        package = f"packages/armor-{component}-{version}.tgz"
        wanted = {package, package + ".sha256", package + ".sig2"}
        if item.get("package") != package or not wanted <= listed:
            raise bad(f"{component}: its package, hash and signature are not all there")
        changes = item.get("changes", [])
        if not isinstance(changes, list) or len(changes) > MAX_CHANGES or not all(isinstance(line, str) and len(line) <= MAX_CHANGE_CHARS for line in changes):
            raise bad(f"{component}: the list of changes is not a short list of lines")
        used |= wanted
    kinds: set[str] = set()
    for item in apps:
        if not isinstance(item, dict):
            raise bad("an app of the list is not described")
        app, version, code = item.get("app"), item.get("version"), item.get("version_code")
        if app not in APPS or app in kinds or not isinstance(version, str) or not VERSION.fullmatch(version) or type(code) is not int or not 0 < code < 2**31:
            raise bad("an app of the list is unknown, listed twice or without a version")
        kinds.add(app)
        inside = f"apps/armor-app-{app}-{version}.apk"
        if item.get("file") != inside or inside not in listed:
            raise bad(f"the {app} app: its file is not there")
        used.add(inside)
    if used != listed:
        raise bad("a file of the bundle belongs to no program")
    return data


def check_package(package: Path) -> int:
    """What a package holds, looked at without unpacking: no absolute names, no .., no links and no devices. Returns the size it takes once unpacked."""
    total = count = 0
    try:
        with tarfile.open(package, "r:gz") as tar:
            for member in tar:
                count += 1
                name = member.name
                if name.startswith(("/", "\\")) or "\\" in name or ".." in name.split("/") or re.match(r"^[A-Za-z]:", name) or not (member.isfile() or member.isdir()):
                    raise Rejected("bundle_unsafe_package", f"{package.name} holds a link, a device or a name that leaves its folder")
                total += member.size
                if count > MAX_PACKED_FILES or total > MAX_UNPACKED_BYTES:
                    raise Rejected("bundle_unsafe_package", f"{package.name} unpacks to too much")
    except (tarfile.TarError, EOFError, OSError) as error:
        raise Rejected("bundle_unsafe_package", f"{package.name} cannot be read") from error
    return total


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def check_opened(folder: Path, signed: Callable[[bytes, str], bool], package_message: Callable[[str, str, str], bytes]) -> dict[str, Any]:
    """Every check of a bundle whose files are in `folder`. Returns the manifest with `digest`, `unpacked` (bytes) and `packages` (component -> path)."""
    try:
        content = (folder / "bundle.json").read_bytes()
        signature = (folder / "bundle.json.sig").read_bytes()[:200].decode("ascii", "replace")
    except OSError as error:
        raise Rejected("bundle_unsigned", "bundle.json or its signature is missing") from error
    if not signed(signed_message(content), signature):
        raise Rejected("bundle_bad_signature", "the bundle was not signed with the key of the releases, or was changed")
    manifest = parse_manifest(content)
    for item in manifest["files"]:
        path = folder / item["name"].rsplit("/", 1)[-1]
        if not path.is_file() or path.stat().st_size != item["size"] or _sha256_file(path) != item["sha256"]:
            raise Rejected("bundle_content_mismatch", f"{item['name']} does not match its signed size and SHA-256")
    packages: dict[str, Path] = {}
    unpacked = 0
    for item in manifest["components"]:
        path = folder / item["package"].rsplit("/", 1)[-1]
        digest = _sha256_file(path)
        written = (folder / (path.name + ".sha256")).read_bytes()[:200].decode("ascii", "replace").split()
        if not written or written[0].lower() != digest:
            raise Rejected("bundle_content_mismatch", f"{path.name} does not match its .sha256")
        own = (folder / (path.name + ".sig2")).read_bytes()[:200].decode("ascii", "replace")
        if not signed(package_message(item["component"], item["version"], digest), own):
            raise Rejected("bundle_bad_signature", f"{path.name} is not signed as {item['component']} {item['version']}")
        unpacked += check_package(path)
        packages[item["component"]] = path
    apps = {item["app"]: folder / item["file"].rsplit("/", 1)[-1] for item in manifest.get("apps", [])}
    return {**manifest, "digest": hashlib.sha256(content).hexdigest(), "unpacked": unpacked, "packages": packages, "app_files": apps}


def open_bundle(bundle: Path, destination: Path, signed: Callable[[bytes, str], bool], package_message: Callable[[str, str, str], bytes], *, max_bytes: int, reserve_bytes: int = 0) -> dict[str, Any]:
    """Checks the whole bundle and leaves its files in `destination` (which must not exist). Raises Rejected and leaves nothing otherwise."""
    if destination.exists():
        raise Rejected("bundle_bad_format", "the folder to open it in is already there")
    try:
        size = bundle.stat().st_size
        if size > max_bytes:
            raise Rejected("bundle_too_large", f"{size} bytes, the limit is {max_bytes}")
        check_headers(bundle)
        with tarfile.open(bundle, "r:") as tar:
            members: dict[str, tarfile.TarInfo] = {}
            for member in tar:
                if not member.isreg() or member.name in members or not (member.name in TOP_FILES or PACKAGE_MEMBER.fullmatch(member.name) or APP_MEMBER.fullmatch(member.name)):
                    raise Rejected("bundle_bad_format", f"{member.name[:80]!r} is not a file of a bundle, or is there twice")
                members[member.name] = member

            def small(name: str, limit: int) -> bytes:
                found = members.get(name)
                if found is None:
                    raise Rejected("bundle_unsigned", f"{name} is missing")
                if found.size > limit:
                    raise Rejected("bundle_bad_format", f"{name} is too large")
                handle = tar.extractfile(found)
                data = handle.read(limit + 1) if handle else b""
                if len(data) != found.size:
                    raise Rejected("bundle_content_mismatch", f"{name} is cut short")
                return data

            # The signature comes first: nothing else of the file is believed before it.
            content = small("bundle.json", MAX_MANIFEST_BYTES)
            signature = small("bundle.json.sig", 200)
            if not signed(signed_message(content), signature.decode("ascii", "replace")):
                raise Rejected("bundle_bad_signature", "the bundle was not signed with the key of the releases, or was changed")
            manifest = parse_manifest(content)
            listed = {item["name"]: item for item in manifest["files"]}
            if set(members) != set(listed) | set(TOP_FILES) or any(members[name].size != item["size"] for name, item in listed.items()):
                raise Rejected("bundle_content_mismatch", "the files of the bundle are not the ones it lists")
            total = sum(item["size"] for item in listed.values())
            free = shutil.disk_usage(destination.parent).free
            if total + reserve_bytes > free:
                raise Rejected("bundle_low_disk", f"{free // 1048576} MB free, {(total + reserve_bytes) // 1048576} MB needed")
            destination.mkdir(mode=0o700)
            try:
                for name in listed:
                    # The name is one of the closed set above and only its last part is used, so nothing can be written anywhere else.
                    source = tar.extractfile(members[name])
                    if source is None:
                        raise Rejected("bundle_bad_format", f"{name} cannot be read")
                    with open(destination / name.rsplit("/", 1)[-1], "xb") as out:
                        shutil.copyfileobj(source, out, 1 << 20)
                (destination / "bundle.json").write_bytes(content)
                (destination / "bundle.json.sig").write_bytes(signature)
                return check_opened(destination, signed, package_message)
            except BaseException:
                shutil.rmtree(destination, ignore_errors=True)
                raise
    except (tarfile.TarError, EOFError) as error:
        raise Rejected("bundle_bad_format", "the file is not a bundle (a plain tar)") from error
    except OSError as error:
        raise Rejected("bundle_bad_format", f"the bundle cannot be opened: {error.strerror or type(error).__name__}") from error


# ---- the machine ----------------------------------------------------------------------------------------------------------------------------------

def folder(agent: Any) -> Path:
    """The folder of this way of updating: next to the programs, root only. Never under data/, which the account of the server can write."""
    return Path(agent.PREFIX) / "update-bundle"


def settings(agent: Any) -> dict[str, Any]:
    """Read from the environment file of the helper every time, like the other choices about what the machine installs."""
    written = agent.read_settings(agent.MAINT_ENV)

    def number(name: str, default: int, low: int, high: int) -> int:
        value = written.get(name, "").strip()
        return min(high, max(low, int(value))) if re.fullmatch(r"[0-9]{1,6}", value) else default

    return {"enabled": written.get("ARMOR_MAINT_BUNDLE", "").strip() == "1",
            "max_mb": number("ARMOR_MAINT_BUNDLE_MAX_MB", 300, 1, 2048),
            "settle_s": number("ARMOR_MAINT_BUNDLE_SETTLE_S", 20, 0, 600),
            "wait_s": number("ARMOR_MAINT_BUNDLE_WAIT_S", 60, 1, 600),
            "upload": Path(written.get("ARMOR_MAINT_BUNDLE_UPLOAD", "").strip() or Path(agent.PREFIX) / "data" / "update-bundle" / UPLOAD_NAME)}


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path: Path, data: dict[str, Any]) -> None:
    temporary = path.with_name(path.name + ".new")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _private(agent: Any) -> Path:
    path = folder(agent)
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def _busy(agent: Any) -> bool:
    return any(job.state == "running" for job in agent.JOBS.values()) or (folder(agent) / "journal.json").exists()


def discard_upload(upload: Path) -> None:
    try:
        upload.unlink()
    except OSError:
        pass


def take_upload(upload: Path, destination: Path, limit: int, reserve: int) -> None:
    """Copies the file the server left into the folder of root and removes the original. The folder it is in belongs to the account of the server, so a link
    (the folder itself or the file) and anything that is not a plain file with one name is refused."""
    directory = -1
    where: dict[str, Any] = {}
    name: Any = upload
    try:
        if os.open in os.supports_dir_fd:
            directory = os.open(upload.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0))
            where, name = {"dir_fd": directory}, upload.name
        elif upload.is_symlink() or upload.parent.is_symlink():
            raise Rejected("bundle_bad_format", "the file is a link")
        descriptor = os.open(name, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0), **where)
    except FileNotFoundError:
        if directory >= 0:
            os.close(directory)
        raise Rejected("bundle_missing", "no file was uploaded") from None
    except OSError:
        if directory >= 0:
            os.close(directory)
        raise Rejected("bundle_bad_format", "the file cannot be opened") from None
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):         # a folder opens, but cannot be read as a file
            os.close(descriptor)
            raise Rejected("bundle_bad_format", "it is not a plain file")
        with os.fdopen(descriptor, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise Rejected("bundle_bad_format", "it is not a plain file")
            if info.st_size > limit:
                raise Rejected("bundle_too_large", f"{info.st_size} bytes, the limit is {limit}")
            # The copy and, later, its content opened: twice its size, plus what the machine keeps free.
            if shutil.disk_usage(destination.parent).free < reserve + 2 * info.st_size:
                raise Rejected("bundle_low_disk", "not enough free space to look at it")
            size = 0
            with open(destination, "xb") as out:
                while chunk := source.read(1 << 20):
                    size += len(chunk)
                    if size > limit:
                        raise Rejected("bundle_too_large", "the file grew while it was read")
                    out.write(chunk)
    finally:
        try:
            os.unlink(name, **where)
        except OSError:
            pass
        if directory >= 0:
            os.close(directory)


def rows_of(agent: Any, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """What each program of the bundle would do on this machine, in the order they are installed (the helper scripts last)."""
    wanted = {item["component"]: item for item in manifest["components"]}
    rows = []
    for component in agent.ORDER:
        item = wanted.get(component)
        if item is None:
            continue
        installed = agent.installed_version(component)
        if not installed:
            action = "not_installed"            # a first installation needs the installer: the service does not exist yet
        elif agent.version_key(item["version"]) == agent.version_key(installed):
            action = "current"
        else:
            action = "update" if agent.version_key(item["version"]) > agent.version_key(installed) else "downgrade"
        rows.append({"component": component, "installed": installed, "version": item["version"], "action": action, "changes": list(item.get("changes", []))})
    return rows


def apps_folder(agent: Any) -> Path:
    """Where the apps are left for the server, which can read it and cannot write it."""
    return Path(agent.PREFIX) / "app-releases"


def app_rows_of(agent: Any, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """What each app of the bundle would do. An app is never put back to an older version: no phone would install it."""
    rows = []
    for item in sorted(manifest.get("apps", []), key=lambda one: APPS.index(one["app"])):
        held = _read_json(apps_folder(agent) / f"{item['app']}.json") if (apps_folder(agent) / f"{item['app']}.apk").is_file() else None
        code = held.get("version_code") if held else None
        known = held is not None and type(code) is int
        action = "update" if not known or item["version_code"] > code else "current" if item["version_code"] == code else "older"
        rows.append({"app": item["app"], "installed": str(held.get("version", "")) if held is not None and known else "", "version": item["version"], "version_code": item["version_code"], "action": action})
    return rows


def publish_apps(agent: Any, report: dict[str, Any]) -> list[str]:
    """Puts the apps of the run where the server offers them, each one whole or not at all. Returns the ones that could not be written."""
    failed: list[str] = []
    for row in report.get("apps", []):
        app = row["app"]
        try:
            target = apps_folder(agent)
            target.mkdir(parents=True, exist_ok=True)
            os.chmod(target, 0o755)
            partial = target / f"{app}.apk.new"
            shutil.copyfile(folder(agent) / "open" / f"armor-app-{app}-{row['version']}.apk", partial)
            os.chmod(partial, 0o644)
            os.replace(partial, target / f"{app}.apk")
            _write_json(target / f"{app}.json", {"version": row["version"], "version_code": row["version_code"]})
            os.chmod(target / f"{app}.json", 0o644)
            row["state"] = "installed"
        except OSError:
            row["state"] = "failed"
            failed.append(app)
    return failed


def _signed(agent: Any) -> Callable[[bytes, str], bool]:
    return lambda message, signature: bool(agent._signature_ok(message, signature, None))


def _minimum_free(agent: Any) -> int:
    return int(agent.min_free_bytes())


def _public(plan: dict[str, Any]) -> dict[str, Any]:
    shown = {key: plan[key] for key in ("plan_id", "name", "components", "downgrade", "installable", "created", "expires")}
    return {**shown, "apps": plan.get("apps", [])}


def view(agent: Any) -> dict[str, Any]:
    """The switch, the look that is waiting for an answer and what happened the last time. Reading it changes nothing."""
    chosen = settings(agent)
    plan = _read_json(folder(agent) / "plan.json")
    if plan and (not chosen["enabled"] or float(plan.get("expires", 0)) < time.time()):
        plan = None
    report = _read_json(folder(agent) / "report.json")
    running = next((job for job in list(agent.JOBS.values()) if job.kind == "bundle" and job.state == "running"), None)
    return {"enabled": chosen["enabled"], "max_mb": chosen["max_mb"], "busy": _busy(agent), "plan": _public(plan) if plan else None, "report": report,
            "job": running.view() if running else None}


def plan(agent: Any) -> dict[str, Any]:
    """Takes the uploaded file, checks all of it and says what it would change. Nothing is installed."""
    chosen = settings(agent)
    if not chosen["enabled"]:
        discard_upload(chosen["upload"])
        raise agent.Refused(403, "bundle_off")
    if not _plan_lock.acquire(blocking=False):
        raise agent.Refused(409, "busy")
    try:
        if _busy(agent):
            discard_upload(chosen["upload"])
            raise agent.Refused(409, "busy")
        private = _private(agent)
        opened, incoming = private / "open", private / "incoming.tar"
        shutil.rmtree(opened, ignore_errors=True)               # one bundle at a time: the look before this one is gone
        incoming.unlink(missing_ok=True)
        (private / "plan.json").unlink(missing_ok=True)
        limit = chosen["max_mb"] * 1048576
        reserve = _minimum_free(agent)
        try:
            take_upload(chosen["upload"], incoming, limit, reserve)
            manifest = open_bundle(incoming, opened, _signed(agent), agent.manifest_message, max_bytes=limit, reserve_bytes=reserve)
        except Rejected as error:
            print(f"update bundle refused: {error}", file=sys.stderr, flush=True)
            raise agent.Refused(413 if error.code == "bundle_too_large" else 422, error.code) from None
        finally:
            incoming.unlink(missing_ok=True)
        rows = rows_of(agent, manifest)
        apps = app_rows_of(agent, manifest)
        now = time.time()
        found = {"plan_id": os.urandom(12).hex(), "name": manifest["name"], "digest": manifest["digest"], "components": rows, "apps": apps,
                 "downgrade": any(row["action"] == "downgrade" for row in rows), "installable": any(row["action"] in ACTIONS_THAT_INSTALL for row in [*rows, *apps]),
                 "created": int(now), "expires": int(now) + PLAN_SECONDS}
        _write_json(private / "plan.json", found)
        return _public(found)
    finally:
        _plan_lock.release()


# ---- health ---------------------------------------------------------------------------------------------------------------------------------------

def _server_answers(agent: Any) -> bool:
    try:
        return b'"ok":true' in agent.http_get(agent.HEALTH_URL, accept="application/json", timeout=3.0, local_tls=True).replace(b" ", b"")
    except (urllib.error.URLError, OSError, TimeoutError, ValueError):
        return False
    except Exception:                      # a cut answer (http.client) is not a healthy one
        return False


def _unit_well(agent: Any, unit: str) -> bool:
    return bool(agent.unit_active(unit)) and (unit != str(agent.COMPONENTS["server"]["service"]) or _server_answers(agent))


def healthy_now(agent: Any) -> list[str]:
    """The installed services that are well at this moment: what must still be well afterwards."""
    return [unit for unit in agent.installed_services() if _unit_well(agent, unit)]


def wait_healthy(agent: Any, before: list[str], wait_s: float, settle_s: float) -> list[str]:
    """[] when every service that was well is well again, and still is after the settling time; otherwise the ones that are not."""
    deadline = time.time() + wait_s
    while True:
        bad = [unit for unit in before if not _unit_well(agent, unit)]
        if not bad or time.time() >= deadline:
            break
        time.sleep(1.0)
    if bad:
        return bad
    time.sleep(settle_s)
    return [unit for unit in before if not _unit_well(agent, unit)]


# ---- copy before, put back after ------------------------------------------------------------------------------------------------------------------

def _names_of(agent: Any, component: str) -> tuple[str, ...]:
    return tuple(agent.SCRIPT_FILES) if agent.COMPONENTS[component]["kind"] == "scripts" else PYTHON_PARTS


def _copy(source: Path, destination: Path) -> None:
    if source.is_dir():
        shutil.copytree(source, destination, symlinks=True)
    else:
        shutil.copy2(source, destination)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def take_backup(agent: Any, component: str) -> dict[str, Any]:
    """Keeps what the installation of one program is about to change. Returns the entry of the journal that undoes it."""
    info = agent.COMPONENTS[component]
    if info["kind"] == "release-dir":
        return {"component": component, "previous": os.readlink(Path(agent.PREFIX) / "current")}
    backup = folder(agent) / "backup" / component
    shutil.rmtree(backup, ignore_errors=True)
    backup.mkdir(parents=True)
    target = Path(agent.PREFIX) / str(info["target"])
    if info["kind"] == "python-package":
        existed = target.is_dir()
        if existed:
            _copy(target, backup / "tree")
        return {"component": component, "existed": existed}
    present = [name for name in _names_of(agent, component) if (target / name).exists()]
    for name in present:
        _copy(target / name, backup / name)
    return {"component": component, "present": present}


def _put_back(agent: Any, entry: dict[str, Any]) -> None:
    component = entry["component"]
    info = agent.COMPONENTS[component]
    if info["kind"] == "release-dir":
        undone = (Path(agent.PREFIX) / "current").resolve()
        link = Path(agent.PREFIX) / "current.new"
        link.unlink(missing_ok=True)
        link.symlink_to(entry["previous"])
        os.replace(link, Path(agent.PREFIX) / "current")
        if undone != (Path(agent.PREFIX) / "current").resolve() and undone.is_dir():
            (undone / agent.FAILED_MARK).touch()               # undone: "go back" never picks it
        return
    backup = folder(agent) / "backup" / component
    target = Path(agent.PREFIX) / str(info["target"])
    if info["kind"] == "python-package":
        if entry["existed"]:
            if not (backup / "tree").is_dir():
                raise OSError("the copy is missing")
            _remove(target)
            _copy(backup / "tree", target)
            agent.own(target, "armor")
        else:
            _remove(target)
        return
    for name in _names_of(agent, component):
        if name in entry["present"]:
            if not (backup / name).exists():
                raise OSError("the copy is missing")
            _remove(target / name)
            _copy(backup / name, target / name)
        else:
            _remove(target / name)
    if info["kind"] == "python":
        agent.own(target, "armor")


def revert(agent: Any, entries: list[dict[str, Any]], before: list[str], say: Callable[[str], None], chosen: dict[str, Any]) -> list[str]:
    """Puts back, newest first, every program that was touched, restarts their services and looks at them. Returns what did not come back."""
    failed: list[str] = []
    for entry in reversed(entries):
        try:
            say(f"{entry['component']}: going back to what was there")
            _put_back(agent, entry)
        except Exception as error:                     # one that cannot go back must not stop the others
            say(f"{entry['component']}: could not be put back ({type(error).__name__})")
            failed.append(entry["component"])
    units = dict.fromkeys(str(agent.COMPONENTS[entry["component"]]["service"]) for entry in entries)
    for unit in units:
        if unit in before:
            agent.systemctl("restart", unit)
    return failed + wait_healthy(agent, before, chosen["wait_s"], 0)


# ---- installing -----------------------------------------------------------------------------------------------------------------------------------

class _Failure(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code, self.detail = code, detail


def check_scripts(staged: Path) -> None:
    """The new helper scripts must at least be readable by their interpreters before they replace the running ones."""
    scripts = staged / "scripts"
    for source in sorted(scripts.glob("*.py")):
        try:
            compile(source.read_bytes(), source.name, "exec")
        except (SyntaxError, ValueError) as error:
            raise _Failure("scripts_broken", source.name) from error
    helper = scripts / "armor_maintenance_agent.py"
    if helper.is_file():
        done = subprocess.run([sys.executable, "-B", str(helper), "--help"], capture_output=True, timeout=60, check=False)
        if done.returncode != 0:
            raise _Failure("scripts_broken", helper.name)
    bash = shutil.which("bash")
    if bash and os.name == "posix":
        for source in sorted(scripts.glob("*.sh")):
            if subprocess.run([bash, "-n", str(source)], capture_output=True, timeout=60, check=False).returncode != 0:
                raise _Failure("scripts_broken", source.name)


def _clean(private: Path) -> None:
    for name in ("open", "work", "backup"):
        shutil.rmtree(private / name, ignore_errors=True)


def _close(agent: Any, report: dict[str, Any], state: str, error: str = "", detail: str = "") -> None:
    private = folder(agent)
    # The apps go last, once everything else is known to be well; a run that goes back leaves the ones that were there.
    if state == "done":
        failed = publish_apps(agent, report)
        if failed:
            error, detail = "apps_not_written", f"could not write the app: {', '.join(failed)}"
    else:
        for row in report.get("apps", []):
            row["state"] = "rolled_back" if state == "rolled_back" else "failed"
    report.update({"state": state, "error": error, "detail": detail[:200], "finished": int(time.time())})
    if state in ("rolled_back", "rollback_failed"):
        for row in report["components"]:
            if row["state"] in ("installed", "installing", "failed"):
                row["state"] = "rolled_back" if state == "rolled_back" else "failed"
    _write_json(private / "report.json", report)
    (private / "journal.json").unlink(missing_ok=True)
    if state != "rollback_failed":                    # the copies are kept when something did not come back: they are what is left to repair it with
        _clean(private)


def _watcher_command(agent: Any, entries: list[dict[str, Any]]) -> list[str]:
    """The old code, set aside, that restarts the helper and puts everything back if the new one does not stay up."""
    private = folder(agent)
    watch = private / "watch"
    shutil.rmtree(watch, ignore_errors=True)
    watch.mkdir()
    entry = next(item for item in entries if item["component"] == "devops")
    for name in ("armor_maintenance_agent.py", "armor_update_bundle.py"):
        if name not in entry["present"]:                   # the files in bin/ are already the new ones: the old ones are the copies
            raise _Failure("scripts_broken", f"there is no previous {name} to watch with")
        shutil.copy2(private / "backup" / "devops" / name, watch / name)
    command = ["systemd-run", "--on-active=4", "--collect"]
    for key, value in os.environ.items():
        if key.startswith("ARMOR_") and not re.search(r"TOKEN|SECRET|PASSWORD|KEY", key):
            command.append(f"--setenv={key}={value}")
    command.append(f"--setenv=ARMOR_PREFIX={agent.PREFIX}")
    return [*command, sys.executable, str(watch / "armor_update_bundle.py"), "--watch"]


def _run(agent: Any, job: Any, manifest: dict[str, Any], wanted: list[dict[str, Any]], report: dict[str, Any], chosen: dict[str, Any]) -> None:
    private = folder(agent)
    journal: dict[str, Any] = {"phase": "installing", "at": int(time.time()), "before": [], "entries": []}
    entries: list[dict[str, Any]] = journal["entries"]
    rows = {row["component"]: row for row in report["components"]}

    def save() -> None:
        _write_json(private / "journal.json", journal)
        _write_json(private / "report.json", report)

    try:
        journal["before"] = healthy_now(agent)
        save()
        if any(agent.COMPONENTS[row["component"]]["kind"] != "scripts" for row in wanted):
            agent.copy_data_before_update(job)
        for row in wanted:
            component = row["component"]
            scoped = agent.ScopedJob(job, f"{component}.")
            rows[component]["state"] = "installing"
            job.say(f"--- {component} {row['installed']} -> {row['version']} ---")
            staged = private / "work" / component
            shutil.rmtree(staged, ignore_errors=True)
            staged.mkdir(parents=True)
            scoped.step("unpack", "running", 10)
            agent.safe_extract(manifest["packages"][component], staged)
            if component == "devops":
                check_scripts(staged)
            scoped.step("unpack", "done")
            entry = take_backup(agent, component)
            entries.append(entry)
            if "previous" in entry:               # the release folder to go back to is never pruned while this runs
                agent.PRUNE_PROTECT.add((Path(agent.PREFIX) / entry["previous"]).resolve())
            save()                                # written before anything changes: a run that is cut is undone when the helper starts again
            if agent.COMPONENTS[component]["kind"] == "release-dir":
                agent.install_release_dir(scoped, component, staged, row["version"])
            else:
                agent.replace_tree(scoped, component, staged, defer_restart=component == "devops")
            rows[component]["state"] = "installed"
            save()
        if any(entry["component"] == "devops" for entry in entries):
            unit = str(agent.COMPONENTS["devops"]["service"])
            if unit in journal["before"]:
                agent.systemctl("restart", unit)
        if wanted:                                   # a file that only brings apps touches no service
            job.step("health", "running", 20)
            report["state"] = "checking"
            save()
            bad = wait_healthy(agent, journal["before"], chosen["wait_s"], chosen["settle_s"])
            if bad:
                raise _Failure("unhealthy", ", ".join(bad))
            job.step("health", "done")
        if any(entry["component"] == "devops" for entry in entries):
            journal.update({"phase": "restarting_helper", "at": int(time.time()), "boot": boot_id()})
            report["state"] = "restarting_helper"
            save()
            command = _watcher_command(agent, entries)
            if subprocess.run(command, capture_output=True, timeout=60, check=False).returncode != 0:
                raise _Failure("watcher_failed")
            job.say("the helper restarts in a moment and is watched: if it does not stay up, everything goes back")
        else:
            if report["apps"]:
                job.step("apps", "running", 50)
            _close(agent, report, "done")
            if report["apps"]:
                job.step("apps", "failed" if report["error"] else "done")
        job.result = {"bundle": report["name"], "outcome": report["state"]}
        job.finish(report["error"])
    except BaseException as error:
        code = getattr(error, "code", "internal_error")
        detail = getattr(error, "detail", "") or ("" if hasattr(error, "code") else type(error).__name__)
        job.say(f"failed: {code} {detail}".rstrip())
        for item in job.steps:
            if item["state"] == "running":
                item["state"] = "failed"
        failed = revert(agent, entries, journal["before"], job.say, chosen)
        job.say("everything is back to what was there" if not failed else f"did not come back: {', '.join(failed)}")
        _close(agent, report, "rollback_failed" if failed else "rolled_back", str(code), f"did not come back: {', '.join(failed)}" if failed else str(detail))
        job.result = {"bundle": report["name"], "outcome": report["state"]}
        job.finish(str(code))
    finally:
        agent.PRUNE_PROTECT.clear()


def install(agent: Any, data: dict[str, Any]) -> Any:
    """Starts the installation of the bundle that was looked at. `data`: plan_id, and downgrade_confirmed when something goes back to an older version."""
    chosen = settings(agent)
    if not chosen["enabled"]:
        raise agent.Refused(403, "bundle_off")
    if not _plan_lock.acquire(blocking=False):
        raise agent.Refused(409, "busy")
    try:
        if _busy(agent):
            raise agent.Refused(409, "busy")
        private = folder(agent)
        kept = _read_json(private / "plan.json")
        given = data.get("plan_id")
        if not kept or not isinstance(given, str) or not PLAN_ID.fullmatch(given) or not hmac.compare_digest(given, str(kept.get("plan_id", ""))):
            raise agent.Refused(409, "plan_changed")
        if float(kept.get("expires", 0)) < time.time():
            raise agent.Refused(409, "plan_expired")
        try:
            manifest = check_opened(private / "open", _signed(agent), agent.manifest_message)       # checked again, right before it is used
        except Rejected as error:
            raise agent.Refused(422, error.code) from None
        rows = rows_of(agent, manifest)
        if manifest["digest"] != kept["digest"] or [(r["component"], r["installed"], r["action"]) for r in rows] != [(r["component"], r["installed"], r["action"]) for r in kept["components"]]:
            raise agent.Refused(409, "plan_changed")
        apps = app_rows_of(agent, manifest)
        if [(r["app"], r["installed"], r["action"]) for r in apps] != [(r["app"], r["installed"], r["action"]) for r in kept.get("apps", [])]:
            raise agent.Refused(409, "plan_changed")
        wanted = [row for row in rows if row["action"] in ACTIONS_THAT_INSTALL]
        wanted_apps = [row for row in apps if row["action"] in ACTIONS_THAT_INSTALL]
        if not wanted and not wanted_apps:
            raise agent.Refused(422, "nothing_to_install")
        if any(row["action"] == "downgrade" for row in wanted) and data.get("downgrade_confirmed") is not True:
            raise agent.Refused(409, "downgrade_not_confirmed")
        if shutil.disk_usage(private).free < _minimum_free(agent) + 2 * manifest["unpacked"]:
            raise agent.Refused(422, "bundle_low_disk")
        (private / "plan.json").unlink(missing_ok=True)                  # good once
        steps: list[tuple[str, str]] = []
        for row in wanted:
            component = row["component"]
            parts = ["unpack", "install", *(["stage"] if component == "server" else []), "restart", "check"]
            steps += [(f"{component}.{part}", f"{component}: {part}") for part in parts]
        if wanted:
            steps.append(("health", "every service is well"))
        # With new helper scripts the apps are written by the watch over the restart, after this job has ended.
        if wanted_apps and not any(row["component"] == "devops" for row in wanted):
            steps.append(("apps", "the Android apps"))
        job = agent.Job("bundle", steps, label=str(manifest["name"]))
        report = {"name": manifest["name"], "state": "installing", "error": "", "detail": "", "job_id": job.id, "started": int(time.time()), "finished": 0,
                  "downgrade": any(row["action"] == "downgrade" for row in wanted),
                  "components": [{"component": row["component"], "from": row["installed"], "to": row["version"], "state": "waiting"} for row in wanted],
                  "apps": [{"app": row["app"], "version": row["version"], "version_code": row["version_code"], "state": "waiting"} for row in wanted_apps]}
        _write_json(private / "report.json", report)
        agent.remember(job)
    finally:
        _plan_lock.release()

    def work() -> None:
        with agent.WORK:
            _run(agent, job, manifest, wanted, report, chosen)
            agent.record_history(job)

    threading.Thread(target=work, daemon=True).start()
    return job


# ---- a run that was cut, and the watch over the restart of the helper -------------------------------------------------------------------------------

def boot_id() -> str:
    """The identifier of this start of the machine ("" when it cannot be read): a watcher made by systemd-run does not outlive it."""
    try:
        return Path(os.environ.get("ARMOR_BOOT_ID_FILE", "/proc/sys/kernel/random/boot_id")).read_text(encoding="ascii").strip()
    except OSError:
        return ""


def recover(agent: Any) -> str:
    """Called when the helper starts: undoes a run that was cut before it ended. Returns "" (nothing to do), "rolled_back", "rollback_failed" or "done"."""
    private = folder(agent)
    journal = _read_json(private / "journal.json")
    report = _read_json(private / "report.json") or {"name": "", "components": []}
    if journal is None:
        (private / "journal.json").unlink(missing_ok=True)
        return ""
    if journal.get("phase") == "restarting_helper":
        age = time.time() - float(journal.get("at", 0))
        rebooted = bool(journal.get("boot")) and bool(boot_id()) and journal.get("boot") != boot_id()
        if not rebooted and age < WATCH_STALE_SECONDS:
            # The watcher decides; if it is gone and leaves the journal, this looks again once its time is over.
            later = threading.Timer(min(WATCH_STALE_SECONDS, WATCH_STALE_SECONDS - age) + 1, recover, args=(agent,))
            later.daemon = True
            later.start()
            return ""
        _close(agent, report, "done")
        return "done"
    failed = revert(agent, list(journal.get("entries", [])), list(journal.get("before", [])), lambda line: print(f"armor-update-bundle: {line}", flush=True), settings(agent))
    state = "rollback_failed" if failed else "rolled_back"
    _close(agent, report, state, "run_interrupted", f"did not come back: {', '.join(failed)}" if failed else "")
    return state


def watch(agent: Any, pause_s: float = 6.0) -> str:
    """Run by systemd, from a copy of the old code, after the helper scripts were replaced: restarts the helper and keeps the new one only if it stays up."""
    private = folder(agent)
    journal = _read_json(private / "journal.json")
    report = _read_json(private / "report.json")
    if not journal or not report or journal.get("phase") != "restarting_helper":
        return ""
    chosen = settings(agent)
    before = list(journal.get("before", []))
    units = [str(agent.COMPONENTS["devops"]["service"]), "armor-maintenance"]
    agent.systemctl("restart", "armor-maintenance")
    time.sleep(pause_s)
    first = bool(agent.unit_active("armor-maintenance"))
    time.sleep(pause_s)
    bad = [] if first and agent.unit_active("armor-maintenance") else ["armor-maintenance"]
    bad += [unit for unit in wait_healthy(agent, before, chosen["wait_s"], 0) if unit not in bad]
    if not bad:
        _close(agent, report, "done")
        return "done"
    failed = revert(agent, list(journal.get("entries", [])), before, lambda line: print(f"armor-update-bundle: {line}", flush=True), chosen)
    for unit in units:
        agent.systemctl("restart", unit)
    state = "rollback_failed" if failed else "rolled_back"
    _close(agent, report, state, "unhealthy", f"not well: {', '.join(failed or bad)}")
    return state


def _helper_beside() -> Any:
    spec = importlib.util.spec_from_file_location("armor_maintenance_agent", Path(__file__).resolve().parent / "armor_maintenance_agent.py")
    if spec is None or spec.loader is None:
        raise SystemExit("armor_maintenance_agent.py is not next to this file")
    module = importlib.util.module_from_spec(spec)
    sys.modules["armor_maintenance_agent"] = module
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser(description="The watch over the restart of the maintenance helper after an update from a signed file")
    parser.add_argument("--watch", action="store_true", required=True)
    parser.parse_args()
    print(f"armor-update-bundle: {watch(_helper_beside()) or 'nothing to watch'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
