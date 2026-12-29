"""1枚目を参照にした生成の試運転（一時的なもの）。結果の絵はログに文字として出す。"""
import base64
import gc
import io
import json
import pathlib
import resource
import sys
import time

import numpy as np
import torch
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
BEGAN = time.time()


def emit(name, im, sec):
    buf = io.BytesIO()
    im.convert("RGB").resize((512, 512), Image.LANCZOS).save(buf, "WEBP", quality=80)
    s = base64.b64encode(buf.getvalue()).decode()
    print(f"RESULT {name} {sec:.0f}秒 最大メモリ{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6:.1f}GB")
    for i in range(0, len(s), 4000):
        print(f"IMG {name} {s[i:i + 4000]}")
    print(f"END {name}", flush=True)


def scenario(sid):
    sc = json.loads((ROOT / f"data/scenarios/{sid}.json").read_text("utf-8"))
    return sc["images"], Image.open(ROOT / "site" / sc["images"]["01-a"]["file"]).convert("RGB")


def dreamshaper():
    from diffusers import LatentConsistencyModelPipeline
    pipe = LatentConsistencyModelPipeline.from_pretrained("SimianLuo/LCM_Dreamshaper_v7", safety_checker=None,
                                                          feature_extractor=None, torch_dtype=torch.float32)
    images, ref = scenario("20261223-dreamshaper")
    for kind, scales in (("plus", (0.0, 0.4, 0.6, 0.8)), ("plus-face", (0.6, 0.8))):
        pipe.load_ip_adapter("h94/IP-Adapter", subfolder="models", weight_name=f"ip-adapter-{kind}_sd15.safetensors")
        for scale in scales:
            pipe.set_ip_adapter_scale(scale)
            for slot in ("02-a", "06-a", "09-a"):
                v, t = images[slot], time.time()
                im = pipe(v["prompt"], ip_adapter_image=ref, width=512, height=512, num_inference_steps=4,
                          generator=torch.Generator().manual_seed(v["seed"])).images[0]
                emit(f"{kind}-{scale}-{slot}", im, time.time() - t)
        pipe.unload_ip_adapter()


def anima(comfy_dir):
    sys.argv = [sys.argv[0], "--cpu"]
    sys.path.insert(0, comfy_dir)
    import comfy.options
    comfy.options.enable_args_parsing()
    import importlib.util
    import nodes
    here = pathlib.Path(comfy_dir) / "custom_nodes/ref"
    spec = importlib.util.spec_from_file_location("ref_adapter", here / "__init__.py",
                                                  submodule_search_locations=[str(here)])
    adapter = importlib.util.module_from_spec(spec)
    sys.modules["ref_adapter"] = adapter
    spec.loader.exec_module(adapter)
    images, ref = scenario("20261223-anima")
    ref = torch.from_numpy(np.asarray(ref, dtype=np.float32) / 255).unsqueeze(0)
    # (場面, 参照の強さ, 参照画像の大きさ)。時間のかかるものを後にする
    jobs = [("04-a", 1.0, 0.25), ("02-a", 1.0, 0.25), ("09-a", 1.0, 0.25), ("04-a", 1.0, 0.5625), ("04-a", 2.5, 0.25)]
    with torch.no_grad():
        clip = nodes.CLIPLoader().load_clip("qwen_3_06b_base.safetensors", "stable_diffusion")[0]
        encode = nodes.CLIPTextEncode().encode
        cond = {s: encode(clip, images[s]["prompt"])[0] for s in {j[0] for j in jobs}}
        empty = encode(clip, "")[0]
        del clip
        gc.collect()
        vae = nodes.VAELoader().load_vae("qwen_image_vae.safetensors")[0]
        model = nodes.UNETLoader().load_unet("anima-turbo-v1.2.safetensors", "default")[0]
        for slot, strength, size in jobs:
            if time.time() - BEGAN > 75 * 60:
                print("時間切れのため残りは省く")
                break
            t = time.time()
            m = adapter.AnimaRefAdapter().apply(model, vae, ref, "anima_ref_adapter_v2_r64.safetensors",
                                                strength, "apg", ref_megapixels=size)[0]
            latent = {"samples": torch.zeros([1, 16, 96, 96])}
            out = nodes.common_ksampler(m, images[slot]["seed"], 8, 1.0, "euler", "simple", cond[slot], empty, latent)[0]
            px = nodes.VAEDecode().decode(vae, out)[0]
            px = px.reshape(-1, *px.shape[-3:])[0]
            emit(f"g{strength}-m{size}-{slot}", Image.fromarray((px.clamp(0, 1).numpy() * 255).astype(np.uint8)), time.time() - t)


if __name__ == "__main__":
    dreamshaper() if sys.argv[1] == "dreamshaper" else anima(sys.argv[2])
