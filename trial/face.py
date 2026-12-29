"""Dreamshaperで1枚目の顔だけを参照する試運転（一時的なもの）。結果の絵はログに文字として出す。"""
import base64
import io
import json
import pathlib
import sys
import time

import torch
from diffusers import LatentConsistencyModelPipeline
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from generate_images import on_pale_background  # noqa: E402

WORK = "20261223-dreamshaper"
FACE = (160, 15, 400, 255)  # 1枚目の頭の範囲


def emit(name, im):
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "WEBP", quality=80)
    s = base64.b64encode(buf.getvalue()).decode()
    for i in range(0, len(s), 4000):
        print(f"IMG {name} {s[i:i + 4000]}")


images = json.loads((ROOT / f"data/scenarios/{WORK}.json").read_text("utf-8"))["images"]
face = Image.open(ROOT / "site" / images["01-a"]["file"]).convert("RGB").crop(FACE).resize((512, 512), Image.LANCZOS)
pipe = LatentConsistencyModelPipeline.from_pretrained("SimianLuo/LCM_Dreamshaper_v7", safety_checker=None,
                                                      feature_extractor=None, torch_dtype=torch.float32)
# (参照データの種類, 強さ, シードのずらし)
for kind, tries in (("plus-face", ((0.0, 0), (0.3, 0), (0.5, 0), (0.7, 0), (0.5, 1))), ("plus", ((0.4, 0),))):
    pipe.load_ip_adapter("h94/IP-Adapter", subfolder="models", weight_name=f"ip-adapter-{kind}_sd15.safetensors")
    for scale, shift in tries:
        pipe.set_ip_adapter_scale(scale)
        for slot in ("02-a", "06-a", "09-a"):
            v, t = images[slot], time.time()
            im = pipe(v["prompt"], ip_adapter_image=face, width=512, height=512, num_inference_steps=4,
                      generator=torch.Generator().manual_seed(v["seed"] + shift)).images[0]
            name = f"{kind}-{scale}-{shift}-{slot}"
            print(f"RESULT {name} {time.time() - t:.0f}秒", flush=True)
            emit(name, im)
            cut = on_pale_background(im, "#f3f5e6")
            if cut:
                emit(name + "-cut", cut)
            else:
                print(f"NOCUT {name}")
            print(f"END {name}", flush=True)
    pipe.unload_ip_adapter()
