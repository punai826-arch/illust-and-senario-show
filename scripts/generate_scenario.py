"""シナリオを1本（台詞5ステップと無言1ステップ）生成して保存する。

llama.cpp の llama-server（OpenAI互換API）に、1ステップずつ書かせる。
文の数と1文の長さは文法（GBNF）で強制し、合計文字数・重複・季節は
validate_step で確かめて、外れたステップだけ書き直させる。
"""
import argparse
import datetime
import json
import pathlib
import random
import re
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/settings.json").read_text("utf-8"))
CLOSEUPS = json.loads((ROOT / "config/closeups.json").read_text("utf-8"))
REFUSE_STEP, ACCEPT_STEP = CFG["refuse_step"], CFG["accept_step"]
ASK = re.compile(r"[？?]|か」")
REFUSE = re.compile(r"でき(ません|ない)|(?<!機)嫌|いや|だめ|駄目|無理|断り|断る|やめて|したくな|困ります|お許し|遠慮")
ACCEPT = re.compile(r"[分わ]かりました|承知|かしこまりました|受け入れます|お受けします|従います|お見せします|引き受け")
OFF_SEASON = re.compile(r"桜|紅葉|落ち葉|雪|こたつ|木枯らし|枯れ葉|春|秋|冬")
FACE = re.compile(r"顔色|顔し|顔つき|目つき|にらま")
LITERARY = re.compile(r"沈黙|静寂|虚ろ|溶け|響[くいき]|儚|彼方|蝉時雨|陽炎|宿命|永遠")
ROLE_SPEECH = re.compile(r"(わ|わね|わよ|のよ|のね|かしら)[。？！」]$")
# 台詞は気持ちだけにする。物、場所、天気、ほかの人の名前が出たら書き直させる
CONCRETE = re.compile(
    r"井戸|桶|水|海|川|潮|舟|米|飯|麦茶|野菜|畑|鎌|草|バス|自転車|電話|受話器|扇風機|回覧板|記録|帳|鍵|戸|"
    r"薬|袋|道具|お金|村|町|家|部屋|学校|役場|倉庫|空|雨|風|暑|日差し|太陽|汗|蝉|夏|隣|おばあ|おじ|奥さん|赤ちゃん|みんな")
SENTENCE = re.compile(r"「[^」]+」|[^。？！「」]+[。？！]")

SYSTEM = """
あなたは日本語の短編シナリオの台詞を書く。語り手は成人の{name}で、一人称は「{pronoun}」。語り手はご主人様に仕えるメイドで、相手からの要求を受ける側。相手は発話も行動もせず、姿も画像に出さない。
世界設定は背景情報として扱い、台詞で説明しない: {world}

今指定された1ステップの台詞だけを書く。全体の気持ちの流れは、平坦、戸惑い、恥じらい、不服、不服、恥じらい。相手が頼んだことへのメイドの反応だけを話す。相手の台詞を代弁したり、相手に要求を出したり、相手の行動や姿を描写したりしない。同じ要求を別の要求に変えない。

出力は台詞2文だけ。各文を「」で囲み、説明、見出し、番号、箇条書き、地の文、指示の引用は一切付けない。2文は別々の内容にし、合計18〜30字（「」を含む）、各文18字以内にする。短すぎる相づちではなく、自然な口語で気持ちを表す。
謝罪しない。「ごめん」「すまない」「すみません」「申し訳ない」などを使わない。無言に指定されたステップでは台詞を出さない。
「わ」「わよ」「わね」「のよ」「のね」「かしら」で文を終えない。
指定されたステップの役割を守る。要求対象が示された場合は、要求を受けた驚き、拒否、承諾などの反応として自然に話す。指示文や「テーマ設定」などのメタ表現を台詞にしない。
"""



# 上限ちょうどで切ると語の途中で終わるため、文法は緩めにし、超過は validate_step で弾く
GRAMMAR = ('root ::= q q\nq ::= "「" c{4,%d} "？"? "」"\n'
           'c ::= [ぁ-んァ-ヶ一-龠々ー、…]' % (CFG["max_chars_per_sentence"] + 4))


def split_sentences(text, pronoun="わたし"):
    out = []
    for s in SENTENCE.findall(text.replace("\n", "")):
        s = re.sub(r"私|僕", pronoun, s.strip())
        # 短い文で助詞のあとに毎回読点を打つ癖があるので、12字以下の文からは外す
        if len(s) <= 13 and s.count("、") == 1:
            s = re.sub(r"(?<=[はがをにでも])、", "", s)
        out.append(s)
    return out


def validate_order(sentences, step):
    """頼まれた内容を聞き返し、拒否のあとに必ず受諾が来るようにする。受諾の場面より前では受け入れず、受諾の場面では断らない。"""
    text, errors = "".join(sentences), []
    if step == 2 and not ASK.search(text):
        errors.append("聞き返していない")
    if step == REFUSE_STEP and not REFUSE.search(text):
        errors.append("拒否の言葉がない")
    if step < ACCEPT_STEP and ACCEPT.search(text):
        errors.append("早すぎる受諾")
    if step == ACCEPT_STEP and not ACCEPT.search(text):
        errors.append("受諾の言葉がない")
    if step == ACCEPT_STEP and REFUSE.search(text):
        errors.append("受諾の場面での拒否")
    return errors


def validate_step(sentences, previous, step):
    errors = []
    if any(ROLE_SPEECH.search(s) for s in sentences):
        errors.append("役割語の語尾")
    if sum(s.startswith("「") for s in sentences) != CFG["sentences_per_step"]:
        errors.append("台詞の数")
    if re.search(r"ごめん|許して|すまな|すみません|申し訳", "".join(sentences)):
        errors.append("謝罪表現")
    if len(sentences) != CFG["sentences_per_step"]:
        errors.append("文の数")
    if any(len(s) > CFG["max_chars_per_sentence"] for s in sentences):
        errors.append("1文の長さ")
    if sum(map(len, sentences)) > CFG["max_chars_per_step"]:
        errors.append("合計文字数")
    if sum(map(len, sentences)) < CFG["min_chars_per_step"]:
        errors.append("短すぎ")
    if set(sentences) & set(previous) or len(set(sentences)) < len(sentences):
        errors.append("文の重複")
    if FACE.search("".join(sentences)):
        errors.append("あなたの表情")
    if CONCRETE.search("".join(sentences)):
        errors.append("物や場所の名前")
    openings = [s.startswith("「あ、") for s in previous[-2:] + sentences]
    if sum(openings) > 1:
        errors.append("「あ、」の続けすぎ")
    for word in ("本当に", "ずっと", "最低"):
        if "".join(previous + sentences).count(word) > 3 and word in "".join(sentences):
            errors.append(f"「{word}」の使いすぎ")
    if re.search(r"死|消え", "".join(sentences)):
        errors.append("死を思わせる言葉")
    if LITERARY.search("".join(sentences)):
        errors.append("文学的な言葉")
    if OFF_SEASON.search("".join(sentences)):
        errors.append("真夏以外の季語")
    return errors


def chat(url, messages, seed, gbnf=None, max_tokens=140, temperature=0.8):
    body = {"messages": messages, "temperature": temperature, "top_p": 0.95,
            "seed": seed, "max_tokens": max_tokens, "cache_prompt": True,
            "chat_template_kwargs": {"enable_thinking": False}}
    if gbnf:
        body["grammar"] = gbnf
    req = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.load(r)["choices"][0]["message"]["content"].strip()


def generate(url, theme, name, pronoun, seed, max_tries=10):
    # 題材ごとに決めてあるのは気持ちの流れだけ。出来事や物は台詞に出さない
    messages = [{"role": "system", "content": SYSTEM.format(
        name=name, pronoun=pronoun, world=CFG["world"],
        max_s=CFG["max_chars_per_sentence"], min_t=CFG["min_chars_per_step"], max_t=CFG["max_chars_per_step"])}]
    steps, previous, retries = [], [], 0
    for i, role in enumerate(CFG["step_roles"], 1):
        phase = next(p["name"] for p in CFG["phases"] if i in p["steps"])
        if i in CFG.get("silent_steps", []):
            steps.append({"step": i, "phase": phase, "sentences": []})
            continue
        request = f"テーマは「{theme['item']}」。" if i in (2, 4) else ""
        ordered = theme["item"] in CLOSEUPS
        if ordered and str(i) in CFG["order_notes"]:
            request += CFG["order_notes"][str(i)] + "。"
        ask = {"role": "user", "content": f"ステップ{i}/{CFG['steps']}。{role.format(**theme)}。{request}"}
        for attempt in range(max_tries):
            note = f"\n前回の案は「{'・'.join(errors)}」で不採用。違反した条件を直し、条件を守った別の台詞2文だけを出す。" if attempt else ""
            retry = {"role": "user", "content": ask["content"] + note}
            text = chat(url, messages + [retry], seed + i * 100 + attempt, GRAMMAR)
            sentences = split_sentences(text, pronoun)
            errors = validate_step(sentences, previous, i)
            if ordered:
                errors += validate_order(sentences, i)
            if not errors:
                break
            retries += 1
        else:
            raise RuntimeError(f"ステップ{i}が条件を満たしません: {errors} {text}")
        messages += [ask, {"role": "assistant", "content": "".join(sentences)}]
        previous += sentences
        steps.append({"step": i, "phase": phase, "sentences": sentences})
    title = chat(url, messages + [{"role": "user", "content":
                 "この話の題名を、語り手の気持ちを表す普通の話し言葉で、物の名前を使わず、10字以内で、題名だけ書いてください。"}], seed,
                 'root ::= [ぁ-んァ-ヶ一-龠々ー]{2,10}', 24)
    return re.sub(r"[「」『』\s#*]", "", title), steps, retries


def main():
    from characters import make_character
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--image-model", choices=["anima", "dreamshaper"], required=True)
    ap.add_argument("--text-model", required=True, help="記録用のモデル名")
    ap.add_argument("--seed", type=int, default=None)
    a = ap.parse_args()
    seed = a.seed if a.seed is not None else random.SystemRandom().randrange(2**31)
    rng = random.Random(seed)
    theme_config = json.loads((ROOT / "config/themes.json").read_text("utf-8"))
    categories = theme_config["themes"]
    themes = [
        {"id": f"{category}:{item}", "category": category, "item": item}
        for category, items in categories.items()
        for item in items
    ]
    # 直近の作品と同じ題材は避け、全部を使い切ってから繰り返す
    recent = sorted((ROOT / "data/scenarios").glob("*.json"))[-(len(themes) - 1):]
    used = {json.loads(p.read_text("utf-8"))["theme"]["id"] for p in recent}
    theme = rng.choice([t for t in themes if t["id"] not in used])
    character = make_character(rng, a.image_model)
    started = time.time()
    title, steps, retries = generate(a.url, theme, character["name"], character["pronoun"], seed)
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    sid = f"{now:%Y%m%d}-{a.image_model}"
    out = ROOT / "data/scenarios" / f"{sid}.json"
    if out.exists():
        raise SystemExit(f"{out.name} は既にあります。上書きしません。")
    out.write_text(json.dumps({
        "id": sid, "title": title, "created": now.isoformat(timespec="seconds"),
        "seed": seed, "season": "真夏", "theme": theme, "character": character,
        "image_model": a.image_model, "text_model": a.text_model, "steps": steps, "images": {},
    }, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"{out.name}「{title}」 {time.time()-started:.0f}秒 書き直し{retries}回")


if __name__ == "__main__":
    main()
