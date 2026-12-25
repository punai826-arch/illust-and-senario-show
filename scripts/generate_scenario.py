"""シナリオを1本（10ステップ×3文）生成して data/scenarios/ に保存する。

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
OFF_SEASON = re.compile(r"桜|紅葉|落ち葉|雪|こたつ|木枯らし|枯れ葉|春|秋|冬")
FACE = re.compile(r"顔色|顔し|顔つき|目つき|にらま")
LITERARY = re.compile(r"沈黙|静寂|虚ろ|溶け|響[くいき]|儚|彼方|蝉時雨|陽炎|宿命|永遠")
ROLE_SPEECH = re.compile(r"(わ|わね|わよ|のよ|のね|かしら)[。？！」]$")
SENTENCE = re.compile(r"「[^」]+」|[^。？！「」]+[。？！]")

SYSTEM = """あなたは、ご近所の世間話を書くのがうまい日本の作家です。文学的な文章ではなく、生活感まる出しの俗っぽい話し言葉で掌編を書きます。
語り手は一人の人物「{name}」で、一人称は「{pronoun}」。目の前にいる「あなた」（読者）に向けて語ります。
「あなた」は最初から最後まで何も言わず、何もしません。「あなた」の台詞・動作・表情の変化は書きません。怒ったり顔を背けたりもしません。顔つきや顔色にも触れません。
語り手は「あなた」を、沈黙にさえ深い意味がある特別な人だと思い込んでいます。
世界はいつも同じ: {world}。季節はいつも真夏の盛りです。今回の場所: {scene}。
海が村を沈めるのかどうかは、最後まで決して明かさない。沈むとも沈まないとも書かない。滅亡の原因も説明しない。

指示されるたびに、続きをちょうど3文だけ書きます。
- 3文とも、語り手が声に出す台詞にして、1文ずつ「」で囲む。地の文、情景や動作の説明、ト書きは一切書かない。
- 語り手が何をしたかは、「〜しますね」「〜しちゃいました」「あ、割れた」のように、台詞だけで分かるようにする。
- 何の話か、台詞だけを読んで分かるように、物の名前をはっきり言う。「これ」「それ」だけで済ませない。井戸、桶、受話器のように毎回名指しする。
- 話はとても簡単にする。小学生が一度聞いただけで筋が分かるようにする。1回に起こることは1つだけ。
- 話に出す物は「{item}」、困る人は「{who}」だけにしぼる。ほかの物の名前、ほかの人、新しい出来事、昔の事情を足さない。
- 3文は同じひとつのことを話す。別々のひとことを並べない。「あ、」で始める文は続けて使わない。
- 台詞は、近所の人に立ち話でこぼすような、くだけた口語にする。「〜ですって」「〜ですよね」「〜しちゃいました」「やだ」「うわ」「だって」のような、口をついて出る言い方を使う。
- 台詞の中身は、ふだんの暮らしの用事にする。むずかしい言葉や回りくどい言い方は使わず、短くはっきり言う。
- 台詞は14字以内で、文として言い終える。詩的な比喩、情緒的な言い回し、終末を語る言葉、しみじみした台詞は使わない。
- 「沈黙」「静寂」「虚ろ」「溶ける」「響く」のような文学的な言葉は使わない。滅亡や海のことは、わざわざ説明しない。
- 8番目からは深刻にする。「{item}」がなくなって「{who}」がどう困るのかを、はっきり言う。取り返しはつかない。慰め、解決策、明るい締めくくり、食事の誘いは書かない。言葉づかいは最後まで普段のままにする。
- 冗談や笑わせる芝居にはしない。語り手は所帯じみたことを、本気で焦りながら言っている。語り手が自分の体を傷つける描写はしない。
- 1文は{max_s}字以内、3文の合計は{min_t}字以上{max_t}字以内。短い文と長めの文を混ぜ、話す調子を変える。
- 毎回、指示された出来事を必ず本文の中で起こす。世間話だけで終わらせない。
- 主語と述語の通った、声に出して読める文にする。
- 「わ」「のよ」「わね」のような役割語や、甘い褒め言葉は使わない。
- 謝罪の言葉「ごめんなさい」「すみません」「許して」「申し訳」は、9番目より前では使わない。
- 前に使った言い回しや語尾を繰り返さない。同じ台詞を二度言わせない。
- 本文だけを書く。番号や見出しは書かない。

文体の見本（別の話。真似るのは調子だけで、言葉は使わない）:
「おわびに雨戸を拭きますね」「雨戸、砂だらけですもんね」「すぐきれいにします」
「あっ、雨戸が外れた」「下に落ちて割れちゃった」「もう直せません」
「雨戸は村にあれ一枚なんです」「もう台風を防げません」「隣のご夫婦の家なのに」
「怒ってると勘違いして」「大事な雨戸を割りました」「本当にごめんなさい」"""


# 上限ちょうどで切ると語の途中で終わるため、文法は緩めにし、超過は validate_step で弾く
GRAMMAR = ('root ::= q q q\nq ::= "「" c{4,%d} "？"? "」"\n'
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
    if step < 9 and re.search(r"ごめん|許して|すまな|すみません|申し訳", "".join(sentences)):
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
    if sum(s.count("これ") + s.count("それ") for s in sentences) > 1:
        errors.append("物の名前がない")
    openings = [s.startswith("「あ、") for s in previous[-3:] + sentences]
    if sum(openings) > 1:
        errors.append("「あ、」の続けすぎ")
    if "".join(previous + sentences).count("本当に") > 3 and "本当に" in "".join(sentences):
        errors.append("「本当に」の使いすぎ")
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
    # 筋は題材ごとに決めてある。出す物はひとつ、壊すのも一度、困る人もひとりにして、話を簡単に保つ
    who = random.Random(seed).choice(CFG["people_in_trouble"])
    messages = [{"role": "system", "content": SYSTEM.format(
        name=name, pronoun=pronoun, world=CFG["world"], scene=theme["scene"],
        item=theme["item"], who=who,
        max_s=CFG["max_chars_per_sentence"], min_t=CFG["min_chars_per_step"], max_t=CFG["max_chars_per_step"])}]
    steps, previous, retries = [], [], 0
    for i, role in enumerate(CFG["step_roles"], 1):
        ask = {"role": "user", "content": f"{i}/10。{role.format(**theme, who=who)}。台詞だけを3文。"}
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
                 "この話の題名を、暮らしの物の名前を使った普通の言葉で、10字以内で、題名だけ書いてください。"}], seed,
                 'root ::= [ぁ-んァ-ヶ一-龠々ー]{2,10}', 24)
    return re.sub(r"[「」『』\s#*]", "", title), [theme["act"], theme["accident"], f"{who}が{theme['trouble']}"], steps, retries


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
    character = make_character(rng)
    started = time.time()
    title, acts, steps, retries = generate(a.url, theme, character["name"], character["pronoun"], seed)
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    sid = f"{now:%Y%m%d}-{a.image_model}"
    out = ROOT / "data/scenarios" / f"{sid}.json"
    if out.exists():
        raise SystemExit(f"{out.name} は既にあります。上書きしません。")
    out.write_text(json.dumps({
        "id": sid, "title": title, "created": now.isoformat(timespec="seconds"),
        "seed": seed, "season": "真夏", "theme": theme, "character": character,
        "image_model": a.image_model, "text_model": a.text_model, "acts": acts, "steps": steps, "images": {},
    }, ensure_ascii=False, indent=2) + "\n", "utf-8")
    print(f"{out.name}「{title}」 {time.time()-started:.0f}秒 書き直し{retries}回")


if __name__ == "__main__":
    main()
