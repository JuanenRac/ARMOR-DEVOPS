#!/usr/bin/env bash
# install_voice_engines.sh - the speech programs of the voice gateway: Vosk (speech to text) and Piper (text to speech), everything on this machine.
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
#
#   sudo ./install_voice_engines.sh            only says what it would do
#   sudo ./install_voice_engines.sh --apply    installs (downloads about 200 MB of models plus the two Python packages)
#   --languages es,en,de,fr,it,pt,ja,zh        which languages to install (default es,en; English is always installed; about 100 MB each). Japanese has no
#                                              speaking voice: it is heard and answered in text only. Run it again with another list to add or remove languages.
#
# It needs the voice gateway already installed (install_cm5.sh --with-voice). Every model is checked against its SHA-256 before it is used.
set -euo pipefail

PREFIX="/opt/armor"; APPLY=0; LANGUAGES="es,en"
usage() { echo "usage: $0 [--apply] [--prefix DIR] [--languages es,en,...]" >&2; exit 2; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --apply) APPLY=1; shift ;;
    --prefix) [[ $# -ge 2 ]] || usage; PREFIX="$2"; shift 2 ;;
    --languages) [[ $# -ge 2 ]] || usage; LANGUAGES="$2"; shift 2 ;;
    *) usage ;;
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
  "tts-es.onnx|$VOICES/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx|6658b03b1a6c316ee4c265a9896abc1393353c2d9e1bca7d66c2c442e222a917"
  "tts-es.onnx.json|$VOICES/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx.json|0e0dda87c732f6f38771ff274a6380d9252f327dca77aa2963d5fbdf9ec54842"
  "vosk-en.zip|$VOSK/vosk-model-small-en-us-0.15.zip|30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
  "tts-en.onnx|$VOICES/en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx|6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22"
  "tts-en.onnx.json|$VOICES/en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx.json|141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860"
  "vosk-de.zip|$VOSK/vosk-model-small-de-0.15.zip|b7e53c90b1f0a38456f4cd62b366ecd58803cd97cd42b06438e2c131713d5e43"
  "tts-de.onnx|$VOICES/de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx|7e64762d8e5118bb578f2eea6207e1a35a8e0c30595010b666f983fc87bb7819"
  "tts-de.onnx.json|$VOICES/de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx.json|974adee790533adb273a1ac88f49027d2a1b8f0f2cf4905954a4791e79264e85"
  "vosk-fr.zip|$VOSK/vosk-model-small-fr-0.22.zip|cabf6180e177eb9b3a9a9d43a437bd5e549f3a7d09525e5d69a3fed787be12ad"
  "tts-fr.onnx|$VOICES/fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx|641d1ab097da2b81128c076810edb052b385decc8be3381814802a64a73baf99"
  "tts-fr.onnx.json|$VOICES/fr/fr_FR/siwis/medium/fr_FR-siwis-medium.onnx.json|39479916c2db192b5ac9764daddd0c744d83e023ad890c6976c0633ae4df8959"
  "vosk-it.zip|$VOSK/vosk-model-small-it-0.22.zip|9ec65e75861d1c6c2e457cccd932705340dcdf233f5b239f00733b4de0bf3267"
  "tts-it.onnx|$VOICES/it/it_IT/paola/medium/it_IT-paola-medium.onnx|6fc918b5a0ea6137382833dddfa567bffbe6a5060c02043c87192ee59c04210c"
  "tts-it.onnx.json|$VOICES/it/it_IT/paola/medium/it_IT-paola-medium.onnx.json|aea19c0a7fce29fbc359b93f10e7902854401e4c95ae2ea328ae516b15d296cf"
  "vosk-pt.zip|$VOSK/vosk-model-small-pt-0.3.zip|6e1ce909032e1afa7a88e68a3d628ecafff302bdf195befab308826c395e93b7"
  "tts-pt.onnx|$VOICES/pt/pt_PT/tug%C3%A3o/medium/pt_PT-tug%C3%A3o-medium.onnx|223a7aaca69a155c61897e8ada7c3b13bc306e16c72dbb9c2fed733e2b0927d4"
  "tts-pt.onnx.json|$VOICES/pt/pt_PT/tug%C3%A3o/medium/pt_PT-tug%C3%A3o-medium.onnx.json|fe0918dfc0f1a89264a6eea4afe8e95d8e9fed3cc6c81b5c2f87fcb2b50c7320"
  "vosk-ja.zip|$VOSK/vosk-model-small-ja-0.22.zip|efa092d280153a77615e9e0c7d7283e93e600de3d19d3bec686c57ef19d52eac"
  "vosk-zh.zip|$VOSK/vosk-model-small-cn-0.22.zip|3af8b0e7e0f835ae9d414ce5df580237a3cfb08d586c9fbbb0f7ff29ad5b14ba"
  "tts-zh.onnx|$VOICES/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx|9929917bf8cabb26fd528ea44d3a6699c11e87317a14765312420be230be0f3d"
  "tts-zh.onnx.json|$VOICES/zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx.json|d521dc45504a8ccc99e325822b35946dd701840bfb07e3dbb31a40929ed6a82b"
)
PACKAGES=("vosk==0.3.45" "piper-tts==1.9.1")

KNOWN="es en de fr it pt ja zh"
CHOSEN=(en)
IFS=',' read -r -a asked <<<"$LANGUAGES"
for language in "${asked[@]}"; do
  [[ " $KNOWN " == *" $language "* && -n "$language" ]] || { echo "unknown language '$language' (known: $KNOWN)" >&2; exit 2; }
  [[ " ${CHOSEN[*]} " == *" $language "* ]] || CHOSEN+=("$language")
done
# Whether an entry of MODELS belongs to a chosen language (vosk-xx.zip, tts-xx.onnx, tts-xx.onnx.json).
wanted() { local code="${1#*-}"; [[ " ${CHOSEN[*]} " == *" ${code%%.*} "* ]]; }

echo "speech programs -> $DEST"
echo "  packages : ${PACKAGES[*]}"
echo "  models   : ${CHOSEN[*]}, for hearing (Vosk small) and speaking (Piper; no voice for ja)"
echo "  settings : $ENGINES, and a memory limit of 768M for armor-voice.service"
if [[ "$APPLY" -ne 1 ]]; then echo "nothing was changed; add --apply to install"; exit 0; fi

[[ "$(id -u)" -eq 0 ]] || { echo "run it with sudo" >&2; exit 1; }
[[ -f "$ENGINES" ]] || { echo "$ENGINES is missing: install the voice gateway first (install_cm5.sh --with-voice)" >&2; exit 1; }
[[ -f "$HERE/stt.py" && -f "$HERE/tts.py" ]] || { echo "stt.py and tts.py must be next to this script" >&2; exit 1; }
python3 -c 'import venv, ensurepip' 2>/dev/null || { echo "python3-venv is missing: sudo apt install python3-venv" >&2; exit 1; }

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
for entry in "${MODELS[@]}"; do
  IFS='|' read -r name url digest <<<"$entry"
  wanted "$name" || continue
  echo "downloading $name"
  curl -fsSL --retry 3 -o "$TMP/$name" "$url"
  echo "$digest  $TMP/$name" | sha256sum -c --quiet - || { echo "$name is not the expected file; nothing was installed" >&2; exit 1; }
done

install -d -m 0755 "$DEST" "$DEST/models"
[[ -x "$DEST/venv/bin/python" ]] || python3 -m venv "$DEST/venv"
"$DEST/venv/bin/pip" install --quiet --disable-pip-version-check "${PACKAGES[@]}"
rm -rf "$DEST/models"; install -d -m 0755 "$DEST/models"
for language in "${CHOSEN[@]}"; do
  rm -rf "$TMP/unpacked"; python3 -m zipfile -e "$TMP/vosk-$language.zip" "$TMP/unpacked"
  mv "$TMP/unpacked"/* "$DEST/models/stt-$language"
  [[ -f "$TMP/tts-$language.onnx" ]] || continue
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
