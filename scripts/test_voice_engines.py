#!/usr/bin/env python3
# ARMOR-DEVOPS - tests of the speech programs of the voice gateway: what the installer says it would do and what it refuses, the table of models it checks, and the two small
# programs (speech to text, text to speech) with stand-ins for Vosk and Piper. Nothing is downloaded, installed or played; the real engines are not needed.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
from __future__ import annotations

import array
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest import mock

ENGINES = Path(__file__).resolve().parent / "voice_engines"
INSTALLER = ENGINES / "install_voice_engines.sh"
BASH = shutil.which("bash")
if BASH and "system32" in BASH.lower():          # the launcher of the Windows subsystem for Linux cannot read these paths
    BASH = None


def load(name: str, folder: Path | None = None):
    """The program of the repository; with a folder, it looks for its models there (the code run is always the one of the repository, so the coverage counts it)."""
    spec = importlib.util.spec_from_file_location(f"{name}_under_test", ENGINES / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if folder is not None:
        module.__file__ = str(folder / f"{name}.py")
    return module


def wave_bytes(frames: int, rate: int = 16000, channels: int = 1, width: int = 2) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as audio:
        audio.setnchannels(channels)
        audio.setsampwidth(width)
        audio.setframerate(rate)
        audio.writeframes(b"\x01\x00" * channels * frames if width == 2 else b"\x01" * channels * frames)
    return out.getvalue()


class Streams:
    """Stand-ins for the standard input and output of a program that reads and writes bytes."""

    def __init__(self, data: bytes = b""):
        self.stdin = types.SimpleNamespace(buffer=io.BytesIO(data))
        self.stdout = types.SimpleNamespace(buffer=io.BytesIO())
        self.stderr = io.StringIO()

    def __enter__(self):
        self.patches = [mock.patch.object(sys, "stdin", self.stdin), mock.patch.object(sys, "stdout", self.stdout), mock.patch.object(sys, "stderr", self.stderr)]
        for patch in self.patches:
            patch.start()
        return self

    def __exit__(self, *exc):
        for patch in self.patches:
            patch.stop()


def model_table() -> list[tuple[str, str, str]]:
    text = INSTALLER.read_text(encoding="utf-8")
    return re.findall(r'(?m)^\s*"([^|"]+)\|([^|"]+)\|([0-9a-f]{64})"$', text)


@unittest.skipUnless(BASH, "needs a bash that reads these paths")
class InstallerPlanTests(unittest.TestCase):
    def run_installer(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([BASH or "bash", INSTALLER.as_posix(), *args], capture_output=True, text=True, check=False)

    def test_by_default_it_says_what_it_would_do_and_changes_nothing(self):
        done = self.run_installer("--prefix", "/nowhere/armor")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("speech programs -> /nowhere/armor/voice-engines", done.stdout)
        self.assertIn("models   : en es,", done.stdout)
        self.assertIn("vosk==", done.stdout)
        self.assertIn("piper-tts==", done.stdout)
        self.assertIn("nothing was changed; add --apply to install", done.stdout)

    def test_english_is_always_there_and_a_language_asked_twice_counts_once(self):
        done = self.run_installer("--languages", "fr,fr,ja,en")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("models   : en fr ja,", done.stdout)

    def test_every_known_language_is_accepted(self):
        done = self.run_installer("--languages", "es,en,de,fr,it,pt,ja,zh")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("models   : en es de fr it pt ja zh,", done.stdout)

    def test_an_empty_list_leaves_only_english(self):
        done = self.run_installer("--languages", "")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("models   : en,", done.stdout)

    def test_an_unknown_language_is_refused_before_anything_is_said(self):
        done = self.run_installer("--languages", "es,xx")
        self.assertEqual(done.returncode, 2)
        self.assertIn("unknown language 'xx'", done.stderr)
        self.assertNotIn("speech programs ->", done.stdout)

    def test_an_empty_item_in_the_list_is_refused(self):
        done = self.run_installer("--languages", "es,,de")
        self.assertEqual(done.returncode, 2)
        self.assertIn("unknown language ''", done.stderr)

    def test_the_names_of_the_languages_are_case_sensitive(self):
        self.assertEqual(self.run_installer("--languages", "ES").returncode, 2)

    def test_an_option_without_its_value_gives_the_usage_and_not_a_silent_exit(self):
        for option in ("--languages", "--prefix"):
            done = self.run_installer(option)
            self.assertEqual(done.returncode, 2, option)
            self.assertIn("usage:", done.stderr, option)

    def test_an_unknown_option_gives_the_usage(self):
        done = self.run_installer("--nonsense")
        self.assertEqual(done.returncode, 2)
        self.assertIn("usage:", done.stderr)

    def test_installing_asks_for_root_after_the_plan(self):
        who = subprocess.run([BASH or "bash", "-c", "id -u"], capture_output=True, text=True, check=False)
        if who.stdout.strip() != "0" and who.returncode == 0:
            done = self.run_installer("--apply")
            self.assertEqual(done.returncode, 1)
            self.assertIn("run it with sudo", done.stderr)
            self.assertIn("speech programs ->", done.stdout)
        else:
            self.skipTest("running as root: the installer would start downloading")


class ModelTableTests(unittest.TestCase):
    def setUp(self):
        self.models = model_table()
        self.text = INSTALLER.read_text(encoding="utf-8")
        self.known = re.search(r'(?m)^KNOWN="([^"]+)"$', self.text).group(1).split()

    def test_the_table_was_read(self):
        self.assertGreater(len(self.models), 15)

    def test_every_model_has_a_secure_address_and_a_digest_of_its_own(self):
        digests = [digest for _name, _url, digest in self.models]
        self.assertEqual(len(digests), len(set(digests)))
        for name, url, _digest in self.models:
            self.assertTrue(url.startswith(("$VOSK/", "$VOICES/")), name)
        self.assertNotIn("http://", self.text)

    def test_every_known_language_has_a_model_for_hearing_and_all_but_japanese_one_for_speaking(self):
        names = {name for name, _url, _digest in self.models}
        for language in self.known:
            self.assertIn(f"vosk-{language}.zip", names, language)
            if language == "ja":
                self.assertNotIn("tts-ja.onnx", names)
            else:
                self.assertIn(f"tts-{language}.onnx", names, language)
                self.assertIn(f"tts-{language}.onnx.json", names, language)

    def test_no_model_belongs_to_a_language_the_installer_does_not_know(self):
        for name, _url, _digest in self.models:
            code = re.fullmatch(r"(?:vosk|tts)-([a-z]{2})\.(?:zip|onnx|onnx\.json)", name)
            self.assertIsNotNone(code, name)
            self.assertIn(code.group(1), self.known, name)

    def test_the_two_programs_name_the_languages_the_installer_installs(self):
        stt = load("stt")
        tts = load("tts")
        self.assertEqual(sorted(stt.LANGUAGES), sorted(self.known))
        self.assertEqual(sorted(tts.LANGUAGES), sorted(set(self.known) - {"ja"}))

    def test_the_example_lines_of_the_gateway_installer_are_the_ones_this_installer_writes(self):
        template = (INSTALLER.parent.parent / "install_cm5.sh").read_text(encoding="utf-8")
        self.assertIn("install_voice_engines.sh", template)
        written = re.search(r"printf 'ARMOR_VOICE_STT_COMMAND=%s\\nARMOR_VOICE_TTS_COMMAND=%s\\n' \"\$DEST/(venv/bin/python) \$DEST/(stt\.py)\" \"\$DEST/(venv/bin/python) \$DEST/(tts\.py)\"", self.text)
        self.assertIsNotNone(written)
        self.assertIn('DEST="$PREFIX/voice-engines"', self.text)
        for kind, program in (("STT", "stt.py"), ("TTS", "tts.py")):
            self.assertIn(f"#ARMOR_VOICE_{kind}_COMMAND=/opt/armor/voice-engines/venv/bin/python /opt/armor/voice-engines/{program}\n", template)
        self.assertNotIn("voice-engines/stt.sh", template)

    def test_the_python_packages_are_pinned_to_one_version(self):
        packages = re.search(r"(?m)^PACKAGES=\((.*)\)$", self.text).group(1)
        for package in re.findall(r'"([^"]+)"', packages):
            self.assertRegex(package, r"^[a-z-]+==\d+(\.\d+)+$", package)


class SpeechToTextTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="armor-stt-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.stt = load("stt", self.folder)
        self.calls: list[object] = []

    def install_model(self, language: str) -> None:
        (self.folder / "models" / f"stt-{language}").mkdir(parents=True)

    def fake_vosk(self, results: list[str], accept: list[bool], final: str):
        calls = self.calls

        class Recogniser:
            def __init__(self, model, rate):
                calls.append(("recogniser", rate))
                self.accept = list(accept)
                self.results = list(results)

            def AcceptWaveform(self, chunk):
                calls.append(("chunk", len(chunk)))
                return self.accept.pop(0)

            def Result(self):
                return '{"text": "%s"}' % self.results.pop(0)

            def FinalResult(self):
                return '{"text": "%s"}' % final

        module = types.ModuleType("vosk")
        def model(path):
            calls.append(("model", Path(path).name))
            return object()

        def set_log_level(level):
            calls.append(("log", level))

        module.__dict__["Model"] = model
        module.__dict__["KaldiRecognizer"] = Recogniser
        module.__dict__["SetLogLevel"] = set_log_level
        return mock.patch.dict(sys.modules, {"vosk": module})

    def run_main(self, data: bytes, language: str | None = "en"):
        environment = {} if language is None else {"ARMOR_VOICE_LANGUAGE": language}
        with mock.patch.dict(os.environ, environment, clear=False), Streams(data) as streams:
            if language is None:
                os.environ.pop("ARMOR_VOICE_LANGUAGE", None)
            code = self.stt.main()
        return code, streams.stdout.buffer.getvalue().decode("utf-8"), streams.stderr.getvalue()

    def test_a_language_without_a_model_in_the_list_is_refused(self):
        code, out, error = self.run_main(b"", "xx")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("no speech model for the language 'xx'", error)

    def test_a_model_that_is_not_installed_is_refused_before_the_audio_is_read(self):
        code, out, error = self.run_main(b"not even a wave file", "es")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("the speech model for 'es' is not installed", error)

    def test_the_language_is_english_when_none_is_set(self):
        self.install_model("en")
        with self.fake_vosk([], [False], "hello"):
            code, out, _ = self.run_main(wave_bytes(100), None)
        self.assertEqual((code, out), (0, "hello"))
        self.assertIn(("model", "stt-en"), self.calls)

    def test_the_words_of_every_stretch_are_joined_and_empty_ones_dropped(self):
        self.install_model("de")
        # 9000 frames are read as 4000 + 4000 + 1000: two stretches end a phrase, the last one is cut by the end of the audio
        with self.fake_vosk(["eins", ""], [True, True, False], "drei"):
            code, out, _ = self.run_main(wave_bytes(9000, rate=8000), "de")
        self.assertEqual((code, out), (0, "eins drei"))
        self.assertEqual([call for call in self.calls if call[0] == "chunk"], [("chunk", 8000), ("chunk", 8000), ("chunk", 2000)])
        self.assertIn(("recogniser", 8000), self.calls)

    def test_a_silent_recording_gives_no_words_and_success(self):
        self.install_model("en")
        with self.fake_vosk([], [], ""):
            code, out, _ = self.run_main(wave_bytes(0))
        self.assertEqual((code, out), (0, ""))

    def test_stereo_audio_is_refused(self):
        self.install_model("en")
        with self.fake_vosk([], [], ""):
            code, out, error = self.run_main(wave_bytes(10, channels=2))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("the audio is not 16-bit mono", error)

    def test_eight_bit_audio_is_refused(self):
        self.install_model("en")
        with self.fake_vosk([], [], ""):
            code, _out, error = self.run_main(wave_bytes(10, width=1))
        self.assertEqual(code, 2)
        self.assertIn("the audio is not 16-bit mono", error)

    def test_something_that_is_not_a_wave_file_raises_instead_of_inventing_words(self):
        self.install_model("en")
        with self.fake_vosk([], [], ""), self.assertRaises((wave.Error, EOFError)):
            self.run_main(b"this is not audio")

    def test_non_ascii_words_leave_as_utf8(self):
        self.install_model("fr")
        with self.fake_vosk([], [False], "\\u00e9t\\u00e9"):
            code, out, _ = self.run_main(wave_bytes(10), "fr")
        self.assertEqual((code, out), (0, "été"))


class TextToSpeechTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="armor-tts-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.tts = load("tts", self.folder)
        self.spoken: list[str] = []

    def install_voice(self, language: str) -> None:
        (self.folder / "models").mkdir(exist_ok=True)
        (self.folder / "models" / f"tts-{language}.onnx").write_bytes(b"model")

    def fake_piper(self, module_name: str, rate: int, frames: int):
        spoken = self.spoken

        class Voice:
            @staticmethod
            def load(path):
                spoken.append(Path(path).name)
                return Voice()

            def synthesize_wav(self, text, out):
                spoken.append(text)
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(rate)
                out.writeframes(array.array("h", range(frames)).tobytes())

        module = types.ModuleType(module_name)
        module.__dict__["PiperVoice"] = Voice
        other = "piper" if module_name == "piper_tts" else "piper_tts"
        return mock.patch.dict(sys.modules, {module_name: module, other: None})

    def run_main(self, text: bytes, language: str = "en"):
        with mock.patch.dict(os.environ, {"ARMOR_VOICE_LANGUAGE": language}), Streams(text) as streams:
            code = self.tts.main()
        return code, streams.stdout.buffer.getvalue(), streams.stderr.getvalue()

    def test_resample_keeps_audio_that_is_already_16_khz(self):
        pcm = array.array("h", [1, -2, 3]).tobytes()
        self.assertEqual(self.tts.resample(pcm, 16000), pcm)

    def test_resample_of_nothing_is_nothing(self):
        self.assertEqual(self.tts.resample(b"", 22050), b"")

    def test_resample_down_takes_every_other_sample_at_double_rate(self):
        pcm = array.array("h", [0, 10, 20, 30]).tobytes()
        self.assertEqual(array.array("h", self.tts.resample(pcm, 32000)).tolist(), [0, 20])

    def test_resample_up_interpolates_and_repeats_the_last_sample_at_the_end(self):
        pcm = array.array("h", [0, 100]).tobytes()
        self.assertEqual(array.array("h", self.tts.resample(pcm, 8000)).tolist(), [0, 50, 100, 100])

    def test_resample_of_a_voice_rate_gives_the_expected_length(self):
        pcm = array.array("h", range(22050)).tobytes()
        self.assertEqual(len(array.array("h", self.tts.resample(pcm, 22050))), 16000)

    def test_a_language_without_a_voice_is_refused_and_japanese_has_none(self):
        for language in ("ja", "xx"):
            code, out, error = self.run_main(b"hello", language)
            self.assertEqual((code, out), (2, b""), language)
            self.assertIn(f"no voice for the language '{language}'", error)

    def test_empty_or_blank_text_says_nothing_and_fails(self):
        for text in (b"", b"  \n\t "):
            code, out, error = self.run_main(text)
            self.assertEqual((code, out, error), (2, b"", ""))

    def test_a_voice_that_is_not_installed_is_refused(self):
        code, out, error = self.run_main(b"hello", "es")
        self.assertEqual((code, out), (2, b""))
        self.assertIn("the voice for 'es' is not installed", error)

    def test_the_answer_is_a_16_khz_mono_wave_file_of_the_right_length(self):
        self.install_voice("en")
        with self.fake_piper("piper", 22050, 22050):
            code, out, _ = self.run_main(b"  hello there \n")
        self.assertEqual(code, 0)
        self.assertEqual(self.spoken, ["tts-en.onnx", "hello there"])
        with wave.open(io.BytesIO(out), "rb") as audio:
            self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate()), (1, 2, 16000))
            self.assertEqual(audio.getnframes(), 16000)

    def test_the_newer_package_name_is_tried_first(self):
        self.install_voice("de")
        with self.fake_piper("piper_tts", 16000, 100):
            code, out, _ = self.run_main("grüße".encode("utf-8"), "de")
        self.assertEqual(code, 0)
        self.assertEqual(self.spoken, ["tts-de.onnx", "grüße"])
        with wave.open(io.BytesIO(out), "rb") as audio:
            self.assertEqual(audio.getnframes(), 100)

    def test_text_that_is_not_utf8_is_still_spoken_with_a_replacement_character(self):
        self.install_voice("en")
        with self.fake_piper("piper", 16000, 10):
            code, _out, _ = self.run_main(b"caf\xe9")
        self.assertEqual(code, 0)
        self.assertEqual(self.spoken[1], "caf�")


def frame(data: bytes) -> bytes:
    return len(data).to_bytes(4, "big") + data


def answers(data: bytes) -> list[tuple[int, bytes]]:
    """The frames a resident program wrote: status and payload."""
    found = []
    while data:
        status, size = data[0], int.from_bytes(data[1:5], "big")
        found.append((status, data[5:5 + size]))
        data = data[5 + size:]
    return found


class ClosedGrammarTests(SpeechToTextTests):
    """Runs the tests above again with no grammar set, and adds what the grammar changes."""

    def grammar_vosk(self, heard: str):
        calls = self.calls

        class Recogniser:
            def __init__(self, model, rate, grammar=None):
                calls.append(("grammar", grammar))

            def AcceptWaveform(self, chunk):
                return False

            def FinalResult(self):
                return '{"text": "%s"}' % heard

        module = types.ModuleType("vosk")
        module.__dict__.update(Model=lambda path: calls.append(("model", Path(path).name)), KaldiRecognizer=Recogniser, SetLogLevel=lambda level: None)
        return mock.patch.dict(sys.modules, {"vosk": module})

    def test_the_closed_grammar_of_the_gateway_is_given_to_the_recogniser_and_unknown_words_are_dropped(self):
        self.install_model("en")
        grammar = '["arm the system","yes","[unk]"]'
        with mock.patch.dict(os.environ, {"ARMOR_VOICE_ENGINE_GRAMMAR": grammar}), self.grammar_vosk("[unk] arm the system [unk]"):
            code, out, _ = self.run_main(wave_bytes(10))
        self.assertEqual((code, out), (0, "arm the system"))
        self.assertIn(("grammar", grammar), self.calls)

    def test_without_a_grammar_the_recogniser_is_free(self):
        self.install_model("en")
        with mock.patch.dict(os.environ, {}), self.grammar_vosk("hello"):
            os.environ.pop("ARMOR_VOICE_ENGINE_GRAMMAR", None)
            code, out, _ = self.run_main(wave_bytes(10))
        self.assertEqual((code, out), (0, "hello"))
        self.assertIn(("grammar", None), self.calls)

    def test_a_grammar_that_is_not_a_list_of_phrases_is_refused_and_not_replaced_by_free_recognition(self):
        self.install_model("en")
        for bad in ("not json", "{}", "[]", "[1]", '[""]'):
            with mock.patch.dict(os.environ, {"ARMOR_VOICE_ENGINE_GRAMMAR": bad}), self.grammar_vosk("hello"):
                code, out, error = self.run_main(wave_bytes(10))
            self.assertEqual((code, out), (2, ""), bad)
            self.assertIn("is not a JSON list of phrases", error, bad)
        self.assertEqual(self.calls, [])


class ResidentTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="armor-resident-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        (self.folder / "models" / "stt-en").mkdir(parents=True)
        (self.folder / "models" / "tts-en.onnx").write_bytes(b"model")

    def test_the_two_programs_share_the_same_frames(self):
        for name in ("stt", "tts"):
            program = load(name, self.folder)
            out = io.BytesIO()
            code = program.serve(lambda data: (0, data.upper()), io.BytesIO(frame(b"one") + frame(b"two")), out)
            self.assertEqual(code, 0)
            self.assertEqual(answers(out.getvalue()), [(0, b""), (0, b"ONE"), (0, b"TWO")], name)

    def test_a_request_that_fails_is_answered_and_the_program_goes_on(self):
        program = load("stt", self.folder)

        def answer(data):
            if data == b"bad":
                raise ValueError("no")
            return 0, data

        out = io.BytesIO()
        with mock.patch.object(sys, "stderr", io.StringIO()) as error:
            self.assertEqual(program.serve(answer, io.BytesIO(frame(b"bad") + frame(b"good")), out), 0)
        self.assertEqual(answers(out.getvalue()), [(0, b""), (1, b""), (0, b"good")])
        self.assertIn("ValueError", error.getvalue())

    def test_a_cut_input_ends_the_program_and_a_length_that_makes_no_sense_ends_it_with_an_error(self):
        for name in ("stt", "tts"):
            program = load(name, self.folder)
            for data, code in ((b"\x00\x00", 0), (b"\x00\x00\x00\x09abc", 0), (b"\xff\xff\xff\xff", 2)):
                out = io.BytesIO()
                self.assertEqual(program.serve(lambda request: (0, request), io.BytesIO(data), out), code, (name, data))
                self.assertEqual(answers(out.getvalue()), [(0, b"")])

    def test_the_hearing_program_loads_its_model_once_for_all_the_requests(self):
        program = load("stt", self.folder)
        loaded: list[str] = []

        class Recogniser:
            def __init__(self, model, rate):
                pass

            def AcceptWaveform(self, chunk):
                return False

            def FinalResult(self):
                return '{"text": "status"}'

        module = types.ModuleType("vosk")
        module.__dict__.update(Model=lambda path: loaded.append(path), KaldiRecognizer=Recogniser, SetLogLevel=lambda level: None)
        data = frame(wave_bytes(10)) + frame(wave_bytes(10, channels=2)) + frame(wave_bytes(10))
        with mock.patch.dict(sys.modules, {"vosk": module}), mock.patch.dict(os.environ, {"ARMOR_VOICE_LANGUAGE": "en"}), Streams(data) as streams:
            os.environ.pop("ARMOR_VOICE_ENGINE_GRAMMAR", None)
            self.assertEqual(program.main(["--serve"]), 0)
        self.assertEqual(len(loaded), 1)
        self.assertEqual(answers(streams.stdout.buffer.getvalue()), [(0, b""), (0, b"status"), (2, b""), (0, b"status")])

    def test_the_speaking_program_loads_its_voice_once_for_all_the_requests(self):
        program = load("tts", self.folder)
        loaded: list[str] = []

        class Voice:
            @staticmethod
            def load(path):
                loaded.append(path)
                return Voice()

            def synthesize_wav(self, text, out):
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(16000)
                out.writeframes(b"\x01\x00" * len(text))

        module = types.ModuleType("piper_tts")
        module.__dict__["PiperVoice"] = Voice
        with mock.patch.dict(sys.modules, {"piper_tts": module}), mock.patch.dict(os.environ, {"ARMOR_VOICE_LANGUAGE": "en"}), Streams(frame(b"ab") + frame(b"  ") + frame(b"abcd")) as streams:
            self.assertEqual(program.main(["--serve"]), 0)
        self.assertEqual(len(loaded), 1)
        found = answers(streams.stdout.buffer.getvalue())
        self.assertEqual([status for status, _payload in found], [0, 0, 2, 0])
        with wave.open(io.BytesIO(found[3][1]), "rb") as audio:
            self.assertEqual(audio.getnframes(), 4)

    def test_a_resident_program_without_its_model_ends_without_saying_it_is_ready(self):
        for name, language in (("stt", "es"), ("tts", "es")):
            program = load(name, self.folder)
            with mock.patch.dict(os.environ, {"ARMOR_VOICE_LANGUAGE": language}), Streams() as streams:
                self.assertEqual(program.main(["--serve"]), 2)
            self.assertEqual(streams.stdout.buffer.getvalue(), b"", name)


if __name__ == "__main__":
    unittest.main()
