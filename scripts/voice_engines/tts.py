#!/usr/bin/env python3
"""Text to speech for the voice gateway (Piper, on this machine): the words on the standard input, a WAVE file (16 kHz, 16-bit, mono) on the standard output.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D). GPL-3.0-or-later.
"""
import array
import io
import os
import sys
import wave
from pathlib import Path

LANGUAGES = ("es", "en", "de", "fr", "it", "pt", "zh")   # Piper has no Japanese voice: the gateway then answers in text only
RATE = 16_000


def resample(pcm: bytes, rate: int) -> bytes:
    """Linear interpolation to 16 kHz: the voices speak at a higher rate and the wall panel plays 16 kHz only."""
    if rate == RATE:
        return pcm
    source = array.array("h", pcm)
    if not source:
        return b""
    step = rate / RATE
    last = len(source) - 1
    out = array.array("h")
    for index in range(int(len(source) / step)):
        position = index * step
        left = int(position)
        right = min(left + 1, last)
        out.append(int(source[left] + (source[right] - source[left]) * (position - left)))
    return out.tobytes()


def main() -> int:
    language = os.environ.get("ARMOR_VOICE_LANGUAGE", "en")
    if language not in LANGUAGES:
        print(f"no voice for the language {language!r}", file=sys.stderr)
        return 2
    text = sys.stdin.buffer.read().decode("utf-8", "replace").strip()
    if not text:
        return 2
    if not (Path(__file__).resolve().parent / "models" / f"tts-{language}.onnx").is_file():
        print(f"the voice for {language!r} is not installed", file=sys.stderr)
        return 2
    try:
        from piper_tts import PiperVoice
    except ImportError:
        from piper import PiperVoice
    voice = PiperVoice.load(str(Path(__file__).resolve().parent / "models" / f"tts-{language}.onnx"))
    spoken = io.BytesIO()
    with wave.open(spoken, "wb") as out:
        voice.synthesize_wav(text, out)
    spoken.seek(0)
    with wave.open(spoken, "rb") as audio:
        rate, pcm = audio.getframerate(), audio.readframes(audio.getnframes())
    result = io.BytesIO()
    with wave.open(result, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(resample(pcm, rate))
    sys.stdout.buffer.write(result.getvalue())
    return 0


if __name__ == "__main__":
    sys.exit(main())
