"""10枚そろったシナリオだけを site/shows.json にまとめる（新しい順）。

--preview を付けると、仮の絵も数に入れる（手元での画面確認用）。
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/settings.json").read_text("utf-8"))
PREVIEW = "--preview" in sys.argv
shows = []


def chosen(sentences):
    """3文で書いた以前の作品は、1文目と最後の文だけを出す。"""
    return [sentences[0], sentences[-1]] if len(sentences) > CFG["sentences_per_step"] else sentences


for p in sorted((ROOT / "data/scenarios").glob("*.json"), reverse=True):
    sc = json.loads(p.read_text("utf-8"))
    images = {k: v for k, v in sc["images"].items() if PREVIEW or not v["placeholder"]}
    n = range(1, CFG["steps"] + 1)
    if not all(f"{i:02d}-a" in images for i in n):
        print(f"{sc['id']}: {sum(k.endswith('-a') for k in images)}/10枚。統合待ち")
        continue
    shows.append({"id": sc["id"], "title": sc["title"], "name": sc["character"]["name"],
                  "background": CFG["background_colors"][sc["seed"] % len(CFG["background_colors"])],
                  "steps": [{"phase": s["phase"], "sentences": chosen(s["sentences"]),
                             "images": [images[k]["file"] for t in CFG["takes"]
                                        if (k := f"{s['step']:02d}-{t}") in images]}
                            for s in sc["steps"]]})
(ROOT / "site/shows.json").write_text(json.dumps(
    {"seconds_per_step": CFG["seconds_per_step"], "shows": shows}, ensure_ascii=False) + "\n", "utf-8")
print(f"公開 {len(shows)}本")
