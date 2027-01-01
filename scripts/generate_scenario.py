"""シナリオを1本（6ステップ×2文）生成して data/scenarios/ に保存する。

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
APOLOGY = next(p["steps"][0] for p in CFG["phases"] if p["name"] == "謝罪")  # 謝り始めるステップ
OFF_SEASON = re.compile(r"桜|紅葉|落ち葉|雪|こたつ|木枯らし|枯れ葉|春|秋|冬")
FACE = re.compile(r"顔色|顔し|顔つき|目つき|にらま")
LITERARY = re.compile(r"沈黙|静寂|虚ろ|溶け|響[くいき]|儚|彼方|蝉時雨|陽炎|宿命|永遠")
ROLE_SPEECH = re.compile(r"(わ|わね|わよ|のよ|のね|かしら)[。？！」]$")
# 台詞は気持ちだけにする。物、場所、天気、ほかの人の名前が出たら書き直させる
CONCRETE = re.compile(
    r"井戸|桶|水|海|川|潮|舟|米|飯|麦茶|野菜|畑|鎌|草|バス|自転車|電話|受話器|扇風機|回覧板|記録|帳|鍵|戸|"
    r"薬|袋|道具|お金|村|町|家|部屋|学校|役場|倉庫|空|雨|風|暑|日差し|太陽|汗|蝉|夏|隣|おばあ|おじ|奥さん|赤ちゃん|みんな")
SENTENCE = re.compile(r"「[^」]+」|[^。？！「」]+[。？！]")

SYSTEM = """あなたは、人の気持ちをふだんの話し言葉で書くのがうまい日本の作家です。文学的な文章ではなく、口からそのまま出たような俗っぽい台詞だけで掌編を書きます。
語り手は一人の人物「{name}」で、一人称は「{pronoun}」。目の前にいる「あなた」（読者）に向けて語ります。
「あなた」は最初から最後まで何も言わず、何もしません。「あなた」の台詞・動作・表情の変化は書きません。顔つきや顔色にも触れません。
語り手は「あなた」を、黙っていることにさえ深い意味がある特別な人だと思い込んでいます。
背景（台詞には出さない）: {world}。季節は真夏。

指示されるたびに、続きをちょうど2文だけ書きます。
- 2文とも、語り手が声に出す台詞にして、1文ずつ「」で囲む。地の文、ト書きは一切書かない。
- 台詞は、いまの気持ちだけにする。うれしい、怖い、さみしい、腹が立つ、恥ずかしい、つらい、のような気持ちが、そのまま口から出た言葉にする。
- 物の名前は一切出さない。道具、食べ物、建物、場所、天気、体の不調、ほかの人のことも言わない。
- 説明をしない。何があったか、なぜそうなったか、いま何をしているかは言わない。抽象的なままでよい。
- 2文は同じひとつの気持ちを話す。別々のひとことを並べない。「あ、」で始める文は続けて使わない。
- 近所の人にこぼすような、くだけた口語にする。「〜なんです」「〜ですよね」「〜しちゃった」「だって」「もう」「なんで」のような、口をついて出る言い方を使う。
- 台詞は14字以内で、文として言い終える。詩的な比喩、しみじみした言い回し、むずかしい言葉は使わない。
- 冗談や笑わせる芝居にはしない。語り手は本気で追いつめられている。自分や相手の体を傷つける話、死ぬ話はしない。
- {grave}番目からは深刻にする。取り返しはつかない。慰め、仲直り、明るい締めくくりは書かない。
- 1文は{max_s}字以内、2文の合計は{min_t}字以上{max_t}字以内。短い文と長めの文を混ぜ、話す調子を変える。
- 毎回、指示された気持ちの動きを必ず台詞に出す。主語と述語の通った、声に出して読める文にする。
- 「わ」「のよ」「わね」のような役割語や、甘い褒め言葉は使わない。
- 謝罪の言葉「ごめんなさい」「すみません」「許して」「申し訳」は、{apology}番目より前では使わない。
- 前に使った言い回しや語尾を繰り返さない。同じ台詞を二度言わせない。
- 本文だけを書く。番号や見出しは書かない。

文体の見本（別の話。真似るのは調子だけで、言葉は使わない）:
「なんか、もやもやします」「ずっと引っかかってて」
「うらやましかったんです」「なんでわたしだけなの」
「素直に喜べばよかった」「いまさら遅いですよね」"""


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


def validate_step(sentences, previous, step):
    errors = []
    if any(ROLE_SPEECH.search(s) for s in sentences):
        errors.append("役割語の語尾")
    if sum(s.startswith("「") for s in sentences) != CFG["sentences_per_step"]:
        errors.append("台詞の数")
    if step < APOLOGY and re.search(r"ごめん|許して|すまな|すみません|申し訳", "".join(sentences)):
        errors.append("早すぎる謝罪")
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
        max_s=CFG["max_chars_per_sentence"], min_t=CFG["min_chars_per_step"], max_t=CFG["max_chars_per_step"],
        grave=APOLOGY - 1, apology=APOLOGY)}]
    steps, previous, retries = [], [], 0
    for i, role in enumerate(CFG["step_roles"], 1):
        ask = {"role": "user", "content": f"{i}/{CFG['steps']}。{role.format(**theme)}。台詞だけを2文。"}
        for attempt in range(max_tries):
            note = f"（前の案は{'・'.join(errors)}で不採用。1文は8〜13字で）" if attempt else ""
            retry = {"role": "user", "content": ask["content"] + note}
            text = chat(url, messages + [retry], seed + i * 100 + attempt, GRAMMAR)
            sentences = split_sentences(text, pronoun)
            errors = validate_step(sentences, previous, i)
            if not errors:
                break
            retries += 1
        else:
            raise RuntimeError(f"ステップ{i}が条件を満たしません: {errors} {text}")
        messages += [ask, {"role": "assistant", "content": "".join(sentences)}]
        previous += sentences
        phase = next(p["name"] for p in CFG["phases"] if i in p["steps"])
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
    themes = json.loads((ROOT / "config/themes.json").read_text("utf-8"))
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
