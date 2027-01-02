"""型から1作品のシナリオを作る。対象物を渡す場面を先に決め、そこから1枚目まで逆にたどって書かせる。

viewer側の台詞も書かせるが、動画には出さない（会話のつながりを保つためと、記録のため）。
"""
import argparse
import json
import pathlib
import random
import re
import time

from gemma import ask, obj
from template import BODY_TARGETS, CFG, EMOTIONS, INTENTS, LIMITS, SILENT, candidates, load, target_problem, unsafe

MAX_TRIES = 6
MOMENTS = ["朝いちばん", "昼休み", "雨の日", "夕暮れ", "帰りぎわ", "久しぶりに会った日", "忙しい日の合間", "静かな休日", "少し寒い日", "失敗した直後", "うれしい知らせのあと", "約束の時間の前"]
TEXT = {"type": "string"}
LINE = re.compile(r"[ぁ-んァ-ヶ一-龠々ーa-zA-Z0-9０-９、。！？…〜・]+")
JAPANESE = re.compile(r"[ぁ-んァ-ヶ一-龠]")


def budget(slides):
    """1枚の台詞に使える文字数。全体がおよそ20秒（9枚なら30秒）に収まるように決める。"""
    n, spoken = len(slides), sum(s["intent"] != SILENT for s in slides)
    total = CFG["total_seconds"] * n / CFG["slides_default"]
    seconds = (total - (n - spoken) * CFG["silent_seconds"] - n * CFG["gap_seconds"]) / spoken
    top = round(seconds * CFG["chars_per_second"])
    return max(6, round(top * 0.55)), top


def roles(t):
    me = t["relation"]["illustration"]
    return t["relation"][me], t["relation"]["lower" if me == "upper" else "upper"], "上" if me == "upper" else "下"


def design(t):
    """日本語の属性、服装、小物、対象物を、絵の指示に使う英語へ直す。同じ型なら毎回同じになる。"""
    schema = obj(gender={"type": "string", "enum": ["woman", "man"]}, hair=TEXT, eyes=TEXT, body=TEXT, outfit=TEXT,
                 accessories={"type": "array", "items": TEXT, "minItems": len(t["accessories"]), "maxItems": len(t["accessories"])}, target=TEXT, target_name=TEXT)
    prompt = (f"次の日本語を、アニメ絵の生成に使う短い英語の語句に直す。書かれていない髪型、髪色、瞳の色は、属性に合うものを1つ決める。"
              f"性別が書かれていなければwomanにする。人物は20歳以上の大人。服は色と種類を具体的に書き、肌の露出は少なくする。\n"
              f"年齢: {t['illustration']['age']}歳\n属性: {t['illustration']['attributes']}\n服装: {t['illustration']['outfit']}\n小物: {json.dumps(t['accessories'], ensure_ascii=False)}\n対象物: {t['target']}\n"
              "hairは髪型と色、eyesは瞳の色、bodyは年齢に合う顔立ちと体つき（年齢の数字は書かない）、accessoriesは小物を同じ順で、targetは対象物だけを書く。target_nameだけは日本語で、対象物を会話で呼ぶときの短い名前（例: 手編みの赤いマフラー→マフラー）。")
    d = ask([{"role": "user", "content": prompt}], schema, temperature=0, max_tokens=400)
    if word := unsafe(json.dumps(d)):
        raise SystemExit(f"人物の設定に使えない言葉が出ました: {word}")
    if d["target_name"] not in t["target"]:
        d["target_name"] = t["target"]
    d["target"] = BODY_TARGETS.get(t["target"], d["target"])
    return d


def rules(t):
    me, you, rank = roles(t)
    low, top = budget(t["slides"])
    bans = "".join(f"\n- {x}" for x in t["prohibitions"]) or "\n- （なし）"
    slides = "\n".join(
        f"{i}枚目: viewerは{INTENTS[s['intent']]['viewer']}。lineは感情「{s['emotion']}」で、" +
        (f"{INTENTS[s['intent']]['speaker']}（{s['intent']}）。" if s["intent"] != SILENT else "無言。表情としぐさだけで答える。")
        for i, s in enumerate(t["slides"], 1))
    limits = "\n".join(f"- {x}。" for x in LIMITS["シナリオへの指示"])
    return f"""あなたは短い会話劇の脚本家。{len(t['slides'])}枚のイラストで見せる、約20秒の会話を書く。

登場人物は2人。どちらも20歳以上の大人。
- 話し手（イラストに描かれる人）: {me}。{t['illustration']['age']}歳。{t['illustration']['attributes']}。服装は{t['illustration']['outfit']}。
- 相手（画面に出ない人）: {you}。{t['viewer']['attributes'] or '指定なし'}。服装は{t['viewer']['outfit'] or '指定なし'}。
- 立場は話し手が{rank}。口調、敬語の使い方、相手の呼び方をこの立場に合わせ、最後まで変えない。
場面: {t['note'] or '指定なし'}

各枚の決まり:
{slides}

会話の形: 1枚ごとに、まず相手が一言話し（viewer、25字以内、空にしない）、話し手がその言葉に直接答える（line）。同じ枚のviewerとlineは必ずかみ合わせる。相手の言葉は画面に出ない。だから、lineだけを続けて読んでも、何の話かがわかるように書く。
{CFG['target_slide']}枚目で、話し手が「{t['target']}」を自分から進んで相手に{'見せる' if t['target'] in BODY_TARGETS else '渡す、または見せる'}。そこが話の目的地で、それより前の枚ではまだ渡さない。{CFG['target_slide']}枚目のlineには、対象物の名前（会話で呼ぶときの短い名前）と、なぜ出すのかがわかる言葉を入れる。それより前の枚は、そこへ自然につながる理由と気持ちの流れにする。

台詞の決まり:
- lineは{low}〜{top}字。自然な話し言葉で、声に出して読みやすくする。「」は付けない。
- 指定された感情と意図を必ず守る。意図が「無言」の枚は、lineを空の文字列にする。
- 同じ言い回しをくり返さない。説明文やト書きを書かない。
{limits}
使ってはいけないもの:{bans}"""


def check(s, slide, t, low, top):
    """1枚分の台詞とポーズの、決まりから外れた所。"""
    out, line = [], s["line"]
    if slide["intent"] == SILENT:
        return ["無言の枚に台詞がある"] if line else []
    if not low - 2 <= len(line) <= top + 4:
        out.append(f"台詞が{len(line)}字（{low}〜{top}字にする）")
    if not LINE.fullmatch(line) or not JAPANESE.search(line):
        out.append("台詞に使えない文字がある")
    if any(b and b in line for b in t["prohibitions"]):
        out.append("禁止事項の言葉がある")
    return out


def write(t, seed, name):
    """最後の枚から逆順に筋を作り、次に1枚目から順に読み直して台詞を仕上げる。"""
    n, (low, top) = len(t["slides"]), budget(t["slides"])
    rng = random.Random(seed)
    base = [{"role": "system", "content": rules(t)}]
    plan_schema = obj(ending=TEXT, reverse={"type": "array", "minItems": n, "maxItems": n, "items": obj(
        slide={"type": "integer"}, why=TEXT, viewer=TEXT, line=TEXT)})
    final_schema = obj(title=TEXT, slides={"type": "array", "minItems": n, "maxItems": n, "items": obj(
        slide={"type": "integer"}, viewer=TEXT, line=TEXT, pose=TEXT)})
    notes = ""
    for attempt in range(MAX_TRIES):
        plan_ask = {"role": "user", "content":
                    f"今回のきっかけは「{rng.choice(MOMENTS)}」。まずendingに、話し手が{CFG['target_slide']}枚目でその対象物を出すことになった理由を1文で決める。"
                    f"次にreverseへ、{n}枚目から1枚目へ逆の順に、「次の枚がこうなるには、その前に何があったか」をwhyに20字以内で書きながら、viewerとlineの案を作る。"}
        plan = ask(base + [plan_ask], plan_schema, seed + attempt, 0.9)
        final_ask = {"role": "user", "content":
                     f"この筋を1枚目から{n}枚目の順に並べ直し、通して読んで、つながらない所、不自然な言葉、立場に合わない口調を直して仕上げる。"
                     f"lineの長さは{low}〜{top}字。{CFG['target_slide']}枚目のlineには「{name}」という言葉を入れる。poseには、その枚の話し手の姿勢と手のしぐさを、短い英語で書く（例: one hand on cheek, leaning forward）。"
                     f"poseは台詞に合わせて1枚ずつ変え、表情、服、背景、相手の姿は書かない。titleは12字以内の題名。" + notes}
        talk = base + [plan_ask, {"role": "assistant", "content": json.dumps(plan, ensure_ascii=False)}, final_ask]
        final = ask(talk, final_schema, seed + attempt, 0.6)
        slides = sorted(final["slides"], key=lambda s: s["slide"])
        errors = ["viewerが空の枚がある"] if any(len(re.sub(r"[^ぁ-んァ-ヶ一-龠]", "", s["viewer"])) < 3 for s in slides) else []
        errors += [] if [s["slide"] for s in slides] == list(range(1, n + 1)) else ["slideの番号がそろっていない"]
        for s, want in zip(slides, t["slides"]):
            s["line"] = re.sub(r"[「」\s]", "", s["line"]).replace("!", "！").replace("?", "？")
            if want["intent"] == SILENT:
                s["line"] = ""
            errors += [f"{s['slide']}枚目: {e}" for e in check(s, want, t, low, top)]
        goal = slides[CFG["target_slide"] - 1]
        if goal["line"] and name not in goal["line"]:
            errors.append(f"{CFG['target_slide']}枚目の台詞に「{name}」という言葉が無い")
        lines = [s["line"] for s in slides if s["line"]]
        if len(set(lines)) < len(lines):
            errors.append("同じ台詞がある")
        if len({s["pose"] for s in slides}) < n:
            errors.append("同じポーズがある")
        if word := unsafe(json.dumps([final["title"], slides, plan["ending"]], ensure_ascii=False)):
            errors.append(f"使えない言葉「{word}」がある")
        if not errors:
            return final["title"], plan["ending"], slides, attempt
        print(f"書き直し{attempt + 1}: {' / '.join(errors)}", flush=True)
        notes = "\n前回の案はこの点で不採用だった。直すこと: " + " / ".join(errors)
    raise SystemExit("決まりを満たすシナリオができませんでした")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", required=True)
    ap.add_argument("--out", required=True, help="作品のフォルダ")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--target", default="", help="対象物。空ならリストから乱数で選ぶ")
    ap.add_argument("--bgm", default="", help="型のBGMの代わりに使うファイル名（なし=無音）")
    a = ap.parse_args()
    t = load(a.template)
    if a.bgm:
        t["bgm"] = a.bgm
        from template import problems
        if bad := problems(t):
            raise SystemExit("\n".join(bad))
    seed = a.seed if a.seed is not None else random.SystemRandom().randrange(2**31)
    t["target"] = a.target.strip() or random.Random(seed).choice(candidates(t))
    if why := target_problem(t["target"], t):
        raise SystemExit(f"対象物「{t['target']}」: {why}")
    print(f"対象物: {t['target']}", flush=True)
    started = time.time()
    look = design(t)
    title, ending, slides, retries = write(t, seed, look["target_name"])
    for s, want in zip(slides, t["slides"]):
        s.update(emotion=want["emotion"], intent=want["intent"])
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "work.json").write_text(json.dumps(
        {"title": title, "template": t, "seed": seed, "ending": ending, "design": look, "slides": slides},
        ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"「{title}」 {time.time() - started:.0f}秒、書き直し{retries}回")
    for s in slides:
        print(f"{s['slide']} [{s['emotion']}/{s['intent']}] （{s['viewer']}）→ {s['line'] or '（無言）'}  | {s['pose']}")


if __name__ == "__main__":
    main()
