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


def draw(name, prompt, seed, ref=None):
    t = time.time()
    im = backend(prompt, seed, ref)
    print(f"RESULT {name} {time.time() - t:.0f}秒 | {prompt}", flush=True)
    emit(name + "-raw", im)
    for kind, f in (("one", g.on_pale_background), ("two", twice)):
        cut = f(im, "#F6EFE6")
        emit(f"{name}-{kind}", cut) if cut else print(f"NOCUT {name}-{kind}", flush=True)
    return g.on_pale_background(im, "#F6EFE6")


if MODEL == "anima":
    sc = scenario("20261228-anima")
    ref = ROOT / "site" / sc["images"]["01-a"]["file"]
    sc["images"] = {}
    for slot, pose in (("07-a", 12), ("08-a", 11), ("09-a", 16), ("09-a", 4)):
        draw(f"anima-{pose}", with_pose(sc, slot, pose), sc["character"]["image_seed"], ref)
else:
    for who, sid in (("man", "20261231-dreamshaper"), ("woman", "20261224-dreamshaper")):
        sc = scenario(sid)
        sc["images"] = {}
        seed, ref = sc["character"]["image_seed"], None
        for slot, pose in (("01-a", 4), ("03-a", 12), ("05-a", 26), ("09-a", 9)):
            prompt = with_pose(sc, slot, pose)
            print("TOKENS", who, pose, len(backend.pipe.tokenizer(prompt, truncation=False).input_ids), flush=True)
            cut = draw(f"{who}-{pose}", prompt, seed, ref)
            if ref is None and cut and g.face_of(cut):
                ref = pathlib.Path("/tmp") / f"{who}.png"
                cut.save(ref)
                print("REF", who, pose, flush=True)
