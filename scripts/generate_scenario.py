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
ROLE_SPEECH = re.compile(r"(わ|わね|わよ|のよ|のね|かしら)[。？！」]$")
SENTENCE = re.compile(r"「[^」]+」|[^。？！「」]+[。？！]")

SYSTEM = """あなたは日本の短編小説家です。純文学の静かな文体で、静かに張りつめた掌編を書きます。
語り手は一人の人物「{name}」で、一人称は「{pronoun}」。目の前にいる「あなた」（読者）に向けて語ります。
「あなた」は最初から最後まで何も言わず、何もしません。「あなた」の台詞・動作・表情の変化は書きません。怒ったり顔を背けたりもしません。
語り手は「あなた」を、沈黙にさえ深い意味がある特別な人だと思い込んでいます。
世界はいつも同じ: {world}。季節はいつも真夏の盛りです。今回の場所: {scene}。
海が村を沈めるのかどうかは、最後まで決して明かさない。沈むとも沈まないとも書かない。滅亡の原因も説明しない。

指示されるたびに、続きをちょうど3文だけ書きます。
- 3文のうち1文だけを、語り手が声に出す台詞にして「」で囲む。残りの2文は地の文。
- 地の文では、人のいなくなった村の暮らしを、道具・音・光・手の動きで淡々と書く。滅亡や海のことは、ふだんの景色の一部として触れるだけにする。
- 台詞は、村の人がふだんの暮らしの中で隣の人に言うような、ごく普通の話し言葉にする。食事、天気、片づけ、当番、借りた物などの具体的な言葉を使う。終末を語る台詞、詩的な比喩、大げさな芝居、冗談は使わない。
- 台詞は14字以内で、文として言い終える。普通の言葉の裏に、本気の焦りや申し訳なさがにじむようにする。
- 滑稽さや可笑しみを出さない。語り手は本気で追いつめられている。語り手が自分の体を傷つける描写はしない。
- 1文は{max_s}字以内、3文の合計は{min_t}字以上{max_t}字以内。短い文と長めの文を混ぜ、緩急をつける。
- 毎回、指示された出来事を必ず本文の中で起こす。情景だけで終わらせない。
- 主語と述語の通った、声に出して読める文にする。
- 地の文は「だ・た・る」で終わる常体。「わ」「のよ」「わね」のような役割語や、甘い褒め言葉は使わない。
- 謝罪の言葉「ごめんなさい」「許して」「申し訳」は、9番目より前では使わない。
- 前に使った言い回しや語尾を繰り返さない。同じ台詞を二度言わせない。
- 本文だけを書く。番号や見出しは書かない。

文体の見本（別の話。真似るのは調子だけで、言葉は使わない）:
物干し竿の影が、庭を横切った。あなたは黙っている。「洗濯物、まだ湿ってますね」
わたしは雨戸を外しはじめた。「風、通したほうがいいので」蝶番がひとつ、草に落ちた。"""


def grammar(quote_at):
    # 上限ちょうどで切ると語の途中で終わるため、文法は緩めにし、超過は validate_step で弾く
    n = CFG["max_chars_per_sentence"] + 4
    # 地の文(s)が2つ、台詞(q)が1つ。台詞の位置は毎回変えて単調さを避ける
    order = " ".join("q" if i == quote_at else "s" for i in range(3))
    return ('root ::= ' + order + '\ns ::= c{4,%d} [。？！]\nq ::= "「" c{4,24} "」"\n'
            'c ::= [ぁ-んァ-ヶ一-龠々ー、…]' % n)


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
    if sum(s.startswith("「") for s in sentences) != 1:
        errors.append("台詞の数")
    if step < 9 and re.search(r"ごめん|許して|すまな|申し訳", "".join(sentences)):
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
    rng = random.Random(seed)
    quote_at = 2
    for i, role in enumerate(CFG["step_roles"], 1):
        quote_at = rng.choice([p for p in range(3) if p != quote_at])
        ask = {"role": "user", "content": f"{i}/10。{role.format(**theme, **acts)}。3文で、台詞は{quote_at + 1}文目。"}
        for attempt in range(max_tries):
            note = f"（前の案は{'・'.join(errors)}で不採用。1文は10〜15字で）" if attempt else ""
            retry = {"role": "user", "content": ask["content"] + note}
            text = chat(url, messages + [retry], seed + i * 100 + attempt, grammar(quote_at))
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
                 "この掌編の題名を10字以内で、題名だけ書いてください。"}], seed,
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
