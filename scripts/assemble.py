"""全場面の絵がそろったシナリオだけを site/shows.json にまとめる（新しい順）。

--preview を付けると、仮の絵も数に入れる（手元での画面確認用）。
"""
import json
import pathlib
import sys

from lines import bare, chosen

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/settings.json").read_text("utf-8"))
PREVIEW = "--preview" in sys.argv
shows = []


def voice_of(sc):
    """場面の番号 → 読み上げのファイル。台詞があとで書き直された場面の声は使わない。"""
    p = ROOT / f"data/voices/{sc['id']}.json"
    steps = json.loads(p.read_text("utf-8")).get("steps", {}) if p.exists() else {}
    return {s["step"]: v["file"] for s in sc["steps"] if s["sentences"] and (v := steps.get(f"{s['step']:02d}"))
            and v["text"] == "".join(bare(t) for t in chosen(s["sentences"], CFG["sentences_per_step"]))}


for p in sorted((ROOT / "data/scenarios").glob("*.json"), reverse=True):
    sc = json.loads(p.read_text("utf-8"))
    images = {k: v for k, v in sc["images"].items() if PREVIEW or not v["placeholder"]}
    n = len(sc["steps"])  # 6場面。以前の作品は10場面
    if not all(f"{i:02d}-a" in images for i in range(1, n + 1)):
        print(f"{sc['id']}: {sum(k.endswith('-a') for k in images)}/{n}枚。統合待ち")
        continue
    voices = voice_of(sc)
    if len(voices) < n:
        print(f"{sc['id']}: 声は{len(voices)}/{n}場面。足りない場面は無音で公開")
    shows.append({"id": sc["id"], "title": sc["title"], "name": sc["character"]["name"],
                  "background": CFG["background_colors"][sc["seed"] % len(CFG["background_colors"])],
                  "steps": [{"phase": s["phase"], "sentences": chosen(s["sentences"], CFG["sentences_per_step"]),
                             "images": [images[k]["file"] for t in CFG["takes"]
                                        if (k := f"{s['step']:02d}-{t}") in images],
                             **({"voice": voices[s["step"]]} if s["step"] in voices else {})}
                            for s in sc["steps"]]})
(ROOT / "site/shows.json").write_text(json.dumps(
    {"seconds_per_step": CFG["seconds_per_step"], "shows": shows}, ensure_ascii=False) + "\n", "utf-8")
print(f"公開 {len(shows)}本")
