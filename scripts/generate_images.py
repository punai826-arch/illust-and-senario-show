"""指定モデルの未作成イラストを最大3枚つくり、シナリオJSONに記録する。

順番は「まだ10枚そろっていないシナリオの1枚目テイク(a)」が先、「別テイク(b)」「表紙」が後。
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

from PIL import Image, ImageDraw

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/settings.json").read_text("utf-8"))
IMG = json.loads((ROOT / "config/image_prompts.json").read_text("utf-8"))
POSES = json.loads((ROOT / "config/poses.json").read_text("utf-8"))
MODELS = pathlib.Path(os.environ.get("MODELS_DIR", ROOT / "models"))


def slots():
    first = [f"{i:02d}-a" for i in range(1, CFG["steps"] + 1)]
    second = [f"{i:02d}-b" for i in range(1, CFG["steps"] + 1)]
    return first, second + ["cover"]


def next_jobs(model, count, placeholder=False):
    paths = [p for p in sorted((ROOT / "data/scenarios").glob("*.json"))
             if json.loads(p.read_text("utf-8"))["image_model"] == model]
    jobs = []
    for group in range(2):
        for p in paths:
            done = json.loads(p.read_text("utf-8"))["images"]
            # 仮の絵は未作成とみなし、本番の生成で置き換える
            jobs += [(p, s) for s in slots()[group]
                     if s not in done or (done[s]["placeholder"] and not placeholder)]
    return jobs[:count]


def build_prompt(sc, slot, rng):
    m = IMG["models"][sc["image_model"]]
    step = 1 if slot == "cover" else int(slot[:2])
    phase = sc["steps"][step - 1]["phase"]
    used = {v["pose_id"] for v in sc["images"].values()}
    pose = rng.choice([p for p in POSES if p["id"] not in used] or POSES)
    look = sc["character"]["appearance_tags"]
    mood = rng.choice(IMG["phases"][phase])
    if m.get("pose_first"):
        # Dreamshaperは77トークンで切れるので、背景とポーズを先に書く。
        # 外見を先にすると、シード固定ではほぼ同じ姿勢になる
        parts = [m["prefix"], m["background"], m["camera"], pose["framing"], pose["pose"], mood, look]
    else:
        parts = [m["prefix"], m["camera"], look, pose["pose"], pose["framing"], mood, m["background"]]
    # 手がふさがるポーズと矛盾しないよう、小物は表紙だけに持たせる
    if slot == "cover":
        parts.insert(4, sc["theme"]["item_tags"])
    return ", ".join(parts), pose["id"]


class Anima:
    def __init__(self, m):
        self.m = m

    def __call__(self, prompt, seed):
        out = pathlib.Path(tempfile.mkdtemp()) / "out.png"
        subprocess.run([os.environ.get("SD_CLI", "sd-cli"),
                        "--diffusion-model", str(MODELS / "anima-turbo.gguf"),
                        "--llm", str(MODELS / "qwen_3_06b_base.safetensors"),
                        "--vae", str(MODELS / "qwen_image_vae.safetensors"), "--vae-tiling",
                        "--cfg-scale", "1", "--sampling-method", "euler",
                        "--steps", str(self.m["steps"]), "-W", str(self.m["width"]),
                        "-H", str(self.m["height"]), "--seed", str(seed),
                        "-p", prompt, "-o", str(out)], check=True)
        return Image.open(out).convert("RGB")


class Dreamshaper:
    def __init__(self, m):
        import openvino_genai
        self.m = m
        self.pipe = openvino_genai.Text2ImagePipeline(str(MODELS / "dreamshaper"), "CPU")

    def __call__(self, prompt, seed):
        # LCM版は4ステップ・ガイダンス内蔵で、ネガティブプロンプトは効かない
        t = self.pipe.generate(prompt, width=self.m["width"], height=self.m["height"],
                               num_inference_steps=self.m["steps"], rng_seed=seed)
        return Image.fromarray(t.data[0])


class Placeholder:
    """重みなしで画面と工程を確かめるための仮の絵（上から見た人型）。"""
    def __init__(self, m):
        self.m = m

    def __call__(self, prompt, seed):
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
    ratio = sum(cut.getchannel("A").histogram()[128:]) / (im.width * im.height)
    if not 0.08 <= ratio <= 0.92:
        return None
    bg = Image.new("RGBA", im.size, color)
    bg.alpha_composite(cut)
    return bg.convert("RGB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["anima", "dreamshaper"], required=True)
    ap.add_argument("--count", type=int, default=CFG["images_per_run"])
    ap.add_argument("--placeholder", action="store_true")
    a = ap.parse_args()
    jobs = next_jobs(a.model, a.count, a.placeholder)
    if not jobs:
        print("作るイラストはありません")
        return
    backend = (Placeholder if a.placeholder else
               {"anima": Anima, "dreamshaper": Dreamshaper}[a.model])(IMG["models"][a.model])
    made = 0
    for path, slot in jobs:
        started = time.time()
        sc = json.loads(path.read_text("utf-8"))
        rng = random.SystemRandom()
        color = CFG["background_colors"][sc["seed"] % len(CFG["background_colors"])]
        prompt, pose_id = build_prompt(sc, slot, rng)
        for attempt in range(3):
            # 顔立ちを寄せるため、シードはシナリオ内で固定し、失敗時だけずらす
            seed = sc["character"]["image_seed"] + attempt
            im = backend(prompt, seed)
            if a.placeholder:
                ImageDraw.floodfill(im, (0, 0), tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)))
                break
            im = on_pale_background(im, color)
            if im:
                break
        else:
            # 次の回に別のポーズでやり直す。できあがった他の絵は無駄にしない
            print(f"{sc['id']} {slot}: 人物を切り抜けませんでした。次の回に回します", flush=True)
            continue
        rel = f"images/{sc['id']}/{slot}.webp"
        out = ROOT / "site" / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, quality=82)
        sc["images"][slot] = {"file": rel, "pose_id": pose_id, "seed": seed, "prompt": prompt,
                              "placeholder": a.placeholder}
        path.write_text(json.dumps(sc, ensure_ascii=False, indent=2) + "\n", "utf-8")
        made += 1
        print(sc["id"], slot, f"ポーズ{pose_id}", f"{out.stat().st_size // 1024}KB", f"{time.time() - started:.0f}秒", flush=True)
    if not made:
        raise SystemExit("1枚も作れませんでした")


if __name__ == "__main__":
    main()
