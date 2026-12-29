"""今のAnimaの描き方とanima-cpuを、同じ1枚目・ポーズ・シードで描き比べる（一時的なもの）。絵はログに文字として出す。"""
import base64
import io
import json
import os
import pathlib
import subprocess
import sys
import time

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import generate_images as g  # noqa: E402

HOME = pathlib.Path(os.environ["ANIMA_HOME"])
IMAGES = json.loads((ROOT / "data/scenarios/20261223-anima.json").read_text("utf-8"))["images"]
REF = ROOT / "site" / IMAGES["01-a"]["file"]
REF_PNG = HOME / "ref.png"
Image.open(REF).convert("RGB").save(REF_PNG)
BEGAN = time.time()
now = g.Anima(g.IMG["models"]["anima"])
TWO = ["-W", "512", "-H", "512", "--hires", "--hires-width", "768", "--hires-height", "768", "--hires-sigmas", "0.8,0.0"]


def cpu(model, args, prompt, seed, ref=True):
    out = HOME / "out.png"
    out.unlink(missing_ok=True)
    cmd = ["bin-lowmem/sd-cli", "--diffusion-model", model, "--llm", "qwen3-q4.gguf", "--vae", "vae.safetensors",
           "--taesd", "taew.safetensors", "--mmap", "--attn-type", "flash", "-p", prompt, "--cfg-scale", "1",
           "--sampling-method", "euler", "--scheduler", "beta", "-s", str(seed), "-o", str(out), *args]
    if ref:
        cmd += ["-r", str(REF_PNG), "--snapref", "snapref_v3.safetensors"]
    r = subprocess.run(cmd, cwd=HOME, env={**os.environ, "SD_SNAPREF_CACHE": str(HOME / "refs/cache")},
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode or not out.exists():
        print(r.stdout[-3000:])
        raise RuntimeError(f"sd-cli {r.returncode}")
    return Image.open(out).convert("RGB")


METHODS = {
    "fast": lambda p, s: cpu("anima-q4.gguf", ["--steps", "4", *TWO], p, s),            # 配布元のおすすめ
    "v12": lambda p, s: cpu("anima-v12-q5.gguf", ["--steps", "8", *TWO], p, s),         # 今と同じ版のモデル
    "full": lambda p, s: cpu("anima-q4.gguf", ["--steps", "8", "-W", "768", "-H", "768"], p, s),
    "noref": lambda p, s: cpu("anima-q4.gguf", ["--steps", "4", *TWO], p, s, ref=False),
    "now": lambda p, s: now(p, s, REF),
}


def emit(name, im):
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=80)
    s = base64.b64encode(buf.getvalue()).decode()
    for i in range(0, len(s), 4000):
        print(f"IMG {name} {s[i:i + 4000]}")
    print(f"END {name}", flush=True)


for slot in ("04-a", "02-a", "09-a"):
    v = IMAGES[slot]
    for name, draw in METHODS.items():
        if (name == "noref" and slot != "04-a") or time.time() - BEGAN > 85 * 60:
            continue
        t = time.time()
        try:
            im = draw(v["prompt"], v["seed"])
        except Exception as e:  # 1つの方法が動かなくても、ほかの比較は続ける
            print(f"FAIL {name}-{slot} {e}", flush=True)
            continue
        print(f"RESULT {name}-{slot} {time.time() - t:.0f}秒", flush=True)
        emit(f"{name}-{slot}", im)
        cut = g.on_pale_background(im, "#f7eff0")
        emit(f"{name}-{slot}-cut", cut) if cut else print(f"NOCUT {name}-{slot}", flush=True)
