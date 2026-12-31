"""Dreamshaperで1枚描く。作品の1枚目の顔を弱めに渡し、髪型と顔立ちを揃える。

絵の全体を渡すとポーズまで1枚目と同じになるので、顔だけを切り抜いて渡す。
このファイルを直接動かすと、重みの取得だけをする。
"""
import os
import pathlib

from PIL import Image

MODELS = pathlib.Path(os.environ.get("MODELS_DIR", "models"))


def face_of(im):
    """頭の部分を正方形に切り出す。はっきりした顔が無ければNone。"""
    import cv2
    import numpy as np
    im = im.convert("RGB")
    finder = cv2.CascadeClassifier(str(MODELS / "animeface.xml"))
    gray = cv2.equalizeHist(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY))
    # 目だけなどの小さな誤検出を除くため、画面の幅の2割より小さいものは顔とみなさない
    found = finder.detectMultiScale(gray, scaleFactor=1.05, minNeighbors=3, minSize=(im.width // 5,) * 2)
    if not len(found):
        return None
    x, y, w, h = (int(v) for v in max(found, key=lambda b: b[2]))
    cx, cy, half = x + w / 2, y + h * 0.22, w * 0.72  # 顔の枠より上に広げて、髪も入れる
    box = [round(v) for v in (cx - half, cy - half, cx + half, cy + half)]
    out = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), im.getpixel((0, 0)))
    out.paste(im, (-box[0], -box[1]))
    return out.resize((512, 512), Image.LANCZOS)


def load():
    import torch
    from diffusers import LatentConsistencyModelPipeline
    pipe = LatentConsistencyModelPipeline.from_pretrained("SimianLuo/LCM_Dreamshaper_v7", safety_checker=None,
                                                          feature_extractor=None, torch_dtype=torch.float32)
    pipe.load_ip_adapter("h94/IP-Adapter", subfolder="models", weight_name="ip-adapter-plus_sd15.safetensors")
    return pipe


def encode(pipe, prompt):
    """文を75トークンずつに分けて読み取り、つなげて渡す。そのままでは77トークンを超えた分（表情）が捨てられる。"""
    import torch
    tok = pipe.tokenizer
    ids = tok(prompt, add_special_tokens=False, truncation=False, verbose=False).input_ids
    parts = [ids[i:i + 75] for i in range(0, len(ids), 75)]
    rows = [[tok.bos_token_id, *p, tok.eos_token_id] + [tok.pad_token_id] * (75 - len(p)) for p in parts]
    with torch.no_grad():
        out = pipe.text_encoder(torch.tensor(rows))[0]
    return out.reshape(1, -1, out.shape[-1])


class Dreamshaper:
    def __init__(self, m):
        self.m = m
        self.pipe = load()

    def __call__(self, prompt, seed, ref=None):
        import torch
        face = face_of(Image.open(ref)) if ref else None
        if ref and face is None:
            print("1枚目から顔が見つからないので、参照なしで描きます", flush=True)
        self.pipe.set_ip_adapter_scale(self.m["ref_strength"] if face else 0.0)
        # LCM版は4ステップ・ガイダンス内蔵で、ネガティブプロンプトは効かない
        return self.pipe(prompt_embeds=encode(self.pipe, prompt), ip_adapter_image=face or Image.new("RGB", (512, 512), "white"),
                         width=self.m["width"], height=self.m["height"], num_inference_steps=self.m["steps"],
                         generator=torch.Generator().manual_seed(seed)).images[0]


if __name__ == "__main__":
    load()
