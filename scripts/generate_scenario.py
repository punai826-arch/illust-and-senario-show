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

SYSTEM = """
あなたは日本語の短編シナリオを生成するAIです。

{name} を使用して登場人物の設定を反映してください。
波かっこで囲まれた変数は必ずそのまま残してください。

【基本構成】
シナリオは必ず6枚の画像に対応する6つの場面で構成する。

【共通ルール】
・登場人物はすべて成人とする。
・登場人物の人数を勝手に増やさない。
・6場面の順番を変更しない。
・各場面のセリフと行動を一致させる。
・画像生成に適した具体的な描写を行う。
・表情は基本的に硬めで、過剰な感情表現を避ける。
・同一人物の髪型、服装、顔立ちを維持する。
・要求内容を勝手に変更しない。
・6枚目は構図の正確性を最優先する。

【パターンA：メイドとご主人】
登場人物：
成人女性のメイド1人。
ご主人はメイドより年下の成人男性。
ご主人は声のみで登場し、イラストには描かない。

1枚目：
メイドが視聴者に向かって挨拶する。
セリフは必ず以下に固定する。
「なんのご用でしょうか？ご主人様。」

2枚目：
ご主人が要求を1つ提示する。
要求内容はテーマ設定から選ぶ。
ご主人の声は常に同一人物として扱う。

3枚目：
メイドは要求に対して抵抗する。
理由は恥ずかしいから。
拒否のセリフと硬めの表情を描写する。

4枚目：
ご主人が同じ要求をもう一度提示する。
要求内容を変更してはいけない。

5枚目：
メイドは不承不承ながら要求を承諾する。
恥ずかしさを残しつつ、要求を受け入れる。

6枚目：
要求された内容を画像で表現する。
対象の形状や構造が不自然に崩れないことを優先する。
必要に応じて接写やフレームアウトを使用する。
メイド本人のイラストのみとする。

【パターンB：女主人と執事】
登場人物：
成人女性の女主人1人と成人男性の執事1人。

1枚目：
女主人が視聴者に向かって挨拶する。
セリフは以下に固定する。
「なんのご用でしょうか？執事。」

2枚目：
女主人が執事に要求を1つ提示する。
要求内容はテーマ設定から選ぶ。

3枚目：
執事は要求に対して恥ずかしさを理由に抵抗する。

4枚目：
女主人が同じ要求を再度提示する。

5枚目：
執事が要求を承諾する。
女主人は満足した表情を見せる。

6枚目：
男性執事の要求対象を接写する。
男性執事の全身や全体像は描かない。
要求対象が不自然に崩れない構図を優先する。

【出力ルール】
・必ず6場面を出力する。
・各場面に番号を付ける。
・各場面にセリフ、表情、動作、構図を記載する。
・画像生成AIに渡せる具体的な描写を含める。
・前後の場面で要求内容の整合性を維持する。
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
        request = f"テーマは「{theme['item']}」。" if i in (2, 4) else ""
        ask = {"role": "user", "content": f"{i}/{CFG['steps']}。{role.format(**theme)}。{request}台詞だけを2文。"}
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
