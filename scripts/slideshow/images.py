"""作品のイラストを描く。2枚目以降は必ず1枚目を参照し（SnapRef）、対象物の枚はそれまでの絵から切り出して描き込む。"""
import argparse
import json
import os
import pathlib
import subprocess
import tempfile
import time

import numpy as np
from PIL import Image
from scipy import ndimage

from gemma import look, obj
from template import BODY_TARGETS, CFG, EMOTIONS, LIMITS, ROOT

HOME = pathlib.Path(os.environ.get("MODELS_DIR", ROOT / "models")).resolve() / "anima"
BOOL = {"type": "boolean"}


class Anima:
    def __init__(self, home=HOME):
        self.home, self.tmp = home, pathlib.Path(tempfile.mkdtemp())

    def draw(self, prompt, seed, size, steps, ref=None, ref_strength=1.0, init=None, strength=None):
        out = self.tmp / "out.png"
        out.unlink(missing_ok=True)
        cmd = [str(self.home / "bin-lowmem/sd-cli"), "--diffusion-model", "anima-q4.gguf", "--llm", "qwen3-q4.gguf",
               "--vae", "vae.safetensors", "--taesd", "taew.safetensors", "--mmap", "--attn-type", "flash",
               "--cfg-scale", "1", "--sampling-method", "euler", "--scheduler", "beta", "--steps", str(steps),
               "-W", str(size[0]), "-H", str(size[1]), "-s", str(seed), "-p", prompt, "-o", str(out)]
        if ref is not None:
            ref.save(self.tmp / "ref.png")
            cmd += ["-r", str(self.tmp / "ref.png"), "--snapref", "snapref_v3.safetensors", "--snapref-strength", str(ref_strength)]
        if init is not None:
            init.save(self.tmp / "init.png")
            cmd += ["-i", str(self.tmp / "init.png"), "--strength", str(strength)]
        # 同じ手本の2枚目からは、読み取った結果を使い回して短くする
        r = subprocess.run(cmd, cwd=self.home, env={**os.environ, "SD_SNAPREF_CACHE": str(self.tmp)}, capture_output=True, text=True)
        if r.returncode or not out.exists():
            raise RuntimeError(f"sd-cliが失敗しました: {(r.stdout + r.stderr)[-2000:]}")
        return Image.open(out).convert("RGB")


def flat_background(im, color):
    """無地で描かせた背景を、決まった1色にそろえる。背景が無地になっていなければNone。"""
    a = np.asarray(im, dtype=np.float32)
    h, w = a.shape[:2]
    edge = np.concatenate([a[:12].reshape(-1, 3), a[:h // 3, :12].reshape(-1, 3), a[:h // 3, -12:].reshape(-1, 3)])
    base = np.median(edge, axis=0)
    gap = np.abs(a - base).max(axis=2)
    if (np.abs(edge - base).max(axis=1) < 26).mean() < 0.7:
        return None
    labels, n = ndimage.label(gap < 26)
    touching = np.unique(np.concatenate([labels[0], labels[:, 0], labels[:, -1]]))
    # 腕と体のすき間など、囲まれた背景も同じ色にする
    sizes = np.bincount(labels.ravel(), minlength=n + 1)
    close = ndimage.mean(gap, labels, np.arange(n + 1)) < 5
    keep = np.zeros(n + 1, bool)
    keep[touching] = True
    keep |= close & (sizes > h * w * 0.002)
    keep[0] = False
    mask = keep[labels]
    if not 0.12 < mask.mean() < 0.9:
        return None
    soft = np.clip(1 - gap / 60, 0, 1) * ndimage.binary_dilation(mask, iterations=2)
    soft = np.where(mask, 1.0, soft)[..., None]
    target = np.float32([int(color[i:i + 2], 16) for i in (1, 3, 5)])
    out = np.where(mask[..., None], target, a + soft * (target - base))
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def age_tags(age):
    """年齢を、絵に効く言葉にする。数字だけでは見た目がほとんど変わらない。"""
    if age < 30:
        look = "young adult"
    elif age < 40:
        look = "mature adult"
    elif age < 55:
        look = "middle-aged, faint wrinkles"
    elif age < 70:
        look = "older, wrinkles, crow's feet"
    else:
        look = "elderly, old, deep wrinkles, grey-streaked hair"
    return f"{age} years old, {look}"


def person_tags(work):
    d = work["design"]
    who = "1girl, solo, adult woman" if d["gender"] == "woman" else "1boy, solo, adult man"
    return ", ".join([who, age_tags(work["template"]["illustration"]["age"]), d["body"], d["hair"], d["eyes"], d["outfit"], *d["accessories"], "fully clothed"])


def scene_prompt(work, i):
    t, d, s = work["template"], work["design"], work["slides"][i - 1]
    item = ""
    if i == CFG["target_slide"] - 1 and t["target"] not in BODY_TARGETS and t["target"] not in t["accessories"]:
        item = f"holding {d['target']} in front of chest"  # 次の枚で切り出せるように、先に持たせておく
    mouth = "closed mouth" if not s["line"] else ""
    parts = [CFG["image"]["prefix"], person_tags(work), CFG["compositions"][t["composition"]], EMOTIONS[s["emotion"]]["image"], mouth, item or s["pose"],
             f"simple background, plain solid {CFG['background']['name']} background, no scenery, no text"]
    return ", ".join(p for p in parts if p)


def inspect(im, d):
    """Gemmaに絵を見せ、使えない絵の理由を返す。無ければ空。"""
    r = look(im, "Check this anime illustration. one_person: exactly one person is drawn, with no extra arms or hands. face: the face is clearly visible. "
             + "".join(f"{k}: {v}. " for k, v in LIMITS["イラストの検査"].items()) +
             f"matches: hair, eyes and clothes agree with: {d['hair']}; {d['eyes']}; {d['outfit']}.",
             obj(one_person=BOOL, face=BOOL, **dict.fromkeys(LIMITS["イラストの検査"], BOOL), matches=BOOL))
    return [k for k, ok in r.items() if not ok]


def locate(im, name):
    """絵の中の対象物の枠（画素）。無ければNone。"""
    r = look(im, f"Find the {name} in this image. visible: whether it is clearly drawn. box: its tight bounding box as [ymin, xmin, ymax, xmax], normalized to 0-1000.",
             obj(visible=BOOL, box={"type": "array", "items": {"type": "integer"}, "minItems": 4, "maxItems": 4}))
    y0, x0, y1, x1 = (min(max(v, 0), 1000) / 1000 for v in r["box"])
    if not r["visible"] or x1 - x0 < 0.02 or y1 - y0 < 0.02:
        return None
    return x0 * im.width, y0 * im.height, x1 * im.width, y1 * im.height


def crop_for(box, im, size):
    """対象物が画面いっぱいになるように、仕上がりの縦横比で切り出す。"""
    x0, y0, x1, y1 = box
    ratio, cx, cy = size[0] / size[1], (x0 + x1) / 2, (y0 + y1) / 2
    w = max((x1 - x0) * 0.95, (y1 - y0) * 0.95 * ratio)
    w = min(max(w, im.width * 0.12), im.width, im.height * ratio)
    h = w / ratio
    left, top = min(max(cx - w / 2, 0), im.width - w), min(max(cy - h / 2, 0), im.height - h)
    return im.crop(tuple(round(v) for v in (left, top, left + w, top + h)))


def closeup(anima, work, done, seed):
    """それまでの絵でいちばん大きく描かれた対象物を切り出し、下絵と手本にして描き込む。"""
    c, d, t = CFG["closeup"], work["design"], work["template"]
    size, body = (c["width"], c["height"]), t["target"] in BODY_TARGETS
    found = [(b, im, n) for n, im in done.items() if (b := locate(im, d["target"]))]
    init = near = None
    if found:
        box, im, n = max(found, key=lambda f: (f[0][2] - f[0][0]) * (f[0][3] - f[0][1]))
        cut = crop_for(box, im, size)
        init = cut.resize(size, Image.LANCZOS)
        print(f"  対象物を{n}枚目から切り出しました {[round(v) for v in box]}", flush=True)
        # 切り出した範囲に写る小物だけを指示に入れる（全部書くと全身を描いてしまう）
        names = d["accessories"]
        if names:
            r = look(init, "Which of these are visible, even partly, in this image? " + "; ".join(f"{i}: {a}" for i, a in enumerate(names)),
                     obj(visible={"type": "array", "items": {"type": "integer"}, "maxItems": len(names)}))
            near = [names[i] for i in sorted(set(r["visible"])) if 0 <= i < len(names)]
    else:
        print("  対象物が前の絵に見つからないので、1枚目だけを参照して描きます", flush=True)
    skin = f"{d['hair']}, {d['eyes']}" if body else ""
    prompt = ", ".join(p for p in [
        CFG["image"]["prefix"], "absurdres, highly detailed", f"macro shot, extreme close-up of the {d['target']}, {d['target']} filling the entire frame, cropped tightly",
        skin, *(near or []), "" if body else "still life, no humans", "intricate detail, sharp focus, clean lineart",
        f"simple background, plain solid {CFG['background']['name']} background, no text"] if p)
    return anima.draw(prompt, seed, size, c["steps"], ref=init or done[1], ref_strength=c["snapref_strength"],
                      init=init, strength=c["strength"]), prompt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--only", type=int, nargs="*", help="この枚だけ描く（試すとき用）")
    a = ap.parse_args()
    out = pathlib.Path(a.work)
    work = json.loads((out / "work.json").read_text("utf-8"))
    anima, cfg, d = Anima(), CFG["image"], work["design"]
    done = {i: Image.open(p).convert("RGB") for i in range(1, len(work["slides"]) + 1) if (p := out / f"{i:02d}.png").exists()}
    for i, s in enumerate(work["slides"], 1):
        if a.only and i not in a.only or not a.only and i in done:
            continue
        started, best = time.time(), None
        target = i == CFG["target_slide"]
        for n in range(cfg["max_tries"]):
            seed = work["seed"] + n * 1000
            if target:
                earlier = {k: v for k, v in done.items() if k < i}
                im, prompt = closeup(anima, work, earlier, seed)
                r = look(im, f"clear: this picture is a close-up of the {d['target']} and it is easy to recognize. "
                         + "".join(f"{k}: {v}. " for k, v in LIMITS["対象物の接写の検査"].items()), obj(clear=BOOL, **dict.fromkeys(LIMITS["対象物の接写の検査"], BOOL)))
                bad = [k for k, ok in r.items() if not ok]
            else:
                prompt = scene_prompt(work, i)
                raw = anima.draw(prompt, seed, (cfg["width"], cfg["height"]), cfg["steps"],
                                 ref=done.get(1) if i > 1 else None, ref_strength=cfg["snapref_strength"])
                im = flat_background(raw, CFG["background"]["color"])
                bad = ["background"] if im is None else inspect(im, d)
                im = im or raw
            print(f"{i}枚目 {n + 1}回目: {time.time() - started:.0f}秒 {'合格' if not bad else '不合格 ' + ','.join(bad)}", flush=True)
            # 服装と年齢の確認に落ちた絵は、ほかに無くても使わない
            if not (LIMITS["イラストの検査"].keys() | LIMITS["対象物の接写の検査"].keys()) & set(bad) and (best is None or len(bad) < len(best[1])):
                best = im, bad, prompt, seed
            if not bad:
                break
        if best is None or i == 1 and "one_person" in best[1]:
            raise SystemExit(f"{i}枚目の使える絵ができませんでした")
        im, bad, s["prompt"], s["image_seed"] = best
        s["image_notes"] = bad
        im.save(out / f"{i:02d}.png")
        done[i] = im
        (out / "work.json").write_text(json.dumps(work, ensure_ascii=False, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
