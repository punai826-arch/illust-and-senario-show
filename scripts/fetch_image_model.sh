#!/bin/sh
set -eu
[ -e "$MODELS_DIR/.ready" ] && exit 0
mkdir -p "$MODELS_DIR"
case "$1" in
anima)
  hf download Pentium95/Anima-Turbo-v1.2-GGUF anima-turbo-v1.2-Q5_K.gguf --local-dir /tmp/a
  hf download circlestone-labs/Anima split_files/text_encoders/qwen_3_06b_base.safetensors split_files/vae/qwen_image_vae.safetensors --local-dir /tmp/a
  mv /tmp/a/anima-turbo-v1.2-Q5_K.gguf "$MODELS_DIR/anima-turbo.gguf"
  mv /tmp/a/split_files/*/*.safetensors "$MODELS_DIR/"
  # 公式の配布版。実行時にCPUの種類（AVX2/AVX-512）を見て速い方を選ぶ
  curl -fsSL --retry 3 -o /tmp/sd.zip "https://github.com/leejet/stable-diffusion.cpp/releases/download/$SD_TAG/$SD_ZIP"
  echo "$SD_SHA256  /tmp/sd.zip" | sha256sum -c
  unzip -q -o /tmp/sd.zip -d "$(dirname "$SD_CLI")" ;;
dreamshaper)
  hf download OpenVINO/LCM_Dreamshaper_v7-int8-ov --exclude "safety_checker/*" --local-dir "$MODELS_DIR/dreamshaper" ;;
esac
touch "$MODELS_DIR/.ready"
