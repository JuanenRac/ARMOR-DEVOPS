#!/usr/bin/env python3
# ARMOR-DEVOPS - "armor doctor": checks that an installation hangs together, read only, without printing a secret.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""What it checks, in an installation made by install_cm5.sh (default prefix /opt/armor):

* every ``etc/armor*.env`` file: not readable by everybody, and every token in it long enough;
* no token repeated between the files (one leaked credential must not open two doors);
* the token of the network node is the one derived from the ingest token and its node id;
* the port of the broker in ``armor.mqtt.env`` is a port ``mosquitto.conf`` listens on, when both are found;
* no address or listener still on a port of the old Docker numbering (8080, 8088, 1883): the installations keep working, but the numbering is now 18080, 18081 and 18883 everywhere (ports.json);
* the access list of the broker (``etc/mosquitto/acl``): every identity of a known kind has the lines its kind is given by ``node_roles.json`` (the table ``mqtt_identity.sh``
  is generated from) and the server the lines of ``armor_server.acl``; a line that opens everything to an identity that is not the server fails, a line beyond the kind or a
  line of the kind that is missing is a warning (the opt-in switches of ``mqtt_identity.sh`` add lines on purpose, so a line beyond the kind is reported, not judged);
* with ``--server-url`` (and the operator token in the environment variable ``ARMOR_DOCTOR_TOKEN``, never on the command line and never printed): the version of the
  contract each node reports against the one the server speaks, so a node on an older contract is named;
* the certificates of the broker (``etc/mosquitto/tls/server.pem``) and of the local HTTPS address (``etc/https/fullchain.pem``): one that ended fails, one that ends within
  30 days is a warning;
* the daily backup, when the installation has one: a newest archive without its ``.sha256`` (it did not finish) or older than two days fails;
* the free space of the disk of the prefix.

It only reads. No value is printed, nor the length of one: a line says "too short", not how short. Exit 0 when nothing failed, 1 when something failed, 2 for a wrong
command line. Warnings do not change the exit code unless ``--strict`` is given.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import http.client
import json
import os
import re
import shutil
import ssl
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

DEFAULT_PREFIX = "/opt/armor"
DEFAULT_MIN_TOKEN = 24
DEFAULT_MIN_FREE_MB = 500
CERT_WARN_DAYS = 30
CERTIFICATES = (("etc/mosquitto/tls/server.pem", "armor_mqtt_tls.sh renew"), ("etc/https/fullchain.pem", "renew it from Studio"))
SECRET_NAME = re.compile(r"(TOKEN|PASSWORD|KEY|SECRET)$")
MAX_ENV_BYTES = 256 * 1024


def old_port_map() -> dict[int, tuple[str, int]]:
    """{old number: (service, current port)} from ports.json, the copy of the registry of ARMOR-COMMON that sits next to this script."""
    try:
        registry = json.loads((Path(__file__).with_name("ports.json")).read_text(encoding="utf-8"))["ports"]
    except (OSError, ValueError, KeyError):
        return {8080: ("server", 18080), 8088: ("studio", 18081), 1883: ("mqtt", 18883)}
    return {int(old): (name, int(entry["port"])) for name, entry in registry.items() for old in entry.get("legacy", [])}


def read_env(path: Path) -> dict[str, str]:
    """KEY=VALUE lines; comments and blank lines are skipped, a value may be quoted. A file over 256 KiB is not an env file."""
    if path.stat().st_size > MAX_ENV_BYTES:
        raise ValueError("too big for an env file")
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        values[name.strip()] = value.strip().strip("'\"")
    return values


def listener_ports(conf: Path) -> set[int]:
    ports: set[int] = set()
    for line in conf.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] == "listener" and parts[1].isdigit():
            ports.add(int(parts[1]))
    return ports


def acl_blocks(text: str) -> dict[str, list[str]]:
    """``user NAME`` followed by its ``topic`` lines, up to the next ``user`` (a blank line ends a block, as it does for the broker). Comments are dropped."""
    blocks: dict[str, list[str]] = {}
    user: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            user = None
        elif line.startswith("#"):
            continue
        elif line.startswith("user "):
            user = line[5:].strip()
            blocks.setdefault(user, [])
        elif user is not None and line.startswith("topic "):
            blocks[user].append(" ".join(line.split()))
    return blocks


WIDE_TOPIC = re.compile(r"^topic (read|write|readwrite) (#|armor/#|\$SYS/#)$")


def role_for(user: str, roles: dict[str, dict[str, Any]]) -> tuple[str, str] | None:
    """(kind, name) of the kind whose user pattern fits, the most specific one when several fit (``alarm-{name}`` also fits ``alarm-node-x``)."""
    best: tuple[int, str, str] | None = None
    for kind, entry in roles.items():
        template = str(entry["user"])
        match = re.fullmatch(re.escape(template).replace(re.escape("{name}"), "(?P<name>[a-z0-9][a-z0-9_-]{0,63})"), user)
        if match and (best is None or len(template) > best[0]):
            best = (len(template), kind, match.group("name"))
    return (best[1], best[2]) if best else None


def acl_findings(acl_text: str, roles: dict[str, dict[str, Any]], server_lines: list[str], add) -> None:
    """The access list against what each kind of identity is given. ``add`` is the ``add(level, subject, message)`` of ``diagnose``."""
    blocks = acl_blocks(acl_text)
    if not blocks:
        add("warn", "mosquitto/acl", "no identity found in the access list")
        return
    clean = 0
    for user, lines in sorted(blocks.items()):
        wide = [line for line in lines if WIDE_TOPIC.match(line)]
        if wide and user != "armor-server":
            add("fail", "mosquitto/acl", f"{user} is given everything ({wide[0]}): it can read and write what every other identity does")
            continue
        if user == "armor-server":
            expected = {" ".join(line.split()) for line in server_lines}
            relaxed: set[str] = set()
        else:
            found = role_for(user, roles)
            if found is None:
                add("warn", "mosquitto/acl", f"{user} is not an identity this installation makes (no kind of node fits its name): check what it may do")
                continue
            kind, name = found
            entry = roles[kind]
            expected = {str(topic).replace("{name}", name) for topic in entry["topics"]}
            relaxed = {str(topic).replace("{name}", name) for topic in entry.get("relaxed_extra", [])}
        if not expected:
            continue
        beyond = sorted(set(lines) - expected - relaxed)
        missing = sorted(expected - set(lines))
        if beyond:
            add("warn", "mosquitto/acl", f"{user} has {len(beyond)} line(s) beyond its kind, the first one {beyond[0]!r} (the opt-in switches of mqtt_identity.sh add such lines on purpose; check that you asked for it)")
        if missing:
            add("warn", "mosquitto/acl", f"{user} lacks {len(missing)} line(s) its kind is given, the first one {missing[0]!r} (an identity made before that line existed: mqtt_identity.sh upgrade-node or the command of the line)")
        if not beyond and not missing:
            clean += 1
    if clean:
        add("ok", "mosquitto/acl", f"{clean} identit{'y has' if clean == 1 else 'ies have'} exactly the lines of {'its kind' if clean == 1 else 'their kind'}")


def _contract_parts(text: Any) -> tuple[int, int, int, int] | None:
    """The four parts of a contract version (a missing fourth part is zero); None when it is not a version."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?", text) if isinstance(text, str) else None
    return (int(match[1]), int(match[2]), int(match[3]), int(match[4] or 0)) if match else None


def _contract_relation(said: Any, wanted: str) -> str:
    mine, theirs = _contract_parts(said), _contract_parts(wanted)
    if mine is None or theirs is None:
        return "unknown"
    return "current" if mine == theirs else ("older" if mine < theirs else "newer")


def live_contracts(server_url: str, token: str, get: Callable[[str, str], Any] | None = None) -> list[tuple[str, str, str]]:
    """Ask a running server which contract version each node reports. ``get(url, token)`` returns the decoded JSON (replaced in tests). Nothing printed here holds the token.

    A server that has ``GET /api/v1/contract`` says it all in one answer (its own version and the state of every node); an older server is asked for its version in
    ``/api/v1/info`` and for the reports in ``/api/v1/node-health``, and the comparison is made here."""
    found: list[tuple[str, str, str]] = []
    fetch = get or _http_json
    base = server_url.rstrip("/")
    if not re.match(r"^https?://[A-Za-z0-9.\[\]:-]+(/.*)?$", base):
        return [("fail", "server", "--server-url is not an http or https address")]
    wanted: Any = None
    nodes: list[tuple[str, str, Any]] = []
    try:
        try:
            status = fetch(f"{base}/api/v1/contract", token)
        except (OSError, ValueError, http.client.HTTPException):
            status = None                                  # a server before this route: ask the way it used to be asked
        if isinstance(status, dict) and isinstance(status.get("server"), str) and isinstance(status.get("nodes"), list):
            wanted = status["server"]
            nodes = [(str(item.get("node_id", "?")), str(item.get("status", "unknown")), item.get("contract")) for item in status["nodes"] if isinstance(item, dict)]
        else:
            info = fetch(f"{base}/api/v1/info", token)
            health = fetch(f"{base}/api/v1/node-health", token)
            wanted = info.get("contract") if isinstance(info, dict) else None
            for item in (health.get("nodes", []) if isinstance(health, dict) else []):
                report = item.get("report", {}) if isinstance(item, dict) else {}
                said = report.get("contract") if isinstance(report, dict) else None
                nodes.append((str(item.get("node_id", "?")) if isinstance(item, dict) else "?", _contract_relation(said, wanted) if isinstance(wanted, str) else "unknown", said))
    except (OSError, ValueError, http.client.HTTPException) as error:
        return [("warn", "server", f"the server could not be asked ({type(error).__name__}): the contract of the nodes was not compared")]
    if not isinstance(wanted, str) or _contract_parts(wanted) is None:
        return [("warn", "server", "the server did not say its contract version (the token may not be an operator's): the nodes were not compared")]
    old = sorted(f"{name} (contract {said})" for name, state, said in nodes if state == "older")
    silent = sorted(name for name, state, _ in nodes if state == "unknown")
    if old:
        found.append(("warn", "nodes", f"on an older contract than the server's {wanted}: {', '.join(old)}; update their firmware"))
    if silent:
        found.append(("warn", "nodes", f"do not say their contract version (an older firmware): {', '.join(silent)}"))
    if not old and not silent:
        found.append(("ok", "nodes", f"{len(nodes)} node(s) report the server's contract {wanted} or a newer one" if nodes else "no node has reported yet, so there is no contract to compare"))
    return found


def _http_json(url: str, token: str) -> Any:
    import urllib.request
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as answer:   # noqa: S310 - the scheme is checked by the caller
        return json.loads(answer.read(2_000_000).decode("utf-8"))


def certificate_end(path: Path) -> float | None:
    """When a certificate ends (seconds since 1970), or None when openssl cannot say."""
    try:
        done = subprocess.run(["openssl", "x509", "-in", str(path), "-noout", "-enddate"], capture_output=True, text=True, timeout=20, check=False)
        return float(ssl.cert_time_to_seconds(done.stdout.strip().removeprefix("notAfter="))) if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def certificate_findings(prefix: Path, add: Callable[[str, str, str], None]) -> None:
    for name, cure in CERTIFICATES:
        path = prefix / name
        try:
            if not path.is_file():
                continue
        except OSError:
            continue
        end = certificate_end(path)
        if end is None:
            add("warn", name, "its end date could not be read (openssl, or the rights to the file)")
            continue
        days = int((end - time.time()) // 86400)
        if days < 0:
            add("fail", name, f"the certificate has ended: what uses it cannot connect ({cure})")
        elif days < CERT_WARN_DAYS:
            add("warn", name, f"the certificate ends within {days + 1} day(s) ({cure})")
        else:
            add("ok", name, f"the certificate is good for more than {CERT_WARN_DAYS} days")


def backup_findings(prefix: Path, add: Callable[[str, str, str], None]) -> None:
    if not (prefix / "etc" / "armor.backup.passphrase").exists():
        return
    try:
        archives = sorted((path for folder in ("backups", "backups-settings") for path in (prefix / folder).glob("armor-data-*.tar.gz.enc")), key=lambda path: path.name)
        if not archives:
            add("warn", "backup", "there is no backup yet (systemctl start armor-backup)")
        elif not Path(str(archives[-1]) + ".sha256").is_file():
            add("fail", "backup", "the newest archive was never verified: the last backup did not finish (journalctl -u armor-backup)")
        elif time.time() - archives[-1].stat().st_mtime > 2 * 86400:
            add("fail", "backup", "the newest backup is more than two days old (journalctl -u armor-backup)")
        else:
            add("ok", "backup", "the newest backup is recent and was verified")
    except OSError as error:
        add("warn", "backup", f"the backups could not be looked at ({type(error).__name__}): run as root")


def diagnose(prefix: Path, min_token: int = DEFAULT_MIN_TOKEN, min_free_mb: int = DEFAULT_MIN_FREE_MB, mosquitto_conf: Path | None = None) -> list[tuple[str, str, str]]:
    """A list of (level, subject, message); level is ok, warn or fail."""
    found: list[tuple[str, str, str]] = []

    def add(level: str, subject: str, message: str) -> None:
        found.append((level, subject, message))

    etc = prefix / "etc"
    if not etc.is_dir():
        add("fail", str(etc), "there is no etc/ folder: this is not an installation (or the prefix is wrong)")
        return found
    files = sorted(etc.glob("armor*.env"))
    if not files:
        add("fail", str(etc), "no armor*.env file found")
    seen: dict[str, str] = {}
    envs: dict[str, dict[str, str]] = {}
    for path in files:
        try:
            env = read_env(path)
        except (OSError, ValueError) as error:
            add("fail", path.name, f"cannot be read ({error})")
            continue
        envs[path.name] = env
        start = len(found)
        if os.name == "posix" and path.stat().st_mode & stat.S_IROTH:
            add("fail", path.name, "can be read by any user of the machine (it should be 0640 or tighter)")
        elif os.name == "posix" and path.stat().st_mode & stat.S_IWOTH:
            add("fail", path.name, "can be written by any user of the machine")
        short = [name for name, value in env.items() if SECRET_NAME.search(name) and name != "ARMOR_CAMERA_CONFIG_KEY" and 0 < len(value) < min_token]
        empty = [name for name, value in env.items() if SECRET_NAME.search(name) and not value]
        if short:
            add("fail", path.name, f"too short (under {min_token} characters): {', '.join(sorted(short))}")
        if empty:
            add("fail", path.name, f"empty: {', '.join(sorted(empty))}")
        for name, value in env.items():
            if SECRET_NAME.search(name) and len(value) >= min_token:
                other = seen.get(value)
                if other and other != f"{path.name}:{name}":
                    add("fail", path.name, f"{name} has the same value as {other}: each door needs its own secret")
                seen.setdefault(value, f"{path.name}:{name}")
        if len(found) == start:
            add("ok", path.name, "readable only by its owners and its secrets are long enough" if os.name == "posix" else "its secrets are long enough")

    main = envs.get("armor.env", {})
    node = envs.get("armor.network-node.env")
    if node is not None and main.get("ARMOR_INGEST_TOKEN") and node.get("ARMOR_NETWORK_NODE_ID"):
        expected = hmac.new(main["ARMOR_INGEST_TOKEN"].encode(), f"armor-node:{node['ARMOR_NETWORK_NODE_ID']}".encode(), hashlib.sha256).hexdigest()
        if hmac.compare_digest(expected, node.get("ARMOR_INGEST_TOKEN", "")):
            add("ok", "armor.network-node.env", "the token of the network node is the one derived for its node id")
        else:
            add("fail", "armor.network-node.env", "the token is not the one derived from the ingest token and the node id: the server will refuse the node (run the installer again)")

    mqtt = envs.get("armor.mqtt.env", {})
    conf = mosquitto_conf or next((p for p in (prefix / "etc" / "mosquitto.conf", prefix / "mosquitto" / "mosquitto.conf") if p.is_file()), None)
    match = re.match(r"^mqtts?://[^:/]*:(\d+)", mqtt.get("ARMOR_MQTT_URL", ""))
    if match and conf is not None:
        ports = listener_ports(conf)
        if not ports:
            add("warn", conf.name, "no listener found in it: the port of the broker could not be compared")
        elif int(match.group(1)) in ports:
            add("ok", "armor.mqtt.env", f"the broker port is one the broker listens on ({match.group(1)})")
        else:
            add("fail", "armor.mqtt.env", f"the server connects to port {match.group(1)} but {conf.name} listens on {', '.join(map(str, sorted(ports)))}")
    elif mqtt:
        add("warn", "armor.mqtt.env", "the port of the broker could not be compared (no mosquitto.conf found or no ARMOR_MQTT_URL)")

    acl_path = prefix / "etc" / "mosquitto" / "acl"
    if acl_path.is_file():
        here = Path(__file__).resolve().parent
        try:
            roles = json.loads((here / "node_roles.json").read_text(encoding="utf-8"))["roles"]
            server_lines = [line for line in (here / "armor_server.acl").read_text(encoding="utf-8").splitlines() if line.startswith("topic ")]
            acl_findings(acl_path.read_text(encoding="utf-8", errors="replace"), roles, server_lines, add)
        except (OSError, ValueError, KeyError) as error:
            add("warn", "mosquitto/acl", f"the access list could not be compared with the table of kinds ({error})")

    old = old_port_map()
    old_pattern = re.compile(r"(?::|=)(" + "|".join(str(n) for n in old) + r")(?![0-9])")
    for name, env in sorted(envs.items()):
        for key, value in sorted(env.items()):
            hit = old_pattern.search(value if not value.isdigit() else "=" + value) if key.endswith(("URL", "ORIGIN", "UPSTREAM", "HOST_PORT", "_PORT")) else None
            if hit:
                service, current = old[int(hit.group(1))]
                add("warn", name, f"{key} still uses port {hit.group(1)} of the old Docker numbering; the {service} is now on {current} (docs/DEPLOYMENT_BOUNDARY.md, ports): update it and the address the clients and nodes use")
    if conf is not None:
        stale = sorted(listener_ports(conf) & set(old))
        for number in stale:
            add("warn", conf.name, f"listens on port {number} of the old Docker numbering; the {old[number][0]} is now on {old[number][1]}: change the listener and the address the nodes use")
    certificate_findings(prefix, add)
    backup_findings(prefix, add)
    try:
        free_mb = shutil.disk_usage(prefix).free // (1024 * 1024)
        add("ok" if free_mb >= min_free_mb else "warn", str(prefix), "enough free space" if free_mb >= min_free_mb else f"less than {min_free_mb} MB free: an update or a backup may not fit")
    except OSError as error:
        add("warn", str(prefix), f"the free space could not be read ({error})")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="armor_doctor", description="Check that an ARMOR installation hangs together (read only, no secret is printed)")
    parser.add_argument("--prefix", type=Path, default=Path(DEFAULT_PREFIX), help=f"the installation (default {DEFAULT_PREFIX})")
    parser.add_argument("--min-token-length", type=int, default=DEFAULT_MIN_TOKEN, help=f"shortest secret accepted (default {DEFAULT_MIN_TOKEN})")
    parser.add_argument("--min-free-mb", type=int, default=DEFAULT_MIN_FREE_MB, help=f"free space below which it warns (default {DEFAULT_MIN_FREE_MB})")
    parser.add_argument("--mosquitto-conf", type=Path, help="the broker configuration to compare the port with (default: the one next to the installation)")
    parser.add_argument("--server-url", help="a running server to ask which contract version each node reports (the operator token is read from ARMOR_DOCTOR_TOKEN)")
    parser.add_argument("--strict", action="store_true", help="a warning also makes the exit code 1")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)
    if args.min_token_length < 8 or args.min_free_mb < 0:
        parser.error("--min-token-length must be at least 8 and --min-free-mb not negative")
    results = diagnose(args.prefix, args.min_token_length, args.min_free_mb, args.mosquitto_conf)
    if args.server_url:
        token = os.environ.get("ARMOR_DOCTOR_TOKEN", "")
        results += live_contracts(args.server_url, token) if token else [("warn", "server", "--server-url needs the operator token in ARMOR_DOCTOR_TOKEN: the nodes were not compared")]
    failed = sum(1 for level, _s, _m in results if level == "fail")
    warned = sum(1 for level, _s, _m in results if level == "warn")
    if args.json:
        print(json.dumps({"ok": not failed, "failed": failed, "warnings": warned, "checks": [{"level": level, "subject": subject, "message": message} for level, subject, message in results]}, sort_keys=True))
    else:
        for level, subject, message in results:
            print(f"{level.upper():4} {subject}: {message}")
        print(f"ARMOR_DOCTOR={'PASS' if not failed else 'FAIL'} failed={failed} warnings={warned}")
    return 1 if failed or (args.strict and warned) else 0


if __name__ == "__main__":
    sys.exit(main())
