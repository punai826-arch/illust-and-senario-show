#!/bin/sh
# Animaを動かすComfyUIと、1枚目を参照するための追加部品を用意する。版は試運転で使ったものに固定する。
set -eu
get() {
  git init -q "$1"
  git -C "$1" fetch -q --depth 1 "$2" "$3"
  git -C "$1" checkout -q FETCH_HEAD
}
get "$COMFY_DIR" https://github.com/comfyanonymous/ComfyUI cf82f2ac9899a04303c1b7cdbbfb17e5c74d0733
get "$COMFY_DIR/custom_nodes/ref" https://github.com/ArcAnima/ComfyUI-Anima-Ref-Adapter f02d54dd34593b4d4ce27b38de2a996049aeac58
# 切り抜きなどに使う部品と版がぶつからないよう、入れる場所を分ける
python -m venv "$COMFY_VENV"
"$COMFY_VENV/bin/pip" install -q $(grep -E "^torch(vision)?==" requirements-anima.txt) --index-url https://download.pytorch.org/whl/cpu
"$COMFY_VENV/bin/pip" install -q -r "$COMFY_DIR/requirements.txt" -c requirements-anima.txt
for d in diffusion_models text_encoders vae loras; do
  mkdir -p "$COMFY_DIR/models/$d"
  ln -sf "$MODELS_DIR/$d"/* "$COMFY_DIR/models/$d/"
done
