"""Animaで1枚描く。ComfyUIの部品をそのまま呼び出す。

メモリを切り抜きの処理に残すため、generate_images.pyから1枚ごとに別プロセスで呼ばれる。
--ref を渡すと、その絵の人物（顔・髪・服）を引き継ぎ、ポーズは文章に従う。
"""
import argparse
import importlib.util
import os
import pathlib
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--steps", type=int, required=True)
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--height", type=int, required=True)
    ap.add_argument("--ref")
    ap.add_argument("--ref-megapixels", type=float, default=0.25)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    comfy_dir = os.environ["COMFY_DIR"]
    sys.path.insert(0, comfy_dir)
    sys.argv = [sys.argv[0], "--cpu"]  # ComfyUIは起動時の引数で動かし方を決める
    import comfy.options
    comfy.options.enable_args_parsing()
    import nodes
    import numpy as np
    import torch
    from PIL import Image

    with torch.no_grad():
        clip = nodes.CLIPLoader().load_clip("qwen_3_06b_base.safetensors", "stable_diffusion")[0]
        encode = nodes.CLIPTextEncode().encode
        prompt, empty = encode(clip, a.prompt)[0], encode(clip, "")[0]
        del clip
        vae = nodes.VAELoader().load_vae("qwen_image_vae.safetensors")[0]
        model = nodes.UNETLoader().load_unet("anima-turbo-v1.2.safetensors", "default")[0]
        if a.ref:
            here = pathlib.Path(comfy_dir) / "custom_nodes/ref"
            spec = importlib.util.spec_from_file_location("ref_adapter", here / "__init__.py",
                                                          submodule_search_locations=[str(here)])
            adapter = importlib.util.module_from_spec(spec)
            sys.modules["ref_adapter"] = adapter
            spec.loader.exec_module(adapter)
            ref = np.asarray(Image.open(a.ref).convert("RGB"), dtype=np.float32) / 255
            # Turboはガイダンス1で使うので、参照の強さも1（追加の計算なし）にする
            model = adapter.AnimaRefAdapter().apply(
                model, vae, torch.from_numpy(ref).unsqueeze(0), "anima_ref_adapter_v2_r64.safetensors",
                1.0, "apg", ref_megapixels=a.ref_megapixels)[0]
        latent = {"samples": torch.zeros([1, 16, a.height // 8, a.width // 8])}
        done = nodes.common_ksampler(model, a.seed, a.steps, 1.0, "euler", "simple", prompt, empty, latent)[0]
        px = nodes.VAEDecode().decode(vae, done)[0]
    px = px.reshape(-1, *px.shape[-3:])[0]
    Image.fromarray((px.clamp(0, 1).numpy() * 255).astype(np.uint8)).save(a.out)


if __name__ == "__main__":
    main()
