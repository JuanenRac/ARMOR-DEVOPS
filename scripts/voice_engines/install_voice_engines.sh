#!/usr/bin/env bash
# install_voice_engines.sh - the speech programs of the voice gateway: Vosk (speech to text) and Piper (text to speech), Spanish and English, everything on this machine.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D)
# GPL-3.0-or-later - see LICENSE
#
#   sudo ./install_voice_engines.sh            only says what it would do
#   sudo ./install_voice_engines.sh --apply    installs (downloads about 200 MB of models plus the two Python packages)
#
# It needs the voice gateway already installed (install_cm5.sh --with-voice). Every model is checked against its SHA-256 before it is used.
set -euo pipefail

PREFIX="/opt/armor"; APPLY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply) APPLY=1; shift ;;
    --prefix) PREFIX="$2"; shift 2 ;;
    *) echo "usage: $0 [--apply] [--prefix DIR]" >&2; exit 2 ;;
  esac
done

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$PREFIX/voice-engines"
ENGINES="$PREFIX/etc/armor.voice.engines"
VOICES="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0"
VOSK="https://alphacephei.com/vosk/models"

# file name | address | SHA-256
MODELS=(
  "vosk-es.zip|$VOSK/vosk-model-small-es-0.42.zip|09b239888f633ef2f0b4e09736e3d9936acfd810bc65d53fad45261762c6511f"
  "vosk-en.zip|$VOSK/vosk-model-small-en-us-0.15.zip|30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
  "tts-es.onnx|$VOICES/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx|6658b03b1a6c316ee4c265a9896abc1393353c2d9e1bca7d66c2c442e222a917"
  "tts-es.onnx.json|$VOICES/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx.json|0e0dda87c732f6f38771ff274a6380d9252f327dca77aa2963d5fbdf9ec54842"
  "tts-en.onnx|$VOICES/en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx|6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22"
  "tts-en.onnx.json|$VOICES/en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx.json|141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860"
)
PACKAGES=("vosk==0.3.45" "piper-tts==1.9.1")

echo "speech programs -> $DEST"
echo "  packages : ${PACKAGES[*]}"
echo "  models   : Spanish and English, for hearing (Vosk small) and speaking (Piper)"
echo "  settings : $ENGINES, and a memory limit of 768M for armor-voice.service"
if [[ "$APPLY" -ne 1 ]]; then echo "nothing was changed; add --apply to install"; exit 0; fi

[[ "$(id -u)" -eq 0 ]] || { echo "run it with sudo" >&2; exit 1; }
[[ -f "$ENGINES" ]] || { echo "$ENGINES is missing: install the voice gateway first (install_cm5.sh --with-voice)" >&2; exit 1; }
[[ -f "$HERE/stt.py" && -f "$HERE/tts.py" ]] || { echo "stt.py and tts.py must be next to this script" >&2; exit 1; }
python3 -c 'import venv, ensurepip' 2>/dev/null || { echo "python3-venv is missing: sudo apt install python3-venv" >&2; exit 1; }

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
for entry in "${MODELS[@]}"; do
  IFS='|' read -r name url digest <<<"$entry"
  echo "downloading $name"
  curl -fsSL --retry 3 -o "$TMP/$name" "$url"
  echo "$digest  $TMP/$name" | sha256sum -c --quiet - || { echo "$name is not the expected file; nothing was installed" >&2; exit 1; }
done

install -d -m 0755 "$DEST" "$DEST/models"
[[ -x "$DEST/venv/bin/python" ]] || python3 -m venv "$DEST/venv"
"$DEST/venv/bin/pip" install --quiet --disable-pip-version-check "${PACKAGES[@]}"
for language in es en; do
  rm -rf "$TMP/unpacked"; python3 -m zipfile -e "$TMP/vosk-$language.zip" "$TMP/unpacked"
  rm -rf "$DEST/models/stt-$language"; mv "$TMP/unpacked"/* "$DEST/models/stt-$language"
  install -m 0644 "$TMP/tts-$language.onnx" "$DEST/models/tts-$language.onnx"
  install -m 0644 "$TMP/tts-$language.onnx.json" "$DEST/models/tts-$language.onnx.json"
done
install -m 0644 "$HERE/stt.py" "$HERE/tts.py" "$DEST/"
chown -R root:root "$DEST"; chmod -R u=rwX,go=rX "$DEST"

# The two settings lines: whatever else the file says stays.
cp -p "$ENGINES" "$ENGINES.bak"
sed -i '/^ARMOR_VOICE_STT_COMMAND=/d;/^ARMOR_VOICE_TTS_COMMAND=/d' "$ENGINES"
printf 'ARMOR_VOICE_STT_COMMAND=%s\nARMOR_VOICE_TTS_COMMAND=%s\n' "$DEST/venv/bin/python $DEST/stt.py" "$DEST/venv/bin/python $DEST/tts.py" >>"$ENGINES"
install -d -m 0755 /etc/systemd/system/armor-voice.service.d
printf '[Service]\nMemoryMax=768M\n' >/etc/systemd/system/armor-voice.service.d/engines.conf
systemctl daemon-reload
systemctl restart armor-voice.service

echo "checking the two programs"
ARMOR_VOICE_STT_COMMAND="$DEST/venv/bin/python $DEST/stt.py" ARMOR_VOICE_TTS_COMMAND="$DEST/venv/bin/python $DEST/tts.py" \
  PYTHONPATH="$PREFIX/voice" python3 -m armor_voice_ai.service --check-engines
echo "done"
