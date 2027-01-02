#!/bin/sh
# スライドショー用のモデルを取る。画像用は既存の取得手順と同じ版のanima-cpuを使う。
set -eu
mkdir -p "$MODELS_DIR"
if [ ! -e "$MODELS_DIR/.ready" ]; then
  git init -q /tmp/anima-cpu
  git -C /tmp/anima-cpu fetch -q --depth 1 https://github.com/sepiablue-ai/anima-cpu 6de1e3d5a9ffc616bbfca854a58d4b537a0fe31a
  git -C /tmp/anima-cpu checkout -q FETCH_HEAD
  ANIMA_HOME="$MODELS_DIR/anima" bash /tmp/anima-cpu/install.sh --snapref
  # Gemmaが絵を見るための部品（本体と同じGemma 4 12B QATの配布元）
  curl -fsSL --retry 3 -o "$MODELS_DIR/mmproj.gguf" https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf/resolve/main/mmproj-gemma-4-12b-it-qat-q4_0.gguf
  echo "cb018338a7538a9814d994bfe54644c71eb7ed54e31eae2f721e45fd3c260da7  $MODELS_DIR/mmproj.gguf" | sha256sum -c
  touch "$MODELS_DIR/.ready"
fi
sh scripts/fetch_text_model.sh /tmp/text.gguf
