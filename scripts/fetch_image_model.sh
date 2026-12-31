#!/bin/sh
set -eu
[ -e "$MODELS_DIR/.ready" ] && exit 0
mkdir -p "$MODELS_DIR"
case "$1" in
anima)
  # anima-cpu（CPU向けに速くしたsd-cli）とモデル。版は描き比べで使ったものに固定し、中身は付属のinstall.shがSHA256で確かめる
  git init -q /tmp/anima-cpu
  git -C /tmp/anima-cpu fetch -q --depth 1 https://github.com/sepiablue-ai/anima-cpu 6de1e3d5a9ffc616bbfca854a58d4b537a0fe31a
  git -C /tmp/anima-cpu checkout -q FETCH_HEAD
  ANIMA_HOME="$MODELS_DIR/anima" bash /tmp/anima-cpu/install.sh --snapref ;;
dreamshaper)
  # 描くときと同じ手順で一度読み込み、必要なファイルだけを保存する
  python scripts/dreamshaper.py ;;
esac
python scripts/faces.py # 顔を見つけるモデルと、同じ人物かを比べるモデル（両モデル共通）
touch "$MODELS_DIR/.ready"
