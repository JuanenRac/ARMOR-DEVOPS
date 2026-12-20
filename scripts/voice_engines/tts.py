#!/usr/bin/env python3
"""Text to speech for the voice gateway (Piper, on this machine): the words on the standard input, a WAVE file (16 kHz, 16-bit, mono) on the standard output.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

With `--serve` the program stays running: it loads the voice once, says it is ready and then answers one request after another (see `serve`). Without it, one sentence and it ends.
"""
import array
import io
import os
import sys
import wave
from pathlib import Path

LANGUAGES = ("es", "en", "de", "fr", "it", "pt", "zh")   # Piper has no Japanese voice: the gateway then answers in text only
RATE = 16_000
MAX_REQUEST_BYTES = 8_000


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


def read_exactly(stream, size: int) -> bytes:
    """`size` bytes of the stream, or fewer when it ends first."""
    data = b""
    while len(data) < size:
        chunk = stream.read(size - len(data))
        if not chunk:
            break
        data += chunk
    return data


def write_frame(stream, status: int, payload: bytes = b"") -> None:
    stream.write(bytes([status]) + len(payload).to_bytes(4, "big") + payload)
    stream.flush()


def serve(answer, stdin, stdout) -> int:
    """The resident form. First a frame says the program is ready. Then each request is four bytes of length (big endian) and that many bytes; each answer is one status byte
    (0 is success), four bytes of length and the result. It ends when the input ends; a length that makes no sense ends it too, because the stream can no longer be followed."""
    write_frame(stdout, 0)
    while True:
        head = read_exactly(stdin, 4)
        if len(head) != 4:
            return 0
        size = int.from_bytes(head, "big")
        if size > MAX_REQUEST_BYTES:
            return 2
        data = read_exactly(stdin, size)
        if len(data) != size:
            return 0
        try:
            status, result = answer(data)
        except Exception as error:   # one bad request must not end the program that has the voice loaded
            print(f"the request failed: {type(error).__name__}", file=sys.stderr)
            status, result = 1, b""
        write_frame(stdout, status, result)


def speak(voice, data: bytes) -> tuple[int, bytes]:
    """The WAVE (16 kHz, 16-bit, mono) that says the words of `data`."""
    text = data.decode("utf-8", "replace").strip()
    if not text:
        return 2, b""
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
    return 0, result.getvalue()


def main(argv: list[str] | None = None) -> int:
    resident = "--serve" in (sys.argv[1:] if argv is None else argv)
    language = os.environ.get("ARMOR_VOICE_LANGUAGE", "en")
    if language not in LANGUAGES:
        print(f"no voice for the language {language!r}", file=sys.stderr)
        return 2
    data = b""
    if not resident:
        data = sys.stdin.buffer.read()
        if not data.decode("utf-8", "replace").strip():
            return 2
    if not (Path(__file__).resolve().parent / "models" / f"tts-{language}.onnx").is_file():
        print(f"the voice for {language!r} is not installed", file=sys.stderr)
        return 2
    try:
        from piper_tts import PiperVoice
    except ImportError:
        from piper import PiperVoice
    voice = PiperVoice.load(str(Path(__file__).resolve().parent / "models" / f"tts-{language}.onnx"))
    if resident:
        return serve(lambda request: speak(voice, request), sys.stdin.buffer, sys.stdout.buffer)
    status, result = speak(voice, data)
    if status == 0:
        sys.stdout.buffer.write(result)
    return status


if __name__ == "__main__":
    sys.exit(main())
