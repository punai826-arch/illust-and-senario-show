"""指定モデルの未作成イラストを1回分（settings.json の images_per_run 枚まで）つくり、シナリオJSONに記録する。

順番は「まだ1枚目がそろっていないシナリオの1枚目テイク(a)」、「似た絵の描き直し」、「別テイク(b)」「表紙」。
日付でなく不足分を見て決めるので、実行が抜けた日があっても次の回で続きから進む。
"""
import argparse
import colorsys
import json
import os
import pathlib
import random
import subprocess
import tempfile
import time

from PIL import Image, ImageChops, ImageDraw

import faces
from characters import PARTS, make_character, outfits_for
from dreamshaper import Dreamshaper

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/settings.json").read_text("utf-8"))
IMG = json.loads((ROOT / "config/image_prompts.json").read_text("utf-8"))
POSES = json.loads((ROOT / "config/poses.json").read_text("utf-8"))
CLOSEUPS = json.loads((ROOT / "config/closeups.json").read_text("utf-8"))
FIRST = "01-a"  # 作品の1枚目
MODELS = pathlib.Path(os.environ.get("MODELS_DIR", ROOT / "models"))


def slots(sc):
    """作品の場面数（6場面。以前の作品は10場面）に合わせた、絵の置き場所。"""
    n = len(sc["steps"])
    first = [f"{i:02d}-a" for i in range(1, n + 1)]
    second = [f"{i:02d}-b" for i in range(1, n + 1)]
    return first, second + ["cover"]


def next_jobs(model, count, placeholder=False):
    paths = [p for p in sorted((ROOT / "data/scenarios").glob("*.json"))
             if json.loads(p.read_text("utf-8"))["image_model"] == model]
    missing, redraw = ([], []), []
    for p in paths:
        sc = json.loads(p.read_text("utf-8"))
        done = sc["images"]
        for group in range(2):
            # 仮の絵は未作成とみなし、本番の生成で置き換える
            missing[group].extend((p, s) for s in slots(sc)[group]
                                  if s not in done or (done[s]["placeholder"] and not placeholder))
        if not placeholder:
            redraw += [(p, s) for s in similar_slots(sc)]
    return (missing[0] + redraw + missing[1])[:count]


def skipped_poses(sc, slot):
    """そのモデルと場面で使わないポーズ。受諾の場面では、寝転ぶ、うつ伏せ、深く伏せるポーズを使わない。"""
    step = "1" if slot == "cover" else str(int(slot[:2]))
    return IMG["models"][sc["image_model"]].get("skip_poses", []) + IMG.get("step_skip_poses", {}).get(step, [])


def similar_slots(sc):
    """前の場面の絵とポーズや構図が重なる絵と、使わないことにしたポーズの絵。描き直しは1枚につき1回だけ。"""
    kept, poses, out = [], set(), []
    first, second = slots(sc)
    for slot in first + second:
        v = sc["images"].get(slot)
        if not v or v["placeholder"]:
            continue
        mine = outline(Image.open(ROOT / "site" / v["file"]))
        if not v.get("redrawn") and (v["pose_id"] in poses or v["pose_id"] in skipped_poses(sc, slot)
                                     or nearest(mine, kept) > IMG["max_similarity"]):
            out.append(slot)
            continue
        kept.append(mine)
        poses.add(v["pose_id"])
    return out


def clear_images(sc):
    for v in sc["images"].values():
        (ROOT / "site" / v["file"]).unlink(missing_ok=True)
    sc["images"] = {}


def change_people(model):
    """いまの設定に無い人物（以前の男性）の作品は、台詞の一人称だけを替え、新しい人物で最初から描き直す。"""
    for p in sorted((ROOT / "data/scenarios").glob("*.json")):
        sc = json.loads(p.read_text("utf-8"))
        old = sc["character"]
        if sc["image_model"] != model or any(old["appearance_tags"].startswith(x["tag"]) for x in PARTS["person"]):
            continue
        new = sc["character"] = make_character(random.Random(sc["seed"]), model)
        for step in sc["steps"]:
            step["sentences"] = [t.replace(old["pronoun"], new["pronoun"]) for t in step["sentences"]]
        clear_images(sc)
        p.write_text(json.dumps(sc, ensure_ascii=False, indent=2) + "\n", "utf-8")
        print(f"{sc['id']}: 人物を「{old['name']}」から「{new['name']}」に替えて描き直します", flush=True)


def change_outfits(model):
    """描けない服の人物は、服を替えて最初から描き直す。公開中の作品は、全場面の絵がそろうまで公開から外れる。"""
    avoid = IMG["models"][model].get("avoid_outfits", [])
    for p in sorted((ROOT / "data/scenarios").glob("*.json")):
        sc = json.loads(p.read_text("utf-8"))
        look = sc["character"]["appearance_tags"]
        if sc["image_model"] != model or not any(a in look for a in avoid):
            continue
        person = next(x for x in PARTS["person"] if look.startswith(x["tag"]))
        old = next((o for o in person["outfits"] if o in look), None)
        if not old:
            continue
        new = random.Random(sc["seed"]).choice(outfits_for(person, model))
        sc["character"]["appearance_tags"] = look.replace(old, new)
        clear_images(sc)
        p.write_text(json.dumps(sc, ensure_ascii=False, indent=2) + "\n", "utf-8")
        print(f"{sc['id']}: 服を「{old}」から「{new}」に替えて描き直します", flush=True)


def keeps_old_style(sc):
    """前の画風で描き始めた作品は、途中で画風や人物が変わらないように、最後まで前の描き方で描く。"""
    old = IMG["models"][sc["image_model"]].get("old_prefix")
    return bool(old and sc["images"].get(FIRST, {}).get("prompt", "").startswith(old))


def style_of(sc, pose_id):
    """画風の指定を、文の先頭に置く分と末尾に置く分で返す。Animaは座りポーズだけ別の画風にする。"""
    m = IMG["models"][sc["image_model"]]
    special = m.get("pose_style")
    if special and pose_id in special["poses"]:
        return special["prefix"], ""
    if keeps_old_style(sc):
        return m["old_prefix"], ""
    return m["prefix"], m.get("suffix", "")


def closeup_of(sc, slot):
    """無言の最終場面で、頼まれた部位だけを写す接写の指定。一覧に無い題材ではNone（これまでの背中の絵を使う）。"""
    n = len(sc["steps"])
    return CLOSEUPS.get(sc["theme"].get("item")) if slot in (f"{n:02d}-a", f"{n:02d}-b") and not sc["steps"][-1]["sentences"] else None


def closeup_prompt(sc, slot, c):
    m = IMG["models"][sc["image_model"]]
    look = sc["character"]["appearance_tags"]
    for plain, grown in m.get("look_words", {}).items():
        look = look.replace(plain, grown)
    if c.get("macro") and c.get("face"):
        # 服や髪飾りの言葉があると上半身まで描くので、髪と瞳だけを伝える
        look = ", ".join(t for t in look.split(", ") if t in ("solo", "adult woman", "mature woman", "27 years old")
                         or t.endswith(" eyes") or "hair" in t and "hairpin" not in t or "bob" in t or "ponytail" in t)
    if not c.get("face"):
        # 髪や瞳の言葉があると顔まで描くので、服だけを伝える
        outfit = next((o for p in PARTS["person"] for o in [p["role_outfit"], *p["outfits"]] if o in look), "")
        look = ", ".join(t for t in ("solo, adult woman", outfit.replace(", white frilled headband", "")) if t)
    other = slot.endswith("-b")
    framing = (f"macro shot, super extreme close-up of {c['part']}, {c['part']} filling the entire frame, very tight crop, cut off by the edges of the picture"
               if c.get("macro") else f"extreme close-up of {c['part']}, detail shot, cropped tightly, only this part in frame")
    parts = [m["prefix"], framing,
             "slightly angled view" if other else "straight view", c["detail"], look, *([] if c.get("macro") and c.get("face") else ["fully clothed"])]
    if not c.get("face"):
        parts.append("face out of frame")
    # 番号は、同じポーズの絵を避ける判定に使う。ふつうのポーズ（poses.json）とは重ねない
    return ", ".join([*parts, m["background"], *filter(None, [m.get("suffix")])]), 102 if other else 101, ""


def build_prompt(sc, slot, rng, tried=()):
    """絵の指示文、ポーズの番号、頭だけを描き直すときの指示文（描き直さないモデルでは空）を返す。"""
    if c := closeup_of(sc, slot):
        return closeup_prompt(sc, slot, c)
    m = IMG["models"][sc["image_model"]]
    step = 1 if slot == "cover" else int(slot[:2])
    phase = sc["steps"][step - 1]["phase"]
    used = {v["pose_id"] for v in sc["images"].values() if not v["placeholder"]} | set(tried)
    role = sc["character"].get("role")
    role_prompt = IMG.get("character_roles", {}).get(role, {})
    # Dreamshaperは寝転ぶポーズだと布の背景まで描き、人物だけを切り抜けないので外す
    usable = [p for p in POSES if p["id"] not in skipped_poses(sc, slot)]
    preferred = role_prompt.get("poses", [])
    preferred_id = preferred[step - 1] if step <= len(preferred) else None
    pose = next((p for p in usable if p["id"] == preferred_id and p["id"] not in used), None)
    if pose is None:
        pose = rng.choice([p for p in usable if p["id"] not in used] or usable)
    look = sc["character"]["appearance_tags"]
    if not keeps_old_style(sc):
        for plain, grown in m.get("look_words", {}).items():
            look = look.replace(plain, grown)
    mood = pose.get("mood") or rng.choice(IMG["phases"][phase])
    head, tail = style_of(sc, pose["id"])
    camera = role_prompt.get("camera", m["camera"])
    if m.get("pose_first"):
        # 画風を長く先頭に書くとポーズが効かなくなるので、画風の大半は末尾に置く
        # 外見を先にすると、シード固定ではほぼ同じ姿勢になる
        # 「on floor」と書くと板の床まで描くので外す
        parts = [head, m["background"], camera, pose["framing"],
                 pose["pose"].replace(" on floor", ""), look, mood]
    else:
        pose_text = pose["pose"].replace("looking up at viewer", "looking toward camera").replace(
            "looking up", "looking toward camera")
        parts = [head, camera, look, pose_text, pose["framing"], mood, m["background"]]
    # 手がふさがるポーズと矛盾しないよう、小物は表紙だけに持たせる
    if slot == "cover" and sc["theme"].get("item_tags"):
        parts.insert(4, sc["theme"]["item_tags"])
    if tail:
        parts.append(tail)
    face = ""
    # 手が顔にかかるポーズは、描き直すと手が崩れるので外す
    if "face_redraw" in m and pose["id"] not in m["face_redraw"]["skip_poses"] and not keeps_old_style(sc):
        face = ", ".join([head, "portrait, face close-up", look, "detailed eyes", mood, tail])
    return ", ".join(parts), pose["id"], face


class Anima:
    """anima-cpu（CPU向けのsd-cli）で描く。手本を渡すと、SnapRefが人物の顔、髪、服を引き継ぐ。"""
    def __init__(self, m):
        self.m, self.home = m, MODELS.resolve() / "anima"
        self.tmp = pathlib.Path(tempfile.mkdtemp())

    def __call__(self, prompt, seed, ref=None, face_prompt=""):
        out = self.tmp / "out.png"
        out.unlink(missing_ok=True)
        cmd = [str(self.home / "bin-lowmem/sd-cli"), "--diffusion-model", "anima-q4.gguf", "--llm", "qwen3-q4.gguf",
               "--vae", "vae.safetensors", "--taesd", "taew.safetensors", "--mmap", "--attn-type", "flash",
               "--cfg-scale", "1", "--sampling-method", "euler", "--scheduler", "beta",
               "--steps", str(self.m["steps"]), "-W", str(self.m["width"]), "-H", str(self.m["height"]),
               "-s", str(seed), "-p", prompt, "-o", str(out)]
        if ref:
            Image.open(ref).convert("RGB").save(self.tmp / "ref.png")
            cmd += ["-r", str(self.tmp / "ref.png"), "--snapref", "snapref_v3.safetensors"]
        # 同じ手本の2枚目からは、読み取った結果を使い回して短くする
        subprocess.run(cmd, cwd=self.home, env={**os.environ, "SD_SNAPREF_CACHE": str(self.tmp)}, check=True)
        return Image.open(out).convert("RGB")


class Placeholder:
    """重みなしで画面と工程を確かめるための仮の絵（上から見た人型）。"""
    def __init__(self, m):
        self.m = m

    def __call__(self, prompt, seed, ref=None, face_prompt=""):
        r = random.Random(seed)
        hue = (sum(map(ord, prompt.split("solo, ")[1][:24])) % 100) / 100
        body = tuple(int(c * 255) for c in colorsys.hls_to_rgb(hue, .62, .35))
        im = Image.new("RGB", (768, 768), "white")
        d = ImageDraw.Draw(im)
        x, y = 384 + r.randint(-40, 40), 330 + r.randint(-30, 30)
        for s in (-1, 1):
            d.line([(x + s * 80, y + 90), (x + s * r.randint(130, 230), y + r.randint(-90, 230))], fill=(240, 212, 192), width=38)
            d.line([(x + s * 35, y + 200), (x + s * r.randint(40, 90), y + 340)], fill=(90, 90, 105), width=42)
        d.ellipse([x - 120, y + 20, x + 120, y + 250], fill=body)
        d.ellipse([x - 105, y - 125, x + 105, y + 85], fill=(62, 54, 60))
        d.pieslice([x - 82, y - 60, x + 82, y + 84], 0, 180, fill=(246, 222, 204))
        for s in (-1, 1):
            d.ellipse([x + s * 36 - 8, y + 22, x + s * 36 + 8, y + 40], fill=(50, 50, 60))
        return im


def clean_alpha(cut):
    """人物の周りに残る薄い影と、離れた切れ端を消す。"""
    import numpy as np
    from scipy import ndimage
    a = np.asarray(cut.getchannel("A")).astype(np.float32)
    a = np.clip((a - 100) * 255 / 110, 0, 255).astype(np.uint8)
    labels, n = ndimage.label(a > 0)
    if n > 1:
        sizes = np.bincount(labels.ravel())[1:]
        small = 1 + np.flatnonzero(sizes < sizes.max() * 0.03)
        a[np.isin(labels, small)] = 0
    cut.putalpha(Image.fromarray(a))
    return cut


def on_pale_background(im, color):
    """人物だけを切り抜いて淡い単色に載せる。背景の条件を生成の当たり外れに任せない。"""
    from rembg import new_session, remove
    on_pale_background.session = getattr(on_pale_background, "session", None) or new_session("isnet-anime")
    cut = clean_alpha(remove(im, session=on_pale_background.session))
    # 床や影の残りを減らすため、淡い色に載せた絵をもう一度切り抜き、2回とも人物とされた所だけを残す
    first = Image.new("RGBA", im.size, color)
    first.alpha_composite(cut)
    again = clean_alpha(remove(first.convert("RGB"), session=on_pale_background.session))
    cut.putalpha(ImageChops.darker(cut.getchannel("A"), again.getchannel("A")))
    alpha = cut.getchannel("A")

    def filled(box, level=128):
        part = alpha.crop(box)
        return sum(part.histogram()[level:]) / (part.width * part.height)

    # 小さすぎる・大きすぎるもの、左右の端まで背景が残ったものは失敗とみなす
    sides = min(filled((0, 0, 8, im.height), 16), filled((im.width - 8, 0, im.width, im.height), 16))
    if not 0.08 <= filled((0, 0, im.width, im.height)) <= 0.92 or sides > 0.25:
        return None
    bg = Image.new("RGBA", im.size, color)
    bg.alpha_composite(cut)
    return bg.convert("RGB")


def outline(im):
    """構図を比べるための、粗い白黒の見取り図。"""
    import numpy as np
    a = np.asarray(im.convert("L").resize((24, 24)), dtype=np.float32)
    a = a - a.mean()
    return a / max(float(np.sqrt((a * a).sum())), 1e-6)


def nearest(mine, others):
    """最も似ている絵との近さ。1に近いほど似ている。"""
    return max((float((mine * o).sum()) for o in others), default=0.0)


def reference(sc, slot):
    """人物の見た目を揃えるための手本。作品の1枚目を、2枚目以降の絵で使う。"""
    first = sc["images"].get(FIRST)
    if slot == FIRST or not first or first["placeholder"]:
        return None
    return ROOT / "site" / first["file"]


def person(im):
    """人物を比べるための特徴。瞳と顔を重く見るため頭だけで比べ、顔が隠れた絵は全体で比べる。"""
    head = faces.head(im)
    return faces.feature(im), faces.feature(head) if head else None


def person_gap(a, b):
    i = 1 if a[1] is not None and b[1] is not None else 0
    return faces.difference(a[i], b[i])


def draw_distinct(backend, sc, slot, rng, color, can_retry):
    """1枚目と同じ人物に見え、同じ作品のどの絵とも構図が似ていない絵を描く。

    だめなら別のポーズで描き直す。全部だめなら、人物のずれが少ないものを先に、次に構図が似ていないものを選ぶ。"""
    others = [outline(Image.open(ROOT / "site" / v["file"])) for k, v in sc["images"].items()
              if k != slot and not v["placeholder"]]
    best, tried, m = None, [], IMG["models"][sc["image_model"]]
    ref = reference(sc, slot)
    closeup = closeup_of(sc, slot)
    # 接写は顔が写らないか一部だけなので、1枚目と同じ人物かは比べない
    first = person(Image.open(ref)) if ref and not closeup else None
    if closeup and sc["image_model"] == "dreamshaper":
        ref = None  # 顔を手本に渡すと、接写でも顔を描く
    for attempt in range(m["max_tries"]):
        if attempt and not can_retry():
            break
        prompt, pose_id, face_prompt = build_prompt(sc, slot, rng, tried)
        tried.append(pose_id)
        # 顔立ちを寄せるため、シードはなるべく固定する。ポーズを替えるだけで足りないときにずらす
        seed = sc["character"]["image_seed"] + max(0, attempt - m["max_tries"] // 2)
        if closeup:  # ポーズが変わらないので、シードを毎回変える
            seed = sc["character"]["image_seed"] + attempt
        raw = backend(prompt, seed, ref, face_prompt)
        im = on_pale_background(raw, color)
        if im is None and closeup:
            im = raw  # 画面いっぱいの接写は切り抜けないことがある。元の無地の背景のまま使う
        if im is None:
            continue
        if slot == FIRST and faces.find(im) is None:
            # 1枚目は2枚目以降の手本になるので、顔がはっきり見えるものだけを使う
            print(f"{sc['id']} {slot}: ポーズ{pose_id}は顔が見つからないので描き直します", flush=True)
            continue
        near = nearest(outline(im), others)
        gap = person_gap(first, person(im)) if first else 0.0
        rank = (max(gap, IMG["max_person_gap"]), near)
        if best is None or rank < best[0]:
            best = (rank, near, gap, im, prompt, pose_id, seed)
        if gap <= IMG["max_person_gap"] and near <= IMG["max_similarity"]:
            break
        print(f"{sc['id']} {slot}: ポーズ{pose_id}は描き直します（他の絵との近さ{near:.2f}、人物のずれ{gap:.3f}）", flush=True)
    return best and best[1:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["anima", "dreamshaper"], required=True)
    ap.add_argument("--count", type=lambda s: int(float(s)), default=CFG["images_per_run"])
    ap.add_argument("--placeholder", action="store_true")
    a = ap.parse_args()
    if not a.placeholder:
        change_people(a.model)
        change_outfits(a.model)
    jobs = next_jobs(a.model, a.count, a.placeholder)
    if not jobs:
        print("作るイラストはありません")
        return
    backend = (Placeholder if a.placeholder else
               {"anima": Anima, "dreamshaper": Dreamshaper}[a.model])(IMG["models"][a.model])
    made, began = 0, time.time()
    for path, slot in jobs:
        started = time.time()
        sc = json.loads(path.read_text("utf-8"))
        rng = random.SystemRandom()
        if not a.placeholder and slot != FIRST and not reference(sc, slot):
            print(f"{sc['id']} {slot}: 手本になる1枚目がまだ無いので、次の回に回します", flush=True)
            continue
        color = CFG["background_colors"][sc["seed"] % len(CFG["background_colors"])]
        redrawing = slot in sc["images"] and not sc["images"][slot]["placeholder"]
        if a.placeholder:
            prompt, pose_id, _ = build_prompt(sc, slot, rng)
            seed, near, gap = sc["character"]["image_seed"], 0.0, 0.0
            im = backend(prompt, seed)
            ImageDraw.floodfill(im, (0, 0), tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)))
        else:
            # 描き直しで時間切れにならないよう、始めてから一定時間を過ぎたら描き直さない
            best = draw_distinct(backend, sc, slot, rng, color,
                                 lambda: time.time() - began < IMG["retry_until_minutes"] * 60)
            if best is None:
                # 次の回に別のポーズでやり直す。できあがった他の絵は無駄にしない
                print(f"{sc['id']} {slot}: 使える絵になりませんでした。次の回に回します", flush=True)
                continue
            near, gap, im, prompt, pose_id, seed = best
        rel = f"images/{sc['id']}/{slot}.webp"
        out = ROOT / "site" / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, quality=82)
        sc["images"][slot] = {"file": rel, "pose_id": pose_id, "seed": seed, "prompt": prompt,
                              "placeholder": a.placeholder}
        if redrawing:
            sc["images"][slot]["redrawn"] = True
        path.write_text(json.dumps(sc, ensure_ascii=False, indent=2) + "\n", "utf-8")
        made += 1
        print(sc["id"], slot, f"ポーズ{pose_id}", f"類似{near:.2f}", f"人物のずれ{gap:.3f}", f"{out.stat().st_size // 1024}KB", f"{time.time() - started:.0f}秒", flush=True)
    if not made:
        raise SystemExit("1枚も作れませんでした")


if __name__ == "__main__":
    main()
