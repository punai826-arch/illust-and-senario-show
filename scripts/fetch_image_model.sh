#!/bin/sh
set -eu
[ -e "$MODELS_DIR/.ready" ] && exit 0
mkdir -p "$MODELS_DIR"
case "$1" in
anima)
  hf download circlestone-labs/Anima split_files/diffusion_models/anima-turbo-v1.2.safetensors split_files/text_encoders/qwen_3_06b_base.safetensors split_files/vae/qwen_image_vae.safetensors --local-dir /tmp/a
  mv /tmp/a/split_files/* "$MODELS_DIR/"
  # 1枚目の人物を引き継ぐための追加データ
  hf download ElectronGirl/anima-ref-adapter anima_ref_adapter_v2_r64.safetensors --local-dir /tmp/r
  mkdir -p "$MODELS_DIR/loras"
  mv /tmp/r/*.safetensors "$MODELS_DIR/loras/" ;;
dreamshaper)
  hf download OpenVINO/LCM_Dreamshaper_v7-int8-ov --exclude "safety_checker/*" --local-dir "$MODELS_DIR/dreamshaper" ;;
esac
touch "$MODELS_DIR/.ready"
