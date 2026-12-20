#!/usr/bin/env bash
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# ARMOR-DEVOPS - runs the tests of the maintenance helper and of the packager (scripts/test_maintenance_agent.py, scripts/test_maintenance_guard.py, scripts/test_maintenance_updater.py, scripts/test_maintenance_updater.py, scripts/test_package_component.py). Needs Python 3 and Unix sockets (Linux, macOS, WSL).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
python3 -W ignore -m unittest test_maintenance_agent test_maintenance_guard test_maintenance_updater test_package_component test_remote_access "$@"
