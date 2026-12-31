"""案1の画風を、本番の描き方で確かめる（一時的なもの）。絵はログに文字として出す。"""
import base64
import io
import json
import pathlib
import random
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import generate_images as g  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402

MODEL = sys.argv[1]
M = g.IMG["models"][MODEL]


def emit(name, im):
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=88)
    s = base64.b64encode(buf.getvalue()).decode()
    for i in range(0, len(s), 4000):
        print(f"IMG {name} {s[i:i + 4000]}")
    print(f"END {name}", flush=True)


def twice(im, color):
    """切り抜いた絵をもう一度切り抜き、両方で人物とされた所だけを残す。"""
    from rembg import remove
    one = g.on_pale_background(im, color)
    if one is None:
        return None
    s = g.on_pale_background.session
    a = g.clean_alpha(remove(im, session=s)).getchannel("A")
    b = g.clean_alpha(remove(one, session=s)).getchannel("A")
    out = Image.new("RGBA", im.size, color)
    cut = im.convert("RGBA")
    cut.putalpha(ImageChops.darker(a, b))
    out.alpha_composite(cut)
    return out.convert("RGB")


def scenario(sid):
    return json.loads((ROOT / f"data/scenarios/{sid}.json").read_text("utf-8"))


def with_pose(sc, slot, pose_id):
    others = [p["id"] for p in g.POSES if p["id"] != pose_id]
    return g.build_prompt(sc, slot, random.Random(1), others)[0]


backend = {"anima": g.Anima, "dreamshaper": g.Dreamshaper}[MODEL](M)


SUFFIX = M["suffix"]
for who, sid in (("man", "20261231-dreamshaper"), ("woman", "20261224-dreamshaper")):
    for kind, strength in (("tail40", 0.4), ("tail25", 0.25), ("old", 0.4)):
        M["ref_strength"] = strength
        sc = scenario(sid)
        sc["images"] = {}
        seed, ref, seen = sc["character"]["image_seed"], None, []
        for slot, pose in (("01-a", 4), ("03-a", 12), ("05-a", 26), ("09-a", 20), ("07-a", 7)):
            prompt = with_pose(sc, slot, pose)
            if kind == "old":
                prompt = prompt.replace(M["prefix"], M["old_prefix"], 1).replace(", " + SUFFIX, "")
            im = backend(prompt, seed, ref)
            name = f"{who}-{kind}-{pose}"
            emit(name + "-raw", im)
            one, two = g.on_pale_background(im, "#F6EFE6"), twice(im, "#F6EFE6")
            if one is None:
                print("NOCUT", name, flush=True)
                continue
            emit(name + "-one", one)
            emit(name + "-two", two)
            face = g.face_of(one) is not None
            print(f"RESULT {name} 似方{g.nearest(g.outline(one), seen):.2f} 顔{face} {prompt}", flush=True)
            seen.append(g.outline(one))
            if ref is None and face:
                ref = pathlib.Path("/tmp") / f"{name}.png"
                one.save(ref)
