"""シナリオ用モデルの選定テスト。起動中のllama-serverに同じ題材を書かせ、Markdownで出す。

chat : 本番と同じ、1ステップずつの指示（Gemmaなど指示に従えるモデル）
novel: 題名・設定・プロットを渡して30文を一度に書かせる（Wanabi-Novelistのような小説特化モデル）
"""
import argparse
import json
import time
import urllib.request

import generate_scenario as g

THEMES = {t["id"]: t for t in json.loads((g.ROOT / "config/themes.json").read_text("utf-8"))}


def novel(url, theme, name, pronoun, seed):
    # 学習時の書式: 指示文、レーティング、「# 項目:」の順
    acts = {"act1": "小さな償いをする", "act2": "頼まれていない償いを重ねる", "act3": "村の暮らしに要るものを壊す"}
    plot = "\n".join(f"{i}. {r.format(**theme, **acts)}" for i, r in enumerate(g.CFG["step_roles"], 1))
    prompt = ("[INST]以下の情報に基づいて小説本文を生成してください。レーティング: general\n"
              f"# ジャンル:\n日常、掌編\n# 設定:\n{g.CFG['world']}。季節は真夏の盛り。{theme['scene']}。語り手は{name}、一人称は「{pronoun}」。"
              "目の前の「あなた」は何も言わず、何もしない。台詞は所帯じみた、くだけた話し言葉。\n"
              f"# プロット:\n{plot}\n# セリフ量: 多め[/INST]")
    # 語の途中で切れないよう上限は緩くし、字数超過は⚠で示す
    n = g.CFG["max_chars_per_sentence"] + 12
    gbnf = "root ::= " + "(q q s | q s q | s q q) " * 10 + "\nq ::= \"「\" c{4,24} \"」\"\ns ::= c{4,%d} [。？！]\nc ::= [ぁ-んァ-ヶ一-龠々ー、…]" % n
    body = {"prompt": prompt, "grammar": gbnf, "seed": seed, "n_predict": 900,
            "temperature": 0.8, "top_p": 0.95, "repeat_penalty": 1.1}
    req = urllib.request.Request(url + "/completion", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        s = g.split_sentences(json.load(r)["content"], pronoun)
    return [s[i:i + 3] for i in range(0, len(s), 3)]


ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://127.0.0.1:8080")
ap.add_argument("--mode", choices=["chat", "novel"], required=True)
ap.add_argument("--label", required=True)
a = ap.parse_args()
for tid, seed in (("ido", 11), ("denwa", 22)):
    t = time.time()
    try:
        if a.mode == "chat":
            steps = [s["sentences"] for s in g.generate(a.url, THEMES[tid], "澪", "わたし", seed)[2]]
        else:
            steps = novel(a.url, THEMES[tid], "澪", "わたし", seed)
    except RuntimeError as e:
        print(f"## {a.label} / {tid}\n\n失敗: {e}\n", flush=True)
        continue
    print(f"## {a.label} / {tid}（{time.time() - t:.0f}秒）\n")
    seen = []
    for i, s in enumerate(steps, 1):
        bad = g.validate_step(s, seen, i)
        seen += s
        print(f"{i}. {''.join(s)}" + (f" ⚠{'・'.join(bad)}" if bad else ""))
    print(flush=True)
