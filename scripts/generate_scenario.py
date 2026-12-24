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
- 3文は話がつながるように書く。別々のひとことを並べない。「あ、」で始める文は続けて使わない。
- 台詞は、近所の人に立ち話でこぼすような、くだけた口語にする。「〜ですって」「〜ですよね」「〜しちゃいました」「やだ」「うわ」「だって」のような、口をついて出る言い方を使う。
- 台詞の中身は、暮らしの細かい損得と世間体にする。食べ物、残りの数、値段、弁償、修理、当番、もらい物、貸し借り、暑さ、腰や肩の痛み、人にどう思われるか。毎回ちがう具体的な物の名前を入れる。
- 台詞は14字以内で、文として言い終える。詩的な比喩、情緒的な言い回し、終末を語る言葉、しみじみした台詞は使わない。
- 「沈黙」「静寂」「虚ろ」「溶ける」「響く」のような文学的な言葉は使わない。滅亡や海のことは、わざわざ説明しない。
- 8番目からは深刻にする。失ったもののせいで、村の誰の暮らしが立ち行かなくなるのかを、残りの数や日数、困る人を挙げて具体的に言う。困る人は、赤ん坊、妊婦、隣の夫婦など話ごとに変え、見本のおじいさんは使わない。取り返しはつかない。慰め、解決策、明るい締めくくり、食事の誘いは書かない。言葉づかいは最後まで普段のままにする。
- 冗談や笑わせる芝居にはしない。語り手は所帯じみたことを、本気で焦りながら言っている。語り手が自分の体を傷つける描写はしない。
- 1文は{max_s}字以内、3文の合計は{min_t}字以上{max_t}字以内。短い文と長めの文を混ぜ、話す調子を変える。
- 毎回、指示された出来事を必ず本文の中で起こす。世間話だけで終わらせない。
- 主語と述語の通った、声に出して読める文にする。
- 「わ」「のよ」「わね」のような役割語や、甘い褒め言葉は使わない。
- 謝罪の言葉「ごめんなさい」「すみません」「許して」「申し訳」は、9番目より前では使わない。
- 前に使った言い回しや語尾を繰り返さない。同じ台詞を二度言わせない。
- 本文だけを書く。番号や見出しは書かない。

文体の見本（別の話。真似るのは調子だけで、言葉は使わない）:
「洗濯物、まだ生乾きなんですよ」「柔軟剤も切らしちゃって」「すぐ取り込みますから」
「雨戸、外しちゃいますね」「あ、蝶番が取れた」「うわ、これ直すの高いのに」
「雨戸、薪にして燃やしました」「うちの分、全部です」「もう引き返せませんね」
「台風が来たら終わりなんです」「裏のおじいさん、寝たきりで」「板も釘も、村に残ってません」
「怒ってると勘違いして」「雨戸をみんな燃やしました」「おじいさんまで巻き込みました」"""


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


PLAN_GRAMMAR = ('root ::= l "\\n" l "\\n" l\n'
                'l ::= [ぁ-んァ-ヶ一-龠々ー]{5,20} [るすくぐうつむぶぬ]')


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
    messages = [{"role": "system", "content": SYSTEM.format(
        name=name, pronoun=pronoun, world=CFG["world"], scene=theme["scene"],
        max_s=CFG["max_chars_per_sentence"], min_t=CFG["min_chars_per_step"], max_t=CFG["max_chars_per_step"])}]
    ask = {"role": "user", "content":
           f"構想です。語り手は「{theme['omission']}」ことを、あなたが深く不満に思っていると読み違えます。"
           "追いつめられた語り手がする償いの行動を3つ、だんだん深刻で取り返しがつかなくなる順に、"
           "1行に1つ、20字以内で書いてください。最初は小さな償い、最後は村の暮らしに欠かせないものを失う行動にします。"
           "可笑しい行動や、人の体を傷つける行動は書きません。"
           "台詞ではなく、手を動かす具体的な行動を「〜する」の形で書きます。"
           "例（別の話）: 雨戸を拭く／雨戸を全部外す／雨戸を燃やす"}
    plan = chat(url, messages + [ask], seed, PLAN_GRAMMAR)
    acts = dict(zip(("act1", "act2", "act3"), plan.split("\n")))
    messages += [ask, {"role": "assistant", "content": plan}]
    steps, previous, retries = [], [], 0
    for i, role in enumerate(CFG["step_roles"], 1):
        ask = {"role": "user", "content": f"{i}/10。{role.format(**theme, **acts)}。台詞だけを3文。"}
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
    return re.sub(r"[「」『』\s#*]", "", title), list(acts.values()), steps, retries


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
    theme = rng.choice(json.loads((ROOT / "config/themes.json").read_text("utf-8")))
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
