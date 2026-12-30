"""画風の指定だけを替え、同じ人物・ポーズ・シードで描き比べる（一時的なもの）。絵はログに文字として出す。"""
import base64
import io
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import generate_images as g  # noqa: E402

MODEL = sys.argv[1]
M = g.IMG["models"][MODEL]
SEED = 1233718458
LOOK = "1girl, solo, adult woman, chestnut hair, medium wavy hair, grey eyes, white collared dress"
QUALITY = "" if MODEL == "dreamshaper" else "masterpiece, best quality, score_7, safe, "
STYLES = {
    "now": M["prefix"],
    "plan": QUALITY + "painterly anime illustration, thin sketchy lineart, visible brush strokes, muted earthy colors, warm side lighting",
    "short": QUALITY + "storybook illustration, thin ink lineart, gouache painting, muted brown tones, warm rim light",
}
MOODS = {4: "regretful, downcast eyes, frown", 9: "dejected, sad, downcast eyes", 12: "guilty, teary eyes"}
POSES = {p["id"]: p for p in g.POSES}
ROOM = "indoors, old room, warm sunlight from window"


def prompt(style, pose, background):
    p = POSES[pose]
    if M.get("pose_first"):
        parts = [STYLES[style], background, M["camera"], p["framing"], p["pose"].replace(" on floor", ""), LOOK, MOODS[pose]]
    else:
        parts = [STYLES[style], M["camera"], LOOK, p["pose"], p["framing"], MOODS[pose], background]
    return ", ".join(parts)


def emit(name, im):
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=88)
    s = base64.b64encode(buf.getvalue()).decode()
    for i in range(0, len(s), 4000):
        print(f"IMG {name} {s[i:i + 4000]}")
    print(f"END {name}", flush=True)


JOBS = [(s, p, M["background"], "plain") for p in MOODS for s in STYLES] + [(s, 4, ROOM, "room") for s in STYLES]
backend = {"anima": g.Anima, "dreamshaper": g.Dreamshaper}[MODEL](M)
if MODEL == "dreamshaper":
    tok = backend.pipe.tokenizer
    for s, p, bg, kind in JOBS:
        ids = tok(prompt(s, p, bg), truncation=False).input_ids
        print(f"TOKENS {s}-{p}-{kind} {len(ids)} 切れる部分: {tok.decode(ids[76:-1]) if len(ids) > 77 else 'なし'}", flush=True)
for s, p, bg, kind in JOBS:
    name, t = f"{MODEL}-{s}-{p}-{kind}", time.time()
    try:
        im = backend(prompt(s, p, bg), SEED)
    except Exception as e:  # 1枚失敗しても、ほかの比較は続ける
        print(f"FAIL {name} {e}", flush=True)
        continue
    print(f"RESULT {name} {time.time() - t:.0f}秒", flush=True)
    emit(name, im)
    if kind == "plain":
        cut = g.on_pale_background(im, "#F6EFE6")
        emit(name + "-cut", cut) if cut else print(f"NOCUT {name}", flush=True)
