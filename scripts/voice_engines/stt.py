#!/usr/bin/env python3
"""Speech to text for the voice gateway (Vosk, on this machine): a WAVE file on the standard input, the words on the standard output.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

With `ARMOR_VOICE_ENGINE_GRAMMAR` (a JSON list of phrases, which the gateway writes when its closed grammar is switched on) the recogniser can only write one of them.

With `--serve` the program stays running: it loads the model once, says it is ready and then answers one request after another (see `serve`). Without it, one WAVE and it ends.
"""
import io
import json
import os
import sys
import wave
from pathlib import Path

LANGUAGES = ("es", "en", "de", "fr", "it", "pt", "ja", "zh")
MAX_REQUEST_BYTES = 2_000_000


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
        except Exception as error:   # one bad request must not end the program that has the model loaded
            print(f"the request failed: {type(error).__name__}", file=sys.stderr)
            status, result = 1, b""
        write_frame(stdout, status, result)


def grammar_of(environment) -> str | None:
    """The closed grammar of the environment, or None when there is none. A value that is not a list of phrases raises ValueError: it is never silently replaced by free recognition."""
    text = environment.get("ARMOR_VOICE_ENGINE_GRAMMAR", "")
    if not text:
        return None
    phrases = json.loads(text)
    if not isinstance(phrases, list) or not phrases or not all(isinstance(phrase, str) and phrase for phrase in phrases):
        raise ValueError("the grammar is not a list of phrases")
    return text


def recognise(model, recogniser_type, data: bytes, grammar: str | None) -> tuple[int, bytes]:
    with wave.open(io.BytesIO(data), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth()) != (1, 2):
            print("the audio is not 16-bit mono", file=sys.stderr)
            return 2, b""
        rate = audio.getframerate()
        recogniser = recogniser_type(model, rate) if grammar is None else recogniser_type(model, rate, grammar)
        parts = []
        while chunk := audio.readframes(4000):
            if recogniser.AcceptWaveform(chunk):
                parts.append(json.loads(recogniser.Result()).get("text", ""))
        parts.append(json.loads(recogniser.FinalResult()).get("text", ""))
    # `[unk]` is what a closed grammar writes for words that are not on the list: they are not words
    return 0, " ".join(part for part in " ".join(parts).split() if part != "[unk]").encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    resident = "--serve" in (sys.argv[1:] if argv is None else argv)
    language = os.environ.get("ARMOR_VOICE_LANGUAGE", "en")
    if language not in LANGUAGES:
        print(f"no speech model for the language {language!r}", file=sys.stderr)
        return 2
    if not (Path(__file__).resolve().parent / "models" / f"stt-{language}").is_dir():
        print(f"the speech model for {language!r} is not installed", file=sys.stderr)
        return 2
    try:
        grammar = grammar_of(os.environ)
    except ValueError:
        print("ARMOR_VOICE_ENGINE_GRAMMAR is not a JSON list of phrases", file=sys.stderr)
        return 2
    from vosk import KaldiRecognizer, Model, SetLogLevel
    SetLogLevel(-1)
    data = b"" if resident else sys.stdin.buffer.read()
    model = Model(str(Path(__file__).resolve().parent / "models" / f"stt-{language}"))
    if resident:
        return serve(lambda request: recognise(model, KaldiRecognizer, request, grammar), sys.stdin.buffer, sys.stdout.buffer)
    status, words = recognise(model, KaldiRecognizer, data, grammar)
    if status == 0:
        sys.stdout.buffer.write(words)
    return status


if __name__ == "__main__":
    sys.exit(main())
