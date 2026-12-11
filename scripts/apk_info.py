#!/usr/bin/env python3
# =============================================================================
# A.R.M.O.R. - ARMOR-DEVOPS/scripts/apk_info.py
# What an APK says about itself (application id, version, whether it is for a watch), for the program that puts the Android apps into the update file.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
# Read from the compiled AndroidManifest.xml of the file, without any Android tool. Standard library only.
from __future__ import annotations

import struct
import sys
import zipfile
from pathlib import Path
from typing import NamedTuple

APP_PACKAGE = "es.electrohobby3d.armor"
MAX_MANIFEST = 1024 * 1024
VERSION_CODE, VERSION_NAME, NAME = 0x0101021B, 0x0101021C, 0x01010003
SIGNING_MAGIC = b"APK Sig Block 42"


class ApkInfo(NamedTuple):
    package: str
    version_name: str
    version_code: int
    watch: bool


def _strings(chunk: bytes) -> list[str]:
    head = struct.unpack_from("<H", chunk, 2)[0]
    count, _styles, flags, start = struct.unpack_from("<IIII", chunk, 8)
    found = []
    for index in range(min(count, 100000)):
        at = start + struct.unpack_from("<I", chunk, head + 4 * index)[0]
        if flags & 0x100:
            at += 2 if chunk[at] & 0x80 else 1
            length = chunk[at]
            at += 1
            if length & 0x80:
                length = ((length & 0x7F) << 8) | chunk[at]
                at += 1
            found.append(chunk[at:at + length].decode("utf-8", "replace"))
        else:
            length = struct.unpack_from("<H", chunk, at)[0]
            at += 2
            if length & 0x8000:
                length = ((length & 0x7FFF) << 16) | struct.unpack_from("<H", chunk, at)[0]
                at += 2
            found.append(chunk[at:at + 2 * length].decode("utf-16-le", "replace"))
    return found


def parse_manifest(content: bytes) -> ApkInfo:
    if len(content) < 8 or struct.unpack_from("<H", content, 0)[0] != 0x0003:
        raise ValueError("its manifest is not compiled XML")
    pool: list[str] = []
    ids: list[int] = []
    package, version_name, version_code, watch = "", "", 0, False
    at = struct.unpack_from("<H", content, 2)[0]
    while at + 8 <= len(content):
        kind, head, size = struct.unpack_from("<HHI", content, at)
        if size < 8 or at + size > len(content):
            raise ValueError("its manifest is damaged")
        chunk = content[at:at + size]
        if kind == 0x0001:
            pool = _strings(chunk)
        elif kind == 0x0180:
            ids = list(struct.unpack_from(f"<{(size - head) // 4}I", chunk, head))
        elif kind == 0x0102:
            element = pool[struct.unpack_from("<I", chunk, head + 4)[0]]
            if element in ("manifest", "uses-feature"):
                start, each, count = struct.unpack_from("<HHH", chunk, head + 8)
                for index in range(count):
                    one = head + start + index * each
                    name_index = struct.unpack_from("<I", chunk, one + 4)[0]
                    data_type, data = chunk[one + 15], struct.unpack_from("<I", chunk, one + 16)[0]
                    resource = ids[name_index] if name_index < len(ids) else 0
                    text = pool[data] if data_type == 0x03 else str(data)
                    if element == "manifest":
                        if not resource and pool[name_index] == "package":
                            package = text
                        elif resource == VERSION_CODE:
                            version_code = data
                        elif resource == VERSION_NAME:
                            version_name = text
                    elif resource == NAME and text == "android.hardware.type.watch":
                        watch = True
        at += size
    if not package or not version_name or version_code < 1:
        raise ValueError("its manifest gives no application id or version")
    return ApkInfo(package, version_name, version_code, watch)


def read_apk(path: Path) -> ApkInfo:
    """Raises ValueError for anything that is not a signed APK. The signature itself is not verified: the phone does that."""
    try:
        with zipfile.ZipFile(path) as archive:
            entry = archive.getinfo("AndroidManifest.xml")
            if entry.file_size > MAX_MANIFEST:
                raise ValueError("its manifest is too large")
            content = archive.read(entry)
            directory = archive.start_dir
        with open(path, "rb") as handle:
            handle.seek(max(0, directory - 16))
            if handle.read(16) != SIGNING_MAGIC:
                raise ValueError("it is not signed (no APK signing block)")
        return parse_manifest(content)
    except (zipfile.BadZipFile, KeyError, OSError, IndexError, struct.error) as error:
        raise ValueError("it is not an APK that can be read") from error


def main() -> int:
    for given in sys.argv[1:]:
        print(given, read_apk(Path(given)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
