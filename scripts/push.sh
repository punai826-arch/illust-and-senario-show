#!/bin/sh
# 変更があればコミットして送る。2モデルの処理が重なったときは取り込み直して再送する。
set -eu
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
mkdir -p site/voices
git add data site/images site/voices
git diff --cached --quiet && { echo "変更なし"; exit 0; }
git commit -m "$1"
for i in 1 2 3 4 5; do
  git push && exit 0
  git pull --rebase && sleep "$i"
done
exit 1
