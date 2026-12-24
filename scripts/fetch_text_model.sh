#!/bin/sh
# 選定テストで使ったものと同じGGUFを、Docker HubのDocker公式モデル配布（ai/gemma4）から取る。
set -eu
REPO=ai/gemma4
SHA=90fd44e29e0d7cffeb0fd00dc73cfdab9ed0b0e95306ecf7821ea634c940c370
TOKEN=$(curl -fsS "https://auth.docker.io/token?service=registry.docker.io&scope=repository:$REPO:pull" | python3 -c 'import json,sys;print(json.load(sys.stdin)["token"])')
curl -fsSL --retry 3 -H "Authorization: Bearer $TOKEN" "https://registry-1.docker.io/v2/$REPO/blobs/sha256:$SHA" -o "$1"
echo "$SHA  $1" | sha256sum -c
