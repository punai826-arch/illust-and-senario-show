"""型（テンプレート）の読み込みと検査。Issueフォームの本文から型のJSONも作る。"""
import argparse
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
CONF = ROOT / "config/slideshow"
TEMPLATES = CONF / "templates"
CFG = json.loads((CONF / "settings.json").read_text("utf-8"))
EMOTIONS = json.loads((CONF / "emotions.json").read_text("utf-8"))
INTENTS = json.loads((CONF / "intents.json").read_text("utf-8"))
LIMITS = json.loads((CONF / "restrictions.json").read_text("utf-8"))
SILENT = "無言"
BLANK = ("", "_No response_", "なし", "None")
MAX_ACCESSORIES = LIMITS["服飾小物の最大数"]
AGES = range(max(20, LIMITS["年齢"]["最小"]), LIMITS["年齢"]["最大"] + 1)  # 20歳より下には下げられない

# 制限の中身はすべて restrictions.json にある。型では外せない
BODY_TARGETS = LIMITS["対象物にできる体の部位"]
BANNED = [re.compile("|".join(w["日本語"]) + r"|\b(?:" + "|".join(w["英語"]) + r")\b", re.I) for w in LIMITS["使えない言葉"].values()]
AGE = re.compile(r"(\d{1,3})\s*(?:歳|才|years? old)")


def unsafe(text):
    """固定の禁止事項に触れる言葉を返す。無ければNone。"""
    for m in (b.search(text) for b in BANNED):
        if m:
            return m.group(0)
    return next((m.group(0) for m in AGE.finditer(text) if int(m.group(1)) < AGES[0]), None)


def spoken(line):
    """読み上げに渡す文。「！」があると読み上げの部品が止まるので置き換える（字幕は元のまま）。"""
    line = re.sub(r"[！!]+(?=[？?])|(?<=[？?])[！!]+", "", line)
    line = re.sub(r"[！!]+", "。", line)
    return line if line[-1] in "。？…" else line + "。"


def target_problem(target, t):
    """その型でこの対象物を使えない理由。使えるなら空。"""
    if not isinstance(target, str) or not target.strip():
        return "空です"
    if word := unsafe(target):
        return f"「{word}」は使えません"
    for intent in LIMITS["対象物が体の部位のとき使えない意図"] if target in BODY_TARGETS else []:
        if intent in [s.get("intent") for s in t.get("slides", [])]:
            return f"体の一部のときは「{intent}」を使えません（断った人に体を見せさせる流れは作りません）"
    return ""


def candidates(t):
    """型の対象物リスト。空なら共通リスト（targets.txt）のうち、この型で使えるもの。"""
    if t.get("targets"):
        return list(dict.fromkeys(t["targets"]))
    lines = [x.strip() for x in (CONF / "targets.txt").read_text("utf-8").splitlines()]
    return [x for x in dict.fromkeys(lines) if x and not x.startswith("#") and not target_problem(x, t)]


def problems(t):
    """型のおかしな所を、直し方がわかる文で並べる。"""
    out = []
    for path in (("name",), ("relation", "upper"), ("relation", "lower"), ("illustration", "attributes"),
                 ("illustration", "outfit")):
        v = t
        for k in path:
            v = v.get(k) if isinstance(v, dict) else None
        if not isinstance(v, str) or not v.strip():
            out.append(f"「{'.'.join(path)}」が空です")
    if out:
        return out
    if t["relation"].get("illustration") not in ("upper", "lower"):
        out.append("relation.illustration は upper（イラスト側が上）か lower（下）にしてください")
    if t.get("composition") not in CFG["compositions"]:
        out.append("構図は「上から」か「下から」にしてください")
    if t["illustration"].get("age") not in AGES:
        out.append(f"イラスト側の年齢は{AGES[0]}〜{AGES[-1]}の数字にしてください")
    if len(t.get("accessories", [])) > MAX_ACCESSORIES:
        out.append(f"服飾小物は{MAX_ACCESSORIES}個までです")
    slides = t.get("slides", [])
    if not CFG["target_slide"] <= len(slides) <= CFG["slides_max"]:
        out.append(f"スライドは{CFG['target_slide']}〜{CFG['slides_max']}枚にしてください")
    for i, s in enumerate(slides, 1):
        if s.get("emotion") not in EMOTIONS:
            out.append(f"{i}枚目の感情「{s.get('emotion')}」は一覧（emotions.json）にありません")
        if s.get("intent") not in INTENTS:
            out.append(f"{i}枚目の意図「{s.get('intent')}」は一覧（intents.json）にありません")
    intents = [s.get("intent") for s in slides]
    if slides and all(i == SILENT for i in intents):
        out.append("全部が無言です。1枚以上に台詞の意図を入れてください")
    if not isinstance(t.get("targets", []), list):
        out.append("targets は [\"対象物\", ...] の形にしてください")
    else:
        out += [f"対象物「{x}」: {why}" for x in t.get("targets", []) if (why := target_problem(x, t))]
        if not out and not candidates(t):
            out.append("使える対象物がありません。型の対象物リストか config/slideshow/targets.txt に足してください")
    bgm = t.get("bgm") or "なし"
    if bgm not in BLANK and (pathlib.PurePath(bgm).name != bgm or not (CONF / "bgm" / bgm).is_file()):
        out.append(f"BGM「{bgm}」が config/slideshow/bgm/ にありません")
    # 禁止事項の欄は「〜を出さない」という指定なので、言葉の検査から外す
    texts = {k: v for k, v in t.items() if k != "prohibitions"}
    if word := unsafe(json.dumps(texts, ensure_ascii=False)):
        out.append(f"「{word}」は使えません（性的な内容と、{AGES[0]}歳未満に見える人物は作れない決まりです）")
    return out


def load(tid):
    if not re.fullmatch(r"[\w-]+", tid):
        raise SystemExit(f"型のID「{tid}」が正しくありません")
    p = TEMPLATES / f"{tid}.json"
    if not p.exists():
        raise SystemExit(f"型「{tid}」がありません。あるのは: {', '.join(x.stem for x in sorted(TEMPLATES.glob('*.json')))}")
    t = json.loads(p.read_text("utf-8"))
    if bad := problems(t):
        raise SystemExit(f"型「{tid}」を直してください:\n- " + "\n- ".join(bad))
    return {**t, "id": tid}


def usable():
    """自動生成に使える型のID。壊れた型は知らせて飛ばす。"""
    wanted, out = CFG["auto"]["templates"], []
    for p in sorted(TEMPLATES.glob("*.json")):
        t = json.loads(p.read_text("utf-8"))
        if not t.get("enabled", True) or wanted and p.stem not in wanted:
            continue
        if bad := problems(t):
            print(f"::warning::型「{p.stem}」を飛ばします: {' / '.join(bad)}", file=sys.stderr)
            continue
        out.append(p.stem)
    return out


def age_of(text):
    """「28」「28歳」「２８」を数字にする。読めなければ、そのまま返して検査で知らせる。"""
    m = re.fullmatch(r"(\d{1,3})\s*[歳才]?", text)
    return int(m.group(1)) if m else text


def from_issue(body):
    """Issueフォームの本文（### 見出し と値の繰り返し）を型にする。"""
    parts = re.split(r"^### (.+?)\s*$", body.replace("\r\n", "\n"), flags=re.M)
    f = {k.strip(): v.strip() for k, v in zip(parts[1::2], parts[2::2])}

    def get(key):
        v = f.get(key, "")
        return "" if v in BLANK else v

    def rows(key):
        return [x for line in get(key).splitlines() if (x := line.strip().lstrip("-・").strip())]

    slides = []
    for i in range(1, CFG["slides_max"] + 1):
        emotion, intent = get(f"{i}枚目の感情"), get(f"{i}枚目の意図")
        if emotion and intent:
            slides.append({"emotion": emotion, "intent": intent})
    return {
        "name": get("型の名前"), "enabled": True,
        "relation": {"upper": get("上の立場"), "lower": get("下の立場"),
                     "illustration": "upper" if get("イラスト側の立場").startswith("上") else "lower"},
        "illustration": {"age": age_of(get("イラスト側の年齢")), "attributes": get("イラスト側の属性"), "outfit": get("イラスト側の服装")},
        "viewer": {"attributes": get("viewer側の属性"), "outfit": get("viewer側の服装")},
        "accessories": rows("服飾小物"), "composition": get("構図"), "slides": slides,
        "targets": rows("対象物リスト"), "prohibitions": rows("禁止事項"), "note": get("場面の補足"),
        "bgm": get("BGM") or "なし",
    }


def main():
    """Issueのイベントを型ファイルへ反映し、返信の文をファイルに書く。"""
    ap = argparse.ArgumentParser()
    ap.add_argument("--event", required=True, help="GITHUB_EVENT_PATH")
    ap.add_argument("--reply", required=True)
    a = ap.parse_args()
    event = json.loads(pathlib.Path(a.event).read_text("utf-8"))
    issue, action = event["issue"], event["action"]
    path = TEMPLATES / f"issue-{int(issue['number'])}.json"
    reply = pathlib.Path(a.reply)
    if action in ("closed", "reopened"):
        if not path.exists():
            reply.write_text("保存済みの型が無いので、何もしませんでした。\n", "utf-8")
            return
        t = json.loads(path.read_text("utf-8"))
        t["enabled"] = action == "reopened"
        reply.write_text("この型を自動生成に戻しました。\n" if t["enabled"] else
                         "この型を自動生成から外しました（ファイルは残ります）。Issueを開き直すと戻ります。\n", "utf-8")
    else:
        t = from_issue(issue.get("body") or "")
        if bad := problems(t):
            reply.write_text("型を保存できませんでした。このIssueの本文を編集して直すと、もう一度保存します。\n\n- " + "\n- ".join(bad) + "\n", "utf-8")
            return
        reply.write_text(f"型を保存しました。次回の生成から使います。\n\n- 型のID: `{path.stem}`（手動で作るときに入力します）\n"
                         "- 内容を変えるときは、このIssueの本文を編集してください。\n- 使うのをやめるときは、Issueを閉じてください。\n", "utf-8")
    TEMPLATES.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(t, ensure_ascii=False, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
