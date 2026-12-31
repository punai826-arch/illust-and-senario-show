"""瞳と顔を揃える方法の試運転（一時的なもの）。結果の絵はログに文字として出す。"""
import base64, io, json, pathlib, random, subprocess, sys, time
from PIL import Image
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import faces  # noqa: E402
import generate_images as g  # noqa: E402

what = sys.argv[1]
T0 = time.time()


def emit(name, im, ref=None, sec=0):
    f = faces.find(im)
    d = [round(faces.difference(faces.feature(a), faces.feature(b)), 3) for a, b in
         ([(ref[0], im)] + ([(ref[1], faces.crop(im, f))] if f and ref[1] else []))] if ref else []
    print("RESULT", json.dumps({"name": name, "face": f, "diff": d, "sec": round(sec)}), flush=True)
    buf = io.BytesIO()
    im.convert("RGB").resize((512, 512), Image.LANCZOS).save(buf, "WEBP", quality=80)
    s = base64.b64encode(buf.getvalue()).decode()
    for i in range(0, len(s), 4000):
        print(f"IMG {name} {s[i:i + 4000]}")
    sys.stdout.flush()
    return f


def prompt(sc, slot, pose):
    return g.build_prompt(sc, slot, random.Random(int(slot[:2])), [p["id"] for p in g.POSES if p["id"] != pose])[0]


def timed(fn, *a, **k):
    t = time.time()
    return fn(*a, **k), time.time() - t


ADULT = {"adult woman": "mature woman, 27 years old, slender face, sharp jawline",
         "adult man": "mature man, 27 years old, slender face, sharp jawline"}

if what == "anima":
    # まず、いまある絵で「同じ人物か」の数値が役に立つかを見る
    feats = {}
    for w in ("20261223-anima", "20261228-anima", "20261223-dreamshaper", "20261224-dreamshaper"):
        for p in sorted((ROOT / "site/images" / w).glob("*.webp")):
            im = Image.open(p).convert("RGB")
            f = faces.find(im)
            feats[w, p.stem] = (faces.feature(im), faces.feature(faces.crop(im, f)) if f else None, f)
    for (w, s), v in feats.items():
        row = []
        for w2 in sorted({k[0] for k in feats}):
            r = feats[w2, "01-a"]
            row.append([round(faces.difference(r[0], v[0]), 3),
                        round(faces.difference(r[1], v[1]), 3) if r[1] is not None and v[1] is not None else None])
        print("NOW", w, s, json.dumps(v[2]), json.dumps(row), flush=True)
    sc = json.loads((ROOT / "data/scenarios/20261228-anima.json").read_text("utf-8"))
    first = ROOT / "site" / sc["images"]["01-a"]["file"]
    ref = Image.open(first).convert("RGB")
    rf = faces.find(ref)
    rhead = faces.crop(ref, rf)
    rhead.save("/tmp/head.png")
    b = g.Anima(g.IMG["models"]["anima"])
    run = subprocess.run
    extra = []
    subprocess.run = lambda cmd, **k: run(cmd + extra, capture_output=True, **k)
    seed = sc["character"]["image_seed"]
    for slot, pose in (("02-a", 7), ("05-a", 9), ("08-a", 14)):
        p = prompt(sc, slot, pose)
        for name, extra in (("s1.0", []), ("s1.5", ["--snapref-strength", "1.5"])):
            im, sec = timed(b, p, seed, first)
            f = emit(f"anima-{pose}-{name}", im, (ref, rhead), sec)
            if f and name == "s1.0":
                faces.crop(im, f).save("/tmp/in.png")
                look = sc["character"]["appearance_tags"]
                fp = ", ".join([g.IMG["models"]["anima"]["prefix"], "portrait, face close-up, detailed eyes", look, "simple background"])
                for st in ("0.35", "0.55"):
                    extra = ["-i", "/tmp/in.png", "--strength", st, "-W", "512", "-H", "512"]
                    try:
                        face, sec = timed(b, fp, seed, "/tmp/head.png")
                        emit(f"anima-{pose}-face{st}", faces.paste(im, f, face), (ref, rhead), sec)
                    except subprocess.CalledProcessError as e:
                        print("FAILED", st, e.returncode, e.stderr[-600:], e.stdout[-600:], flush=True)
else:
    import torch
    from diffusers import LatentConsistencyModelImg2ImgPipeline
    import dreamshaper
    m = dict(g.IMG["models"]["dreamshaper"])
    b = g.Dreamshaper(m)
    i2i = LatentConsistencyModelImg2ImgPipeline(**b.pipe.components, requires_safety_checker=False)
    now = {}
    dreamshaper.face_of = lambda im: now["head"]  # 新しい検出器で切り出した頭を渡す
    base = json.loads((ROOT / f"data/scenarios/{what}.json").read_text("utf-8"))
    base["images"] = {}
    seed = base["character"]["image_seed"]

    def redraw(im, f, look, mood, strength, scale):
        b.pipe.set_ip_adapter_scale(scale)
        p = ", ".join([m["prefix"], "portrait, face close-up", look, "detailed eyes", mood, m["suffix"]])
        face = i2i(prompt_embeds=dreamshaper.encode(b.pipe, p), ip_adapter_image=now["head"], image=faces.crop(im, f),
                   num_inference_steps=4, strength=strength, generator=torch.Generator().manual_seed(seed)).images[0]
        return faces.paste(im, f, face)

    for kind in ("now", "adult"):
        sc = json.loads(json.dumps(base))
        look = sc["character"]["appearance_tags"]
        if kind == "adult":
            for a, z in ADULT.items():
                look = look.replace(a, z)
            sc["character"]["appearance_tags"] = look
        for pose in (3, 1, 5, 9, 7):
            ref, sec = timed(b, prompt(sc, "01-a", pose), seed)
            f = emit(f"{what}-{kind}-ref{pose}", ref, None, sec)
            if f and f[2] > .6 and f[1] == 0:
                break
        now["head"] = faces.crop(ref, f)
        r = (ref, now["head"])
        for slot, pose in (("02-a", 2), ("05-a", 14), ("08-a", 18), ("10-a", 7)):
            p = prompt(sc, slot, pose)
            mood = p.split(look + ", ")[1].split(", " + m["suffix"])[0]
            ways = [("face.15", .15)]
            if kind == "adult":
                ways.append(("up.6", {"up": {"block_2": .6, "block_3": .6}}))
            for name, scale in ways:
                m["ref_strength"] = scale
                im, sec = timed(b, p, seed, ROOT / "site/images/20261224-dreamshaper/01-a.webp")
                f = emit(f"{what}-{kind}-{pose}-{name}", im, r, sec)
                if f and kind == "adult":
                    for st, sl in ((.4, .5), (.6, .7)) if name == "face.15" else ((.4, .5),):
                        im2, sec = timed(redraw, im, f, look, mood, st, sl)
                        emit(f"{what}-{kind}-{pose}-{name}-re{st}", im2, r, sec)
print(f"TOTAL {time.time() - T0:.0f}秒")
