"""シナリオ用モデルの選定テスト。起動中のllama-serverに同じ題材を書かせ、Markdownで出す。

chat : 本番と同じ、1ステップずつの指示（Gemmaなど指示に従えるモデル）
novel: 題名・設定・プロットを渡して全文を一度に書かせる（Wanabi-Novelistのような小説特化モデル）
"""
import argparse
import json
import time
import urllib.request

import generate_scenario as g

_theme_config = json.loads((g.ROOT / "config/themes.json").read_text("utf-8"))
THEMES = {
    f"{category}:{item}": {"id": f"{category}:{item}", "category": category, "item": item}
    for category, items in _theme_config["themes"].items()
    for item in items
}


def novel(url, theme, name, pronoun, seed):
    # 学習時の書式: 指示文、レーティング、「# 項目:」の順
    plot = "\n".join(f"{i}. {r.format(**theme)}" for i, r in enumerate(g.CFG["step_roles"], 1))
    prompt = ("[INST]以下の情報に基づいて小説本文を生成してください。レーティング: general\n"
              f"# ジャンル:\n日常、掌編\n# 設定:\n{g.CFG['world']}。季節は真夏の盛り。語り手は{name}、一人称は「{pronoun}」。"
              "目の前の「あなた」は何も言わず、何もしない。地の文はなく、気持ちだけを言う、くだけた話し言葉の台詞だけ。物の名前や説明は出さない。\n"
              f"# プロット:\n{plot}\n# セリフ量: 台詞のみ[/INST]")
    n = g.CFG["sentences_per_step"]
    gbnf = "root ::= " + "q " * (n * g.CFG["steps"]) + "\nq ::= \"「\" c{4,24} \"」\"\nc ::= [ぁ-んァ-ヶ一-龠々ー、…]"
    body = {"prompt": prompt, "grammar": gbnf, "seed": seed, "n_predict": 900,
            "temperature": 0.8, "top_p": 0.95, "repeat_penalty": 1.1}
    req = urllib.request.Request(url + "/completion", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        s = g.split_sentences(json.load(r)["content"], pronoun)
    return [s[i:i + n] for i in range(0, len(s), n)]


ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://127.0.0.1:8080")
ap.add_argument("--mode", choices=["chat", "novel"], required=True)
ap.add_argument("--label", required=True)
a = ap.parse_args()
for tid, seed in (("ido", 11), ("denwa", 22)):
    t = time.time()
    try:
        if a.mode == "chat":
            steps = [s["sentences"] for s in g.generate(a.url, THEMES[tid], "澪", "わたし", seed)[1]]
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
