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
  # 描くときと同じ手順で一度読み込み、必要なファイルだけを保存する
  python scripts/dreamshaper.py
  # アニメの顔を見つけるための検出器（MITライセンス）
  curl -fsSL --retry 3 -o "$MODELS_DIR/animeface.xml" https://raw.githubusercontent.com/nagadomi/lbpcascade_animeface/master/lbpcascade_animeface.xml
  echo "9376d30ac38db6bda2a68b88b3b76bbd7e6aa33af47f7f5c76bc88ca75f1ce30  $MODELS_DIR/animeface.xml" | sha256sum -c ;;
esac
touch "$MODELS_DIR/.ready"
