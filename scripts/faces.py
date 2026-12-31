"""アニメの顔を見つけて切り出し、2つの絵が同じ人物に見えるかを数値で比べる。"""
from PIL import Image

DETECTOR = ("deepghs/anime_face_detection", "face_detect_v1.4_s/model.onnx")
JUDGE = ("deepghs/ccip_onnx", "ccip-caformer-24-randaug-pruned/model_{}.onnx")
_loaded = {}  # このファイルを直接動かすと、重みの取得だけをする


def _model(repo, name):
    if name not in _loaded:
        import onnxruntime
        from huggingface_hub import hf_hub_download
        _loaded[name] = onnxruntime.InferenceSession(hf_hub_download(repo, name), providers=["CPUExecutionProvider"])
    return _loaded[name]


def _run(repo, name, data):
    s = _model(repo, name)
    return s.run(None, {s.get_inputs()[0].name: data})[0]


def find(im):
    """頭を囲む正方形、起こすための回転角（反時計回り）、確かさを返す。無ければNone。枠は回転後の絵での位置。"""
    import numpy as np
    best = None
    for turn in (0, 90, 180, 270):  # 寝転んだ人物は顔が横や逆さになる
        up = im.convert("RGB").rotate(turn)
        a = np.asarray(up.resize((640, 640)), dtype=np.float32).transpose(2, 0, 1)[None] / 255
        out = _run(*DETECTOR, a)[0]
        i = int(out[4].argmax())
        x, y, w, h, p = (float(v) for v in out[:5, i])
        p += 0.1 * (turn == 0)  # 迷ったら回さない
        if best is None or p > best[2]:
            k = im.width / 640
            half = max(w, h) * k * 0.95
            cx, cy = x * k, (y - h * 0.15) * k  # 上に寄せて髪も入れる
            best = (tuple(round(v) for v in (cx - half, cy - half, cx + half, cy + half)), turn, p)
    return best if best[2] > 0.4 else None


def crop(im, found, size=512):
    box, turn, _ = found
    up = im.convert("RGB").rotate(turn)
    out = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), up.getpixel((0, 0)))
    out.paste(up, (-box[0], -box[1]))
    return out.resize((size, size), Image.LANCZOS)


def head(im):
    """頭だけを切り出した絵。顔が無ければNone。"""
    found = find(im)
    return crop(im, found) if found else None


def paste(im, found, face):
    """描き足した頭を、境目をぼかして元の絵に戻す。"""
    from PIL import ImageDraw, ImageFilter
    box, turn, _ = found
    n = box[2] - box[0]
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).ellipse([n * .1, n * .1, n * .9, n * .9], fill=255)
    up = im.convert("RGB").rotate(turn)
    up.paste(face.resize((n, n), Image.LANCZOS), box[:2], mask.filter(ImageFilter.GaussianBlur(n * .05)))
    return up.rotate(-turn)


def feature(im):
    import numpy as np
    a = np.asarray(im.convert("RGB").resize((384, 384), Image.BILINEAR), dtype=np.float32) / 255
    a = (a - np.float32([.48145466, .4578275, .40821073])) / np.float32([.26862954, .26130258, .27577711])
    return _run(JUDGE[0], JUDGE[1].format("feat"), a.transpose(2, 0, 1)[None])[0]


def difference(a, b):
    """人物の違いの大きさ。同じ作品の絵どうしはほぼ0.12以下、別の人物とは0.2以上になる。"""
    import numpy as np
    return float(_run(JUDGE[0], JUDGE[1].format("metrics"), np.stack([a, b]))[0, 1])


if __name__ == "__main__":
    for model in (DETECTOR, *((JUDGE[0], JUDGE[1].format(part)) for part in ("feat", "metrics"))):
        _model(*model)
