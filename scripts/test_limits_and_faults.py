#!/usr/bin/env python3
# ARMOR-DEVOPS - scripts/test_limits_and_faults.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""Limits and faults of two small helpers: the group of the files the services read (armor_lan_cert.give_group) and the reader of the events socket of the bench
(bench_live.Bench.listen). No openssl, no server and no network: a socket pair and a stand-in for the system call."""
from __future__ import annotations

import socket
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import armor_lan_cert as lan  # noqa: E402
import bench_live  # noqa: E402


def text_frame(payload: bytes, opcode: int = 1) -> bytes:
    return bytes([0x80 | opcode, len(payload)]) + payload


class GiveGroupTests(unittest.TestCase):
    def test_no_group_means_nothing_is_asked_of_the_system(self) -> None:
        with mock.patch.object(lan.shutil, "chown") as chown:
            lan.give_group(Path("anything"), "")
        chown.assert_not_called()

    def test_a_group_is_given_to_the_path_it_names(self) -> None:
        with mock.patch.object(lan.shutil, "chown") as chown:
            lan.give_group(Path("target"), "armor")
        chown.assert_called_once_with(Path("target"), group="armor")

    def test_an_unknown_group_or_a_refused_change_is_one_clear_error_without_the_system_text(self) -> None:
        for failure in (LookupError("no such group: secret-detail"), PermissionError("secret-detail"), OSError("secret-detail")):
            with self.subTest(failure=type(failure).__name__):
                with mock.patch.object(lan.shutil, "chown", side_effect=failure):
                    with self.assertRaises(lan.LanCertError) as stop:
                        lan.give_group(Path("target"), "armor")
                self.assertIn("'armor'", str(stop.exception))
                self.assertIn(type(failure).__name__, str(stop.exception))
                self.assertNotIn("secret-detail", str(stop.exception))
                self.assertIsNone(stop.exception.__cause__)

    def test_the_serve_folder_comes_from_the_environment_and_blank_means_none(self) -> None:
        for given, expected in (("", None), ("   ", None), ("/srv/armor", Path("/srv/armor"))):
            with self.subTest(given=given):
                with mock.patch.dict(lan.os.environ, {"ARMOR_LAN_SERVE_DIR": given}):
                    self.assertEqual(lan.serve_dir(), expected)


class ListenTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bench = bench_live.Bench(Path("server"), Path("simulator"), ["bench-1"], 1)
        self.bench.events = []
        self.near, self.far = socket.socketpair()
        self.addCleanup(self.near.close)
        self.addCleanup(self.far.close)

    def test_the_events_before_a_close_frame_are_kept_and_the_ones_after_it_are_not_read(self) -> None:
        self.far.sendall(text_frame(b'{"type":"a"}') + text_frame(b"", 8) + text_frame(b'{"type":"late"}'))
        self.bench.listen(self.near, time.time() + 5)
        self.assertEqual(self.bench.events, [{"type": "a"}])

    def test_a_message_that_is_not_json_or_not_an_object_is_skipped_and_the_next_one_still_counts(self) -> None:
        self.far.sendall(text_frame(b"not json") + text_frame(b"[1, 2]") + text_frame(b'"text"') + text_frame(b'{"type":"b"}') + text_frame(b"", 8))
        self.bench.listen(self.near, time.time() + 5)
        self.assertEqual(self.bench.events, [{"type": "b"}])

    def test_a_message_that_arrives_in_two_pieces_is_put_together(self) -> None:
        whole = text_frame(b'{"type":"split"}')
        self.far.sendall(whole[:5])
        self.far.sendall(whole[5:] + text_frame(b"", 8))
        self.bench.listen(self.near, time.time() + 5)
        self.assertEqual(self.bench.events, [{"type": "split"}])

    def test_the_other_side_closing_ends_the_reading_with_what_was_already_read(self) -> None:
        self.far.sendall(text_frame(b'{"type":"c"}'))
        self.far.close()
        self.bench.listen(self.near, time.time() + 5)
        self.assertEqual(self.bench.events, [{"type": "c"}])

    def test_a_broken_connection_ends_the_reading_and_is_not_an_error(self) -> None:
        broken = mock.Mock(spec=socket.socket)
        broken.recv.side_effect = ConnectionResetError("reset")
        self.bench.listen(broken, time.time() + 5)
        self.assertEqual(self.bench.events, [])

    def test_silence_is_waited_out_until_the_deadline_and_no_longer(self) -> None:
        silent = mock.Mock(spec=socket.socket)
        silent.recv.side_effect = socket.timeout
        clock = iter([0.0, 0.5, 1.0, 1.5])
        with mock.patch.object(bench_live.time, "time", side_effect=lambda: next(clock)):
            self.bench.listen(silent, 1.2)
        self.assertEqual(silent.recv.call_count, 3)
        self.assertEqual(self.bench.events, [])

    def test_a_deadline_that_has_already_passed_reads_nothing(self) -> None:
        silent = mock.Mock(spec=socket.socket)
        self.bench.listen(silent, time.time() - 1)
        silent.recv.assert_not_called()


if __name__ == "__main__":
    unittest.main()
