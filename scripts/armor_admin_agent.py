#!/usr/bin/env python3
# =============================================================================
# A.R.M.O.R. - ARMOR-DEVOPS/scripts/armor_admin_agent.py
# The one small program on the machine that is allowed to do the few privileged things Studio needs: start, stop and restart the A.R.M.O.R.
# services, edit their configuration files, and add or remove the accounts of the A.R.M.O.R. MQTT broker.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Why it exists: the A.R.M.O.R. server runs as the unprivileged user `armor`, with NoNewPrivileges and a read-only system, on purpose - it has no sudo and
# must not get any. Studio (for an administrator) still has to be able to restart a service or add the account of a new node, so the privileged part lives
# here, apart, with a closed list of what it can touch:
#   * only the units in SERVICES, with only start / stop / restart / reload;
#   * only the files in FILES, each at its own fixed path (a client never sends a path), with a size limit, a format check and a copy kept of the old one;
#   * only the broker accounts that mqtt_identity.sh knows how to make (it does the work, as it always did), never the password file itself.
# It listens on a Unix socket that only the group `armor` can open, and also wants a token (ARMOR_ADMIN_TOKEN, from a file only root and that group read).
# Writing the broker rules and the .env files is the most powerful thing it does, so it can be locked with ARMOR_ADMIN_SENSITIVE (open = as always, the
# default; second_token = a second, different secret is also needed; read_only = never from a request).
# It uses nothing but the Python standard library.
#
#   armor_admin_agent.py --socket /run/armor-admin.sock        # as root, by the systemd unit armor-admin.service
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import http.server
import json
import os
import re
import socketserver
import struct
import subprocess
import sys
import threading
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

PREFIX = Path(os.environ.get("ARMOR_PREFIX", "/opt/armor"))
SYSTEMCTL = os.environ.get("ARMOR_SYSTEMCTL", "systemctl")
SCRIPT_DIR = Path(__file__).resolve().parent
IDENTITY_SCRIPT = Path(os.environ.get("ARMOR_MQTT_IDENTITY", str(SCRIPT_DIR / "mqtt_identity.sh")))
FIREWALL_SCRIPT = Path(os.environ.get("ARMOR_FIREWALL_SCRIPT", str(SCRIPT_DIR / "firewall_core.sh")))
LAN_CERT_SCRIPT = Path(os.environ.get("ARMOR_LAN_CERT_SCRIPT", str(SCRIPT_DIR / "armor_lan_cert.py")))
MAX_FILE_BYTES = 64 * 1024
KEEP_BACKUPS = 5

# id -> (unit, what it is). More can be added with ARMOR_ADMIN_EXTRA_SERVICES="id=unit,id2=unit2" but never from a request.
SERVICES: dict[str, tuple[str, str]] = {
    "server": ("armor-server", "The A.R.M.O.R. server: sensors, alarms, cameras, history"),
    "studio": ("armor-studio", "Studio: the console you are looking at"),
    "mosquitto": ("armor-mosquitto", "The MQTT broker the nodes and the server talk through"),
    "network": ("armor-network", "The network watcher of this machine"),
    "ai": ("armor-server-ai", "The observation service: movement on the cameras, weighed with the radars (it recommends, the server decides)"),
    "voice": ("armor-voice", "The voice gateway: written and spoken commands (a closed list of sixteen)"),
    "backup": ("armor-backup", "The daily encrypted backup (it runs once a day; \"failed\" means the last one did not finish)"),
}
for pair in filter(None, os.environ.get("ARMOR_ADMIN_EXTRA_SERVICES", "").split(",")):
    key, _, unit = pair.partition("=")
    if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", key) and re.fullmatch(r"[A-Za-z0-9@_.-]{1,64}", unit):
        SERVICES[key] = (unit, "Extra service")
ACTIONS = {"start": ["start"], "stop": ["stop"], "restart": ["restart"], "reload": ["reload-or-restart"]}
# Pausing freezes the main process with SIGSTOP and resuming lets it go on with SIGCONT: nothing is lost, it just stops answering. The server and Studio
# cannot be paused - a paused console cannot be used to resume itself.
ACTIONS["pause"] = ["kill", "--signal=SIGSTOP", "--kill-whom=main"]
ACTIONS["resume"] = ["kill", "--signal=SIGCONT", "--kill-whom=main"]
NEVER_PAUSE = {"server", "studio"}
# Stopping or restarting the server cuts the request that asked for it: do not wait for the answer.
NO_BLOCK = {"armor-server", "armor-studio"}

# id -> (path relative to the prefix, format, the units to restart afterwards, what it is)
FILES: dict[str, tuple[str, str, tuple[str, ...], str]] = {
    "server.env": ("etc/armor.env", "env", ("server",), "Server settings: logins, tokens, ports, which addresses may log in"),
    "mqtt.env": ("etc/armor.mqtt.env", "env", ("server",), "How the server logs in to the MQTT broker"),
    "network.env": ("etc/armor.network.env", "env", ("server", "studio", "network"), "Shared by the server, Studio and the network watcher: addresses and TLS"),
    "reach.txt": ("etc/armor.reach", "reach", ("server", "studio"), "Other addresses the console may be opened from: one pair per line, the Studio address = the server address"),
    "mosquitto.conf": ("etc/mosquitto/mosquitto.conf", "conf", ("mosquitto",), "MQTT broker: port, authentication, storage and log"),
    "mosquitto.acl": ("etc/mosquitto/acl", "acl", ("mosquitto",), "MQTT broker: who may read and write which topic"),
}
SECRET_KEY = re.compile(r"(PASSWORD|SECRET|TOKEN|KEY|PASS)", re.IGNORECASE)
# What a compromised server must not be able to rewrite on its own: the broker rules, the .env files and the list of addresses the console is opened from (reach.txt) (and, because it edits the rules, the broker accounts).
SENSITIVE_MODES = ("open", "second_token", "read_only")
SENSITIVE_HEADER = "X-Armor-Admin-Sensitive-Token"
MIN_TOKEN_LENGTH = 24


def is_sensitive_file(file_id: str) -> bool:
    return file_id in FILES and (FILES[file_id][1] in ("env", "acl", "reach") or (FILES[file_id][1] == "conf" and Sensitive.conf))


class Sensitive:
    """How writes to the broker rules and the .env files are protected. Set at start-up from the environment, never from a request."""
    mode = "open"
    token = ""
    # ARMOR_ADMIN_SENSITIVE_CONF=1: the broker configuration is as sensitive as the rules (second secret, the administrator's code) and only a closed list of directives is taken
    conf = False


def configure_sensitive(mode: str, token: str, main_token: str = "") -> str | None:
    """Sets the protection; returns the reason it is unusable (None when fine). An unknown mode or a bad second secret never falls back to open."""
    if mode not in SENSITIVE_MODES:
        return "unknown_mode"
    if mode == "second_token" and (len(token) < MIN_TOKEN_LENGTH or hmac.compare_digest(token.encode(), main_token.encode())):
        return "second_token_missing_or_equal"
    Sensitive.mode, Sensitive.token = mode, token if mode == "second_token" else ""
    return None


def sensitive_status() -> dict[str, object]:
    return {"mode": Sensitive.mode, "protected": Sensitive.mode != "open", "files": [key for key in FILES if is_sensitive_file(key)],
            "conf_protected": Sensitive.conf, "warning": "open" if Sensitive.mode == "open" else ""}


# The directives of the broker configuration that may be written while ARMOR_ADMIN_SENSITIVE_CONF=1. The ones that decide who may connect or read are checked on top (check_broker_conf).
BROKER_DIRECTIVES = frozenset({
    "listener", "port", "bind_address", "protocol", "allow_anonymous", "password_file", "acl_file", "per_listener_settings", "persistence", "persistence_location", "autosave_interval",
    "log_dest", "log_type", "log_timestamp", "connection_messages", "max_connections", "max_keepalive", "max_packet_size", "message_size_limit", "max_queued_messages", "max_inflight_messages",
    "certfile", "keyfile", "cafile", "capath", "require_certificate", "use_identity_as_username", "tls_version", "ciphers",
})
BROKER_FIXED_PATHS = ("password_file", "acl_file")


def broker_conf_directives(content: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for line in content.splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            name, _, value = text.partition(" ")
            out.append((name, value.strip()))
    return out


def check_broker_conf(content: str, current: str) -> None:
    """With ARMOR_ADMIN_SENSITIVE_CONF=1: only listed directives; no anonymous access; no plugin or include; the files of the accounts and of the rules stay the ones the installation has."""
    now = broker_conf_directives(content)
    before = {name: value for name, value in broker_conf_directives(current) if name in BROKER_FIXED_PATHS}
    seen_fixed: dict[str, str] = {}
    for name, value in now:
        if name not in BROKER_DIRECTIVES:
            raise Refused(422, f"directive_not_allowed:{name[:40]}")
        if name == "allow_anonymous" and value.lower() != "false":
            raise Refused(422, "anonymous_access_not_allowed")
        if name in BROKER_FIXED_PATHS:
            if before.get(name) != value:
                raise Refused(422, f"{name}_cannot_change")
            seen_fixed[name] = value
    for name in before:
        if name not in seen_fixed:
            raise Refused(422, f"{name}_cannot_be_removed")


def require_sensitive(given: str) -> None:
    if Sensitive.mode == "read_only":
        raise Refused(403, "sensitive_read_only")
    if Sensitive.mode == "second_token" and not (Sensitive.token and hmac.compare_digest(given.encode(), Sensitive.token.encode())):
        raise Refused(403, "sensitive_token_required")


ROLES = {"node", "hmi-node", "solar-node", "electrical-node", "network-node", "alarm-node", "consumer", "device", "bridge"}
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
USER = re.compile(r"(field-node|hmi-node|solar-node|electrical-node|network-node|alarm-node|alarm|device|bridge)-[a-z0-9][a-z0-9_-]{0,63}")


class Refused(Exception):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(code)
        self.status, self.code = status, code


def run(command: list[str], timeout: float = 30.0) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)


# ---- services -----------------------------------------------------------------------------------------------------------------------------------

def is_stopped_by_signal(pid: int) -> bool:
    """True when the process is frozen (state T in /proc/<pid>/stat): a paused service is still "active" for systemd."""
    if pid <= 0:
        return False
    try:
        text = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return text[text.rfind(")") + 2:text.rfind(")") + 3] == "T"


def service_state(service_id: str) -> dict[str, object]:
    unit, description = SERVICES[service_id]
    shown = run([SYSTEMCTL, "show", unit, "--no-pager", "--property=LoadState,ActiveState,SubState,UnitFileState,MainPID,ActiveEnterTimestamp"])
    fields = dict(line.split("=", 1) for line in shown.stdout.splitlines() if "=" in line)
    pid = int(fields.get("MainPID", "0") or 0)
    return {
        "id": service_id, "unit": unit, "description": description,
        "installed": fields.get("LoadState", "not-found") != "not-found",
        "active": fields.get("ActiveState", "unknown"), "sub": fields.get("SubState", ""),
        "enabled": fields.get("UnitFileState", ""), "pid": pid, "since": fields.get("ActiveEnterTimestamp", ""), "paused": is_stopped_by_signal(pid),
    }


def service_action(service_id: str, action: str) -> dict[str, object]:
    if service_id not in SERVICES:
        raise Refused(404, "unknown_service")
    if action not in ACTIONS:
        raise Refused(422, "unknown_action")
    if action == "pause" and service_id in NEVER_PAUSE:
        raise Refused(422, "cannot_pause")
    unit = SERVICES[service_id][0]
    command = [SYSTEMCTL] + (["--no-block"] if unit in NO_BLOCK and action != "start" else []) + ACTIONS[action] + [unit]
    done = run(command, timeout=60.0)
    if done.returncode != 0:
        raise Refused(502, "systemctl_failed")
    return {"ok": True, "service": service_id, "action": action}


# ---- hiding the secrets of the .env files -------------------------------------------------------------------------------------------------------
# What this agent returns of an .env file never holds a secret: the value of every secret key is replaced by a mask, and an address that carries a
# login (mqtt://user:secret@host, https://host/hook?token=...) loses its secret. When the file is saved with a mask where a secret was, the value it had
# is put back from the file on disk, so the server and the console never hold the originals. The same rules and vectors as ARMOR-COMMON's
# env_masking.json (scripts/test_admin_agent.py compares them with the copy in scripts/env_masking.json).
ENV_MASK = "********"
ENV_SECRET_KEY = re.compile(r"(PASSWORD|SECRET|TOKEN|KEY|PASS|WEBHOOK_ID)", re.IGNORECASE)
# a line that names a value: `KEY=value`, also behind `export`, commented out or with spaces around the `=`
ENV_LINE = re.compile(r"^(\s*(?:#+[ \t]*)?(?:export[ \t]+)?)([A-Za-z_][A-Za-z0-9_]*)([ \t]*=[ \t]*)((?:[^ \t\n].*?)??)(\r?)$")    # a value never starts with a space: the spaces are the `=`'s alone, so no long run is read twice
# everything between `://` and the last `@` before the next address of the value: the login, whatever characters it has
ENV_SPACE = re.compile(r"\s")    # cut and searched without a pattern that goes back over the text: see login_end
ENV_QUERY = re.compile(r"([?&](?:token|key|secret|password|pass)=)[^&\s]+", re.IGNORECASE)
ENVENV_QUERY_EDITED = re.compile(r"([?&])(token|key|secret|password|pass)=\*\*\*", re.IGNORECASE)


def hidden_authority(login: str) -> str | None:
    """How a login is shown, or None when what stands before the `@` is not a login (the path of an address)."""
    if ":" in login:
        return login.split(":", 1)[0] + ":***"
    return None if not login or "/" in login or "?" in login or "#" in login else "***"


def login_end(part: str) -> int:
    """Where the login of the text that follows a `://` ends: its last `@` before the first space, or -1."""
    space = ENV_SPACE.search(part)
    return part.rfind("@", 0, space.start() if space else len(part))


def replace_logins(value: str, shown: Callable[[str], str | None]) -> str:
    """`value` with the login of each address replaced by what `shown` gives for it; None leaves it as it is."""
    head, *parts = value.split("://")
    out = [head]
    for part in parts:
        end = login_end(part)
        new = None if end < 0 else shown(part[:end])
        out.append(part if new is None else new + part[end:])
    return "://".join(out)


def hide_login(value: str) -> str:
    """An address that carries a login without the secret; any other value as it is."""
    return ENV_QUERY.sub(lambda m: m.group(1) + "***", replace_logins(value, hidden_authority))


def restore_login(edited: str, before: str) -> str:
    found = (part[:end] for part in before.split("://")[1:] if (end := login_end(part)) >= 0)
    logins = [login for login in found if hidden_authority(login) is not None]
    used: set[int] = set()

    def authority(shown: str) -> str | None:
        if shown != "***" and not shown.endswith(":***"):
            return None
        # the one of the same user name first, each original only once
        for index, login in enumerate(logins):
            if index not in used and hidden_authority(login) == shown:
                used.add(index)
                return login
        return None

    out = replace_logins(edited, authority)

    def query(match: re.Match[str]) -> str:
        original = re.search(r"[?&]" + re.escape(match.group(2)) + r"=([^&\s]+)", before, re.IGNORECASE)
        return match.group(0) if original is None else match.group(1) + match.group(2) + "=" + original.group(1)

    return ENVENV_QUERY_EDITED.sub(query, out)


def mask_env(content: str) -> str:
    """The text of an environment file with the value of every secret replaced by the mask."""
    mask, secret = ENV_MASK, ENV_SECRET_KEY
    out = []
    for line in content.split("\n"):
        match = ENV_LINE.match(line)
        if match is None or match.group(4) == "":
            out.append(line)
            continue
        lead, key, equals, value, ending = match.groups()
        shown = mask if secret.search(key) else hide_login(value)
        out.append(line if shown == value else f"{lead}{key}{equals}{shown}{ending}")
    return "\n".join(out)


def unmask_env(edited: str, current: str) -> dict[str, str]:
    """What was edited with every hidden value given back the value it had: ``{"content": ...}``, or ``{"missing": KEY}`` for a mask whose key is not in the file any more."""
    mask = ENV_MASK
    live: dict[str, str] = {}
    commented: dict[str, list[str]] = {}   # the commented-out lines of a name, in the order of the file
    for line in current.split("\n"):
        match = ENV_LINE.match(line)
        if match is None:
            continue
        if "#" in match.group(1):
            commented.setdefault(match.group(2), []).append(match.group(4))
        else:
            live[match.group(2)] = match.group(4)
    missing = ""
    seen: dict[str, int] = {}
    out = []
    for line in edited.split("\n"):
        match = ENV_LINE.match(line)
        if match is None:
            out.append(line)
            continue
        lead, key, equals, value, ending = match.groups()
        if "#" in lead:
            earlier = commented.get(key, [])
            index = seen.get(key, 0)
            seen[key] = index + 1
            before = earlier[min(index, len(earlier) - 1)] if earlier else live.get(key)
        else:
            before = live.get(key)
            if before is None and commented.get(key):
                before = commented[key][0]   # a line that was commented out and is put back
        if value != mask and before is not None and hide_login(before) != before and "***" in value:
            out.append(f"{lead}{key}{equals}{restore_login(value, before)}{ending}")
        elif value != mask:
            out.append(line)
        elif before is None:
            missing = key
            out.append(line)
        else:
            out.append(f"{lead}{key}{equals}{before}{ending}")
    return {"missing": missing} if missing else {"content": "\n".join(out)}


# ---- files --------------------------------------------------------------------------------------------------------------------------------------

def file_path(file_id: str) -> Path:
    if file_id not in FILES:
        raise Refused(404, "unknown_file")
    return PREFIX / FILES[file_id][0]


def check_content(fmt: str, content: str) -> None:
    raw = content.encode("utf-8")
    if len(raw) > MAX_FILE_BYTES:
        raise Refused(413, "file_too_large")
    if "\x00" in content:
        raise Refused(422, "invalid_content")
    for number, line in enumerate(content.splitlines(), start=1):
        if len(line) > 1024:
            raise Refused(422, f"line_too_long:{number}")
        text = line.strip()
        if text == "" or text.startswith("#"):
            continue
        if fmt == "env" and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", text):
            raise Refused(422, f"invalid_line:{number}")
        if fmt == "acl" and not re.match(r"(user|topic|pattern)\s", text):
            raise Refused(422, f"invalid_line:{number}")
        if fmt == "reach" and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?=https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?", text):
            raise Refused(422, f"invalid_line:{number}")
        if fmt == "conf" and not re.match(r"[A-Za-z_][A-Za-z0-9_]*(\s|$)", text):
            raise Refused(422, f"invalid_line:{number}")


def read_file(file_id: str) -> dict[str, object]:
    path = file_path(file_id)
    _, fmt, units, description = FILES[file_id]
    try:
        content = path.read_text(encoding="utf-8")
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        return {"id": file_id, "path": str(path), "format": fmt, "description": description, "units": list(units), "exists": False, "content": "", "mtime": 0}
    except UnicodeDecodeError:   # saved in another encoding: shown as a refusal, never rewritten with replaced characters
        raise Refused(422, "file_not_utf8") from None
    answer: dict[str, object] = {"id": file_id, "path": str(path), "format": fmt, "description": description, "units": list(units), "exists": True, "content": content, "mtime": mtime}
    if fmt == "env":        # the secrets never leave this program; a save with a mask where one was gets the value back below
        answer["content"] = mask_env(content)
        answer["masked"] = True
    return answer


def listed_file(file_id: str) -> dict[str, object]:
    """The entry of one file in the list, without its content: a file that cannot be read as text does not hide the others."""
    try:
        return {key: value for key, value in read_file(file_id).items() if key != "content"}
    except Refused:
        path = file_path(file_id)
        _, fmt, units, description = FILES[file_id]
        return {"id": file_id, "path": str(path), "format": fmt, "description": description, "units": list(units), "exists": True, "mtime": path.stat().st_mtime, "unreadable": True}


def write_file(file_id: str, content: str, expect_mtime: float | None) -> dict[str, object]:
    path = file_path(file_id)
    fmt = FILES[file_id][1]
    existing = path.exists()
    if fmt == "env" and ENV_MASK in content:
        try:
            current = path.read_text(encoding="utf-8") if existing else ""
        except UnicodeDecodeError:
            raise Refused(422, "file_not_utf8") from None
        given = unmask_env(content, current)
        if "missing" in given:
            raise Refused(422, f"masked_value_without_original:{given['missing']}")
        content = given["content"]
    check_content(fmt, content)
    if existing and expect_mtime is not None and not abs(path.stat().st_mtime - expect_mtime) <= 0.5:   # written so that a number that is not one (NaN) counts as a change
        raise Refused(409, "file_changed")      # somebody else wrote it since it was read
    path.parent.mkdir(parents=True, exist_ok=True)
    if existing:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(f"{path.name}.bak-{stamp}")
        # Private from the first byte: the copy of a file with secrets is never readable by others, not even for the moment between writing and changing its mode.
        descriptor = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(path.read_bytes())
        os.chmod(backup, 0o600)
        old = sorted(path.parent.glob(f"{path.name}.bak-*"))
        for stale in old[:-KEEP_BACKUPS]:
            stale.unlink(missing_ok=True)
        info = path.stat()
        owner, group, mode = info.st_uid, info.st_gid, info.st_mode & 0o7777
    else:
        owner, group, mode = os.getuid(), os.getgid(), 0o640
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
        if hasattr(os, "chown"):
            try:
                os.chown(temporary, owner, group)
            except PermissionError:
                pass
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return {"ok": True, "id": file_id, "mtime": path.stat().st_mtime}


# ---- the broker's accounts ----------------------------------------------------------------------------------------------------------------------

def broker_uses_dynsec() -> bool:
    """A broker moved to the dynamic-security plugin no longer reads the password and ACL files: changing them from here would change nothing while looking as if it had."""
    return (PREFIX / "etc/mosquitto/dynamic-security.json").is_file()


def refuse_dynsec() -> None:
    if broker_uses_dynsec():
        raise Refused(409, "broker_uses_dynsec")


def parse_accounts(acl_text: str) -> list[dict[str, object]]:
    accounts: list[dict[str, object]] = []
    current: dict[str, object] | None = None
    for line in acl_text.splitlines():
        text = line.strip()
        if text.startswith("user "):
            current = {"user": text[5:].strip(), "topics": []}
            accounts.append(current)
        elif text == "":
            current = None
        elif current is not None and text.startswith(("topic ", "pattern ")):
            cast = current["topics"]
            assert isinstance(cast, list)
            cast.append(text)
    for account in accounts:
        user = str(account["user"])
        match = USER.fullmatch(user)
        account["role"] = match.group(1) if match else "other"
        account["manageable"] = bool(match)
        account["name"] = user[len(match.group(1)) + 1:] if match else user
    return accounts


def list_accounts() -> dict[str, object]:
    acl = PREFIX / "etc/mosquitto/acl"
    try:
        return {"accounts": parse_accounts(acl.read_text(encoding="utf-8"))}
    except FileNotFoundError:
        return {"accounts": [], "installed": False}


def identity(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    environment = dict(os.environ, ARMOR_PREFIX=str(PREFIX))
    return subprocess.run(["bash", str(IDENTITY_SCRIPT), *arguments], capture_output=True, text=True, timeout=60, check=False, env=environment)


def add_account(role: str, name: str, rotate: bool = False) -> dict[str, object]:
    """A new identity, or with `rotate` a new password for one that exists (one step: the old password works until the new one is written, and the ACL is not touched)."""
    if role not in ROLES:
        raise Refused(422, "unknown_role")
    if not NAME.fullmatch(name):
        raise Refused(422, "invalid_name")
    refuse_dynsec()
    done = identity(["rotate" if rotate else "add", role, name])
    if done.returncode != 0:
        message = (done.stderr or done.stdout).strip().splitlines()[-1:] or [""]
        raise Refused(409 if "already exists" in message[0] else 502, "identity_failed")
    values = dict(line.split(": ", 1) for line in done.stdout.splitlines() if ": " in line)
    return {"ok": True, "user": values.get("user", ""), "password": values.get("password", "")}


def remove_account(user: str) -> dict[str, object]:
    if not USER.fullmatch(user):
        raise Refused(422, "invalid_user")
    refuse_dynsec()
    done = identity(["remove", user])
    if done.returncode != 0:
        raise Refused(502, "identity_failed")
    return {"ok": True, "user": user}


# ---- local approval: the one-time code of the administrator's authenticator ----------------------------------------------------------------------
# Changing the broker rules from here (the ACL file, and the two switches below) can need a six-digit code of RFC 6238 (TOTP). The secret is the file of the maintenance
# agent (ARMOR_MAINT_TOTP_FILE, default etc/maint.totp, made by `armor_maintenance_agent.py --totp-enroll`), so the administrator has one authenticator for both. While that
# file does not exist the check is off for the ACL file (nothing is locked out by an update of this program); the two switches are new and refuse to work until it exists.
# A code is good once in this program (it is not shared with the maintenance agent: a code spent there can be tried here inside its 90 seconds).
TOTP_HEADER = "X-Armor-Maint-Totp"
TOTP_STEP_S = 30
TOTP_WINDOW = 1
_totp_last_counter = [0]
_totp_lock = threading.Lock()

_totp_failures = {"count": 0, "until": 0.0}


def totp_lockout_settings() -> tuple[int, float, float] | None:
    """(wrong codes before the lock, first lock in seconds, longest lock in seconds) from the environment file, or None when the lock is switched off (ARMOR_MAINT_TOTP_LOCKOUT=0)."""
    if os.environ.get("ARMOR_MAINT_TOTP_LOCKOUT", "1").strip().lower() in ("0", "off", "no", "false"):
        return None

    def number(name: str, default: int, low: int, high: int) -> int:
        try:
            return min(high, max(low, int(os.environ.get(name, "").strip() or default)))
        except ValueError:
            return default

    return number("ARMOR_MAINT_TOTP_FAILURES", 5, 1, 100), float(number("ARMOR_MAINT_TOTP_LOCK_S", 30, 1, 86400)), float(number("ARMOR_MAINT_TOTP_LOCK_MAX_S", 3600, 1, 604800))


def totp_lock_wait(now: float | None = None) -> int:
    """Seconds still to wait before a code is looked at again (0 when the door is open)."""
    left = _totp_failures["until"] - (time.time() if now is None else now)
    return int(left) + 1 if left > 0 else 0


def totp_failed(now: float | None = None) -> None:
    """Counts a wrong code. From the allowed number on, the door closes for a time that doubles with every further wrong code up to the longest lock."""
    settings = totp_lockout_settings()
    if settings is None:
        return
    allowed, first, longest = settings
    with _totp_lock:
        _totp_failures["count"] += 1
        beyond = _totp_failures["count"] - allowed
        if beyond >= 0:
            _totp_failures["until"] = (time.time() if now is None else now) + min(longest, first * (2 ** min(beyond, 30)))


def totp_cleared() -> None:
    """A right code opens the door again and forgets the wrong ones."""
    with _totp_lock:
        _totp_failures["count"] = 0
        _totp_failures["until"] = 0.0


def totp_file() -> Path:
    return Path(os.environ.get("ARMOR_MAINT_TOTP_FILE", str(PREFIX / "etc" / "maint.totp")))


def totp_code(secret_base32: str, counter: int, digits: int = 6) -> str:
    """The code of RFC 6238 (HMAC-SHA1) for one time step."""
    text = secret_base32.strip().replace(" ", "").upper()
    key = base64.b32decode(text + "=" * (-len(text) % 8))
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    return str((struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)).zfill(digits)


def totp_accepts(secret_base32: str, code: str, now: float | None = None) -> bool:
    """Whether `code` is the code of the current step or one next to it and has not been used. A good code is spent."""
    if not (isinstance(code, str) and len(code) == 6 and code.isascii() and code.isdigit()):
        return False
    counter = int((time.time() if now is None else now) // TOTP_STEP_S)
    with _totp_lock:
        for step in range(counter - TOTP_WINDOW, counter + TOTP_WINDOW + 1):
            if step > _totp_last_counter[0] and hmac.compare_digest(totp_code(secret_base32, step), code):
                _totp_last_counter[0] = step
                return True
    return False


def require_approval(code: str, enrolled_required: bool = False) -> None:
    """Refuses a change of the broker rules without a current code when the authenticator is set up; with `enrolled_required` it refuses too while it is not."""
    path = totp_file()
    if not path.is_file():
        if enrolled_required:
            raise Refused(403, "totp_not_enrolled")
        return
    if not code:
        raise Refused(401, "totp_required")
    if totp_lock_wait() > 0:
        raise Refused(429, "totp_locked")
    if not totp_accepts(path.read_text(encoding="ascii").strip(), code):
        totp_failed()
        raise Refused(401, "totp_invalid")
    totp_cleared()


# ---- the two switches of the broker rules that no install turns on ------------------------------------------------------------------------------
# `battery-write NODE on|off` lets the server send an order to write to the batteries of one solar node; `alarm-state-relay on|off` lets the server publish again, signed,
# the state of the alarm panels. Both are lines of the broker rules that mqtt_identity.sh writes; here they are asked for one at a time, always with a code.
RELAYS = ("battery-write", "alarm-state-relay")
SERVER_BATTERY_LINE = re.compile(r"topic write armor/solar/([a-z0-9][a-z0-9_-]{0,63})/maintenance/command")


def relay_status() -> dict[str, object]:
    """Which of the two switches are on, read from the block of the server in the broker rules."""
    try:
        text = (PREFIX / "etc/mosquitto/acl").read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return {"installed": False, "battery_write": [], "alarm_state_relay": False}
    inside = False
    battery: list[str] = []
    alarm = False
    for line in text.splitlines():
        if line.startswith("user "):
            inside = line.strip() == "user armor-server"
        elif inside:
            found = SERVER_BATTERY_LINE.fullmatch(line.strip())
            if found:
                battery.append(found.group(1))
            elif line.strip() == "topic write armor/alarm/+/state":
                alarm = True
    return {"installed": True, "battery_write": sorted(set(battery)), "alarm_state_relay": alarm,
            "approval": "totp" if totp_file().is_file() else "not_enrolled"}


def set_relay(kind: str, node: str, state: str) -> dict[str, object]:
    if kind not in RELAYS:
        raise Refused(404, "not_found")
    if state not in ("on", "off"):
        raise Refused(422, "invalid_state")
    if kind == "battery-write" and not NAME.fullmatch(node):
        raise Refused(422, "invalid_name")
    refuse_dynsec()
    done = identity([kind, node, state] if kind == "battery-write" else [kind, state])
    if done.returncode != 0:
        message = (done.stderr or done.stdout).strip().splitlines()[-1:] or [""]
        raise Refused(409 if "does not exist" in message[0] else 502, "identity_failed")
    return {"ok": True, "relay": kind, "node": node if kind == "battery-write" else "", "state": state, **relay_status()}


# ---- the host firewall --------------------------------------------------------------------------------------------------------------------------
# The one switch of the firewall that Studio may ask for: whether the field network may also reach the server's port over HTTP (firewall_core.sh --field-http, off unless given).
# The agent never builds rules: firewall_core.sh reads what `apply` was given from /etc/armor (ARMOR_FIREWALL_DIR), changes that one word and loads the table again, after
# nft has checked it. Without rules loaded by `apply` there is nothing to change and the answer says so.

def firewall_dir() -> Path:
    return Path(os.environ.get("ARMOR_FIREWALL_DIR", "/etc/armor"))


def firewall_status() -> dict[str, object]:
    """Whether the rules of firewall_core.sh are loaded by `apply` and whether the field network may reach the server over HTTP."""
    try:
        words = (firewall_dir() / "firewall.options").read_text(encoding="utf-8").split()
    except FileNotFoundError:
        return {"installed": False, "field_http": False, "approval": "totp" if totp_file().is_file() else "not_enrolled"}
    return {"installed": True, "field_http": "--field-http" in words, "approval": "totp" if totp_file().is_file() else "not_enrolled"}


def set_field_http(state: str) -> dict[str, object]:
    if state not in ("on", "off"):
        raise Refused(422, "invalid_state")
    if not firewall_status()["installed"]:
        raise Refused(409, "firewall_not_loaded")
    environment = dict(os.environ, ARMOR_FIREWALL_DIR=str(firewall_dir()))
    done = subprocess.run(["bash", str(FIREWALL_SCRIPT), "field-http", state], capture_output=True, text=True, timeout=60, check=False, env=environment)
    if done.returncode != 0:
        raise Refused(502, "firewall_failed")
    return {"ok": True, "state": state, **firewall_status()}


# ---- the local certificate authority of the LAN --------------------------------------------------------------------------------------------------
# Studio asks, always with a code, for the authority and the certificate of the machine's address to be made, renewed or replaced; armor_lan_cert.py does the work (the key of the
# authority stays in its folder, mode 0600, and is never read, printed or sent here). The lifetimes and the days before the end at which it warns are in its settings file, lan-ca.json.
LAN_CA_ACTIONS = ("setup", "renew", "rotate")
LAN_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}\.(lan|local)")
LAN_IP = re.compile(r"\d{1,3}(\.\d{1,3}){3}")


def lan_cert(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(LAN_CERT_SCRIPT), *arguments], capture_output=True, text=True, timeout=120, check=False)


def lan_ca_status() -> dict[str, object]:
    """The state of the authority and of the certificate, with the warning when either is within `renew_days` of its end (the number is in lan-ca.json)."""
    if not LAN_CERT_SCRIPT.is_file():
        return {"installed": False, "approval": "totp" if totp_file().is_file() else "not_enrolled"}
    done = lan_cert(["status"])
    if done.returncode != 0:
        raise Refused(502, "lan_ca_failed")
    out: dict[str, object] = {"installed": True, "approval": "totp" if totp_file().is_file() else "not_enrolled", "enabled": False, "authority": None, "certificate": None}
    renew = 30
    for line in done.stdout.splitlines():
        key, _, rest = line.partition(":")
        rest = rest.strip()
        if key == "switch":
            out["enabled"] = rest == "on"
        elif key == "renew_days" and rest.isdigit():
            renew = int(rest)
        elif key in ("authority", "certificate"):
            found = re.fullmatch(r"(\d+) days left, SHA-256 ([0-9A-Fa-f:]+)", rest)
            out[key] = {"days_left": int(found.group(1)), "sha256": found.group(2)} if found else None
    out["renew_days"] = renew
    out["expiring"] = [name for name in ("authority", "certificate") if isinstance(out[name], dict) and int(out[name]["days_left"]) <= renew]   # type: ignore[index]
    return out


def lan_ca_order(action: str, ip: str, names: object) -> dict[str, object]:
    """`setup` makes the authority (and switches it on) and the certificate of `ip`; `renew` makes a new certificate with the same authority; `rotate` puts the authority aside and makes a new one,
    after which every device has to install the new authority again."""
    if action not in LAN_CA_ACTIONS:
        raise Refused(422, "invalid_action")
    if not LAN_CERT_SCRIPT.is_file():
        raise Refused(409, "lan_ca_not_installed")
    if not isinstance(ip, str) or not LAN_IP.fullmatch(ip):
        raise Refused(422, "invalid_ip")
    wanted = names if isinstance(names, list) else []
    if len(wanted) > 4 or not all(isinstance(name, str) and LAN_NAME.fullmatch(name) for name in wanted):
        raise Refused(422, "invalid_names")
    if action == "rotate":
        done = lan_cert(["remove"])
        if done.returncode != 0:
            raise Refused(502, "lan_ca_failed")
    arguments = ["setup", "--ip", ip, "--enable"]
    for name in wanted:
        arguments += ["--name", str(name)]
    if action == "renew":
        arguments.append("--force")
    done = lan_cert(arguments)
    if done.returncode != 0:
        raise Refused(422 if done.returncode == 2 else 502, "lan_ca_refused" if done.returncode == 2 else "lan_ca_failed")
    return {"ok": True, "action": action, "devices_must_reinstall": action == "rotate", **lan_ca_status()}


# ---- the socket ---------------------------------------------------------------------------------------------------------------------------------

MAX_DRAIN_BYTES = 1024 * 1024   # of a body that is refused: read and thrown away before the answer
DRAIN_SECONDS = 5


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "armor-admin"
    token = ""

    def log_message(self, format: str, *args: object) -> None:       # the audit trail is the server's; stay quiet on the console
        return

    def address_string(self) -> str:
        return "unix"

    body_read = False

    def drain(self) -> None:
        """Read what was sent and not asked for yet: closing with it unread breaks the caller's send, and the answer can be lost."""
        if self.body_read:
            return
        self.body_read = True
        try:
            left = min(int(self.headers.get("Content-Length") or 0), MAX_DRAIN_BYTES)
            self.connection.settimeout(DRAIN_SECONDS)
            while left > 0:
                chunk = self.rfile.read1(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
        except (OSError, ValueError):
            pass

    def reply(self, status: int, body: object) -> None:
        self.drain()
        payload = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def body(self) -> dict[str, object]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise Refused(400, "bad_length") from None
        if length < 0:
            raise Refused(400, "bad_length")
        if length > MAX_FILE_BYTES + 4096:
            raise Refused(413, "body_too_large")
        raw = self.rfile.read(length) if length else b"{}"
        self.body_read = True
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except ValueError as error:
            raise Refused(400, "invalid_json") from error
        if not isinstance(data, dict):
            raise Refused(400, "invalid_json")
        return data

    def route(self, method: str) -> None:
        try:
            given = self.headers.get("X-Armor-Admin-Token", "")
            if not self.token or not hmac.compare_digest(given.encode(), self.token.encode()):
                raise Refused(401, "unauthorized")
            parts = [part for part in self.path.split("?", 1)[0].split("/") if part]
            if parts[:1] != ["v1"]:
                raise Refused(404, "not_found")
            parts = parts[1:]
            sensitive_given = self.headers.get(SENSITIVE_HEADER, "")
            if method == "GET" and parts == ["status"]:
                self.reply(200, {"sensitive_writes": sensitive_status(), "approval": "totp" if totp_file().is_file() else "not_enrolled",
                                 "broker_auth": "dynsec" if broker_uses_dynsec() else "acl"})
            elif method == "GET" and parts == ["services"]:
                self.reply(200, {"services": [service_state(key) for key in SERVICES]})
            elif method == "POST" and len(parts) == 3 and parts[0] == "services":
                self.reply(200, service_action(parts[1], parts[2]))
            elif method == "GET" and parts == ["files"]:
                self.reply(200, {"files": [listed_file(key) for key in FILES]})
            elif method == "GET" and len(parts) == 2 and parts[0] == "files":
                self.reply(200, read_file(parts[1]))
            elif method == "PUT" and len(parts) == 2 and parts[0] == "files":
                file_path(parts[1])   # an unknown file is a 404 before anything else
                if FILES[parts[1]][1] == "acl":
                    refuse_dynsec()
                if is_sensitive_file(parts[1]):
                    require_sensitive(sensitive_given)
                if FILES[parts[1]][1] == "acl" or (FILES[parts[1]][1] == "conf" and Sensitive.conf):
                    require_approval(self.headers.get(TOTP_HEADER, ""))
                data = self.body()
                content = data.get("content")
                if not isinstance(content, str):
                    raise Refused(422, "invalid_content")
                if FILES[parts[1]][1] == "conf" and Sensitive.conf:
                    try:
                        current = file_path(parts[1]).read_text(encoding="utf-8")
                    except OSError:
                        current = ""
                    check_content("conf", content)
                    check_broker_conf(content, current)
                expect = data.get("expect_mtime")
                result = write_file(parts[1], content, float(expect) if isinstance(expect, (int, float)) else None)
                restarted: list[str] = []
                if data.get("restart") is True:
                    for service_id in FILES[parts[1]][2]:
                        service_action(service_id, "restart")
                        restarted.append(service_id)
                self.reply(200, {**result, "restarted": restarted})
            elif method == "GET" and parts == ["mqtt", "accounts"]:
                self.reply(200, list_accounts())
            elif method == "POST" and parts == ["mqtt", "accounts"]:
                require_sensitive(sensitive_given)
                data = self.body()
                self.reply(200, add_account(str(data.get("role", "")), str(data.get("name", "")), data.get("rotate") is True))
            elif method == "DELETE" and len(parts) == 3 and parts[:2] == ["mqtt", "accounts"]:
                require_sensitive(sensitive_given)
                self.reply(200, remove_account(parts[2]))
            elif method == "GET" and parts == ["mqtt", "relays"]:
                self.reply(200, relay_status())
            elif method == "POST" and len(parts) == 3 and parts[:2] == ["mqtt", "relays"] and parts[2] in RELAYS:
                require_sensitive(sensitive_given)
                require_approval(self.headers.get(TOTP_HEADER, ""), enrolled_required=True)
                data = self.body()
                self.reply(200, set_relay(parts[2], str(data.get("node", "")), str(data.get("state", ""))))
            elif method == "GET" and parts == ["firewall"]:
                self.reply(200, firewall_status())
            elif method == "POST" and parts == ["firewall", "field-http"]:
                require_sensitive(sensitive_given)
                require_approval(self.headers.get(TOTP_HEADER, ""), enrolled_required=True)
                self.reply(200, set_field_http(str(self.body().get("state", ""))))
            elif method == "GET" and parts == ["lan-ca"]:
                self.reply(200, lan_ca_status())
            elif method == "POST" and parts == ["lan-ca"]:
                require_sensitive(sensitive_given)
                require_approval(self.headers.get(TOTP_HEADER, ""), enrolled_required=True)
                data = self.body()
                self.reply(200, lan_ca_order(str(data.get("action", "")), str(data.get("ip", "")), data.get("names", [])))
            else:
                raise Refused(404, "not_found")
        except Refused as refusal:
            self.reply(refusal.status, {"error": refusal.code})
        except subprocess.TimeoutExpired:
            self.reply(504, {"error": "timeout"})
        except Exception:                                  # a bug here must never take the machine's services down with it
            self.reply(500, {"error": "internal_error"})

    def do_GET(self) -> None: self.route("GET")
    def do_POST(self) -> None: self.route("POST")
    def do_PUT(self) -> None: self.route("PUT")
    def do_DELETE(self) -> None: self.route("DELETE")


class UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):                                  # type: ignore[no-untyped-def]
        request, _ = super().get_request()
        return request, ("unix", 0)


def serve(socket_path: str, token: str, group: str | None) -> None:
    path = Path(socket_path)
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    Handler.token = token
    server = UnixServer(socket_path, Handler)
    os.chmod(socket_path, 0o660)
    if group:
        import grp
        os.chown(socket_path, 0, grp.getgrnam(group).gr_gid)
    print(f"armor-admin listening on {socket_path}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Privileged helper of A.R.M.O.R. Studio's administration screens")
    parser.add_argument("--socket", default="/run/armor-admin.sock")
    parser.add_argument("--group", default="armor", help="the group allowed to open the socket")
    arguments = parser.parse_args()
    token = os.environ.get("ARMOR_ADMIN_TOKEN", "")
    if len(token) < 24:
        print("ARMOR_ADMIN_TOKEN must be set (at least 24 characters)", file=sys.stderr)
        return 2
    mode = os.environ.get("ARMOR_ADMIN_SENSITIVE", "open").strip().lower() or "open"
    problem = configure_sensitive(mode, os.environ.get("ARMOR_ADMIN_SENSITIVE_TOKEN", ""), token)
    if problem:
        print(f"ARMOR_ADMIN_SENSITIVE is not usable ({problem}): use open, read_only, or second_token with ARMOR_ADMIN_SENSITIVE_TOKEN (at least {MIN_TOKEN_LENGTH} characters, different from ARMOR_ADMIN_TOKEN)", file=sys.stderr)
        return 2
    Sensitive.conf = os.environ.get("ARMOR_ADMIN_SENSITIVE_CONF", "0").strip() == "1"
    if not Sensitive.conf:
        print("WARNING: the broker configuration (mosquitto.conf) can be rewritten with the admin token alone, which can open the broker even with the rules locked. "
              "Set ARMOR_ADMIN_SENSITIVE_CONF=1 to give it the same protection as the rules and to accept only a closed list of directives.", file=sys.stderr, flush=True)
    if mode == "open":
        print("WARNING: the broker rules and the .env files can be rewritten with the admin token alone; a compromised server could open the broker. "
              "Set ARMOR_ADMIN_SENSITIVE=second_token (with ARMOR_ADMIN_SENSITIVE_TOKEN) or read_only to lock them.", file=sys.stderr, flush=True)
    serve(arguments.socket, token, arguments.group)
    return 0


if __name__ == "__main__":
    sys.exit(main())
