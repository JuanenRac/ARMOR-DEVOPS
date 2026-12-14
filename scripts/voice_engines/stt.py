#!/usr/bin/env python3
"""Speech to text for the voice gateway (Vosk, on this machine): a WAVE file on the standard input, the words on the standard output.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D). GPL-3.0-or-later.
"""
import io
import json
import os
import sys
import wave
from pathlib import Path

LANGUAGES = ("es", "en", "de", "fr", "it", "pt", "ja", "zh")


def main() -> int:
    language = os.environ.get("ARMOR_VOICE_LANGUAGE", "en")
    if language not in LANGUAGES:
        print(f"no speech model for the language {language!r}", file=sys.stderr)
        return 2
    if not (Path(__file__).resolve().parent / "models" / f"stt-{language}").is_dir():
        print(f"the speech model for {language!r} is not installed", file=sys.stderr)
        return 2
    from vosk import KaldiRecognizer, Model, SetLogLevel
    SetLogLevel(-1)
    with wave.open(io.BytesIO(sys.stdin.buffer.read()), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth()) != (1, 2):
            print("the audio is not 16-bit mono", file=sys.stderr)
            return 2
        model = Model(str(Path(__file__).resolve().parent / "models" / f"stt-{language}"))
        recogniser = KaldiRecognizer(model, audio.getframerate())
        parts = []
        while chunk := audio.readframes(4000):
            if recogniser.AcceptWaveform(chunk):
                parts.append(json.loads(recogniser.Result()).get("text", ""))
        parts.append(json.loads(recogniser.FinalResult()).get("text", ""))
    sys.stdout.buffer.write(" ".join(part for part in parts if part).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
