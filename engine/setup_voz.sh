#!/usr/bin/env bash
# Instala o Piper (TTS de codigo aberto) e baixa a voz pt-BR "faber" (medium).
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)/assets/voz"
mkdir -p "$DIR"
python3 -c "import piper" 2>/dev/null || pip install --break-system-packages -q piper-tts
BASE="https://huggingface.co/rhasspy/piper-voices/resolve/main/pt/pt_BR/faber/medium"
for f in pt_BR-faber-medium.onnx pt_BR-faber-medium.onnx.json; do
  [ -s "$DIR/$f" ] || curl -fsSL "$BASE/$f" -o "$DIR/$f"
done
python3 -c "import piper; print('voz pronta')"
