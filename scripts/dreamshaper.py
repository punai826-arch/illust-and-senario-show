"""Dreamshaperで1枚描く。作品の1枚目の顔を手本に渡し、瞳、顔立ち、髪型を揃える。

絵の全体を渡すとポーズまで1枚目と同じになるので、顔だけを切り抜いて弱めに渡す。
それだけでは顔が小さい絵ほど瞳がぼやけるので、描いたあとに頭の部分だけを大きくして、手本を強めに渡して描き直す。
このファイルを直接動かすと、重みの取得だけをする。
"""
from PIL import Image

import faces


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

        from diffusers import LatentConsistencyModelImg2ImgPipeline
        self.redraw = LatentConsistencyModelImg2ImgPipeline(**self.pipe.components, requires_safety_checker=False)

    def __call__(self, prompt, seed, ref=None, face_prompt=""):
        import torch
        face = faces.head(Image.open(ref)) if ref else None
        if ref and face is None:
            print("1枚目から顔が見つからないので、参照なしで描きます", flush=True)
        self.pipe.set_ip_adapter_scale(self.m["ref_strength"] if face else 0.0)
        # LCM版は4ステップ・ガイダンス内蔵で、ネガティブプロンプトは効かない
        im = self.pipe(prompt_embeds=encode(self.pipe, prompt), ip_adapter_image=face or Image.new("RGB", (512, 512), "white"),
                         width=self.m["width"], height=self.m["height"], num_inference_steps=self.m["steps"],
                         generator=torch.Generator().manual_seed(seed)).images[0]
        found = faces.find(im) if face_prompt else None
        if not found:
            return im
        # 1枚目も同じ手順で仕上げ、手本とほかの絵の質感を揃える
        head = faces.crop(im, found)
        again = self.m["face_redraw"]
        self.pipe.set_ip_adapter_scale(again["ref_strength"])
        head = self.redraw(prompt_embeds=encode(self.pipe, face_prompt), ip_adapter_image=face or head, image=head,
                           strength=again["strength"], num_inference_steps=self.m["steps"],
                           generator=torch.Generator().manual_seed(seed)).images[0]
        return faces.paste(im, found, head)


if __name__ == "__main__":
    load()
