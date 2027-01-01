"""未生成または変更された台詞をK2-3481で読み上げ、読み違いを確認する。"""
import argparse
import difflib
import json
import pathlib
import re
import time
from pathlib import PurePosixPath

import librosa
import numpy as np
import pyopenjtalk
import soundfile
from faster_whisper import WhisperModel
from huggingface_hub import HfApi, hf_hub_download
from style_bert_vits2.constants import Languages
from style_bert_vits2.nlp import bert_models
from style_bert_vits2.tts_model import TTSModel

from lines import bare, chosen
from prosody import measure

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/settings.json").read_text("utf-8"))
VOICES = json.loads((ROOT / "config/voices.json").read_text("utf-8"))
MODEL = VOICES["model"]["repo"]
LOUDNESS = 0.09  # 場面ごとの音量の差を、この大きさへ半分だけ寄せる（強弱は残す）


def reading(text):
    return re.sub(r"[^ァ-ヴー]", "", pyopenjtalk.g2p(text, kana=True))


class Speaker:
    deadline = float("inf")  # これを過ぎたら作り直しをやめ、手元のいちばん良いものを使う

    def __init__(self):
        model = VOICES["model"]
        bert_models.load_model(
            Languages.JP, model["bert_model"], device_map="cpu"
        )
        bert_models.load_tokenizer(Languages.JP, model["bert_model"])
        revision = model.get("revision", "main")
        repo_files = HfApi().list_repo_files(MODEL, revision=revision)
        weight_files = [
            f for f in repo_files if PurePosixPath(f).name == model["file"]
        ]
        if len(weight_files) != 1:
            raise ValueError(
                f"{MODEL} must contain exactly one {model['file']}; found {weight_files}"
            )
        model_dir = PurePosixPath(weight_files[0]).parent

        def asset(name):
            repo_path = str(model_dir / name) if str(model_dir) != "." else name
            if repo_path not in repo_files:
                raise FileNotFoundError(f"{MODEL} is missing {repo_path}")
            return pathlib.Path(
                hf_hub_download(MODEL, repo_path, revision=revision)
            )

        self.tts = TTSModel(
            model_path=pathlib.Path(
                hf_hub_download(MODEL, weight_files[0], revision=revision)
            ),
            config_path=asset("config.json"),
            style_vec_path=asset("style_vectors.npy"),
            device="cpu",
        )
        self.tts.load()
        self.ears = WhisperModel("small", device="cpu", compute_type="int8")

    def misread(self, audio, rate, text):
        """読みの違いの割合（0なら台詞のとおり）。"""
        heard = "".join(s.text for s in self.ears.transcribe(librosa.resample(audio, orig_sr=rate, target_sr=16000), language="ja")[0])
        return 1 - difflib.SequenceMatcher(None, reading(text), reading(heard), autojunk=False).ratio(), heard

    def say(self, text, seed, tries, **emotion):
        """指定された感情の話速と抑揚で読み、読み違いが最も少ないものを返す。"""
        import torch

        best = None
        for n in range(tries):
            if n and time.time() > self.deadline:
                break
            torch.manual_seed(seed + n)
            rate, pcm = self.tts.infer(
                text=text,
                language=Languages.JP,
                style=VOICES["model"]["style"],
                style_weight=VOICES["model"]["style_weight"],
                line_split=True,
                split_interval=VOICES["split_interval"],
                **emotion,
            )
            pcm = np.asarray(pcm)
            audio = pcm.astype(np.float32) / 32768 if np.issubdtype(pcm.dtype, np.integer) else pcm.astype(np.float32)
            audio, _ = librosa.effects.trim(audio, top_db=45)
            plain = text.replace("\n", "")
            gap, heard = self.misread(audio, rate, plain)
            tone = measure(audio, rate)
            print(f"  試し{n + 1}: {tone}、読み違い {gap:.3f}", flush=True)
            if best is None or gap < best["rank"]:
                best = {"rank": gap, "tone": tone, "audio": audio, "rate": rate,
                        "seed": seed + n, "misread": round(gap, 3), "heard": heard}
            if gap <= VOICES["max_misread"]:
                break
        return best


def save(path, take):
    audio = take["audio"]
    loud = float(np.sqrt(np.mean(audio ** 2))) or LOUDNESS
    audio = audio * (LOUDNESS / loud) ** .5
    audio = audio / max(1, np.abs(audio).max() / .97)
    path.parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(path, audio, take["rate"], format="MP3")


def lines_of(sc):
    return [[bare(t) for t in chosen(s["sentences"], CFG["sentences_per_step"])] for s in sc["steps"]]


def person_of(sc):
    return sc["character"]["appearance_tags"].split(",")[0]


def work(sc, record):
    """新しいモデル、変更された台詞、または不足した音声がある場面を返す。"""
    if person_of(sc) != "1girl":
        return []
    done = record.get("steps", {}) if (
        record.get("model") == MODEL and record.get("person") == person_of(sc)
    ) else {}
    return [i for i, two in enumerate(lines_of(sc), 1) if two
            and (done.get(f"{i:02d}", {}).get("text") != "".join(two)
                 or not (ROOT / "site" / done[f"{i:02d}"]["file"]).exists())]


def read_scene(speaker, sc, i):
    two, start = lines_of(sc)[i - 1], time.time()
    spoken = "\n".join(
        t if t[-1] in "？?！!。…" else t + "。" for t in two
    )
    emotion = VOICES["emotions"][sc["steps"][i - 1]["phase"]]
    take = speaker.say(
        spoken, sc["character"]["image_seed"] + i * 100, VOICES["tries"], **emotion
    )
    print(f"{sc['id']} {i:02d}: 読み違い {take['misread']}「{take['heard']}」（{time.time() - start:.0f}秒で作成）", flush=True)
    return take


def store(sc, record, record_path, i, take):
    file = f"voices/{sc['id']}/{i:02d}.mp3"
    save(ROOT / "site" / file, take)
    record["steps"][f"{i:02d}"] = {"file": file, "text": "".join(lines_of(sc)[i - 1]), "seconds": round(len(take["audio"]) / take["rate"], 2),
                                   "seed": take["seed"], "misread": take["misread"], **take["tone"]}
    record["steps"] = dict(sorted(record["steps"].items()))
    record_path.parent.mkdir(parents=True, exist_ok=True)
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", "utf-8")


def read_aloud(speaker, sc, record, record_path, todo):
    if record.get("model") != MODEL or record.get("person") != person_of(sc):
        record.clear()
        record.update(
            model=MODEL,
            person=person_of(sc),
            voice=VOICES["model"]["style"],
            steps={},
        )
    for i in todo:
        store(sc, record, record_path, i, read_scene(speaker, sc, i))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--only", help="この作品だけを読む")
    p.add_argument("--steps", type=int, nargs="*", help="この場面だけを読む（試すとき用）")
    p.add_argument("--minutes", type=float, default=60, help="これを過ぎたら次の作品には進まない")
    a = p.parse_args()
    begin, speaker, failed = time.time(), None, False
    for path in sorted((ROOT / "data/scenarios").glob("*.json"), reverse=True):
        sc = json.loads(path.read_text("utf-8"))
        if a.only and sc["id"] != a.only:
            continue
        record_path = ROOT / f"data/voices/{sc['id']}.json"
        record = json.loads(record_path.read_text("utf-8")) if record_path.exists() else {}
        todo = [i for i in work(sc, record) if not a.steps or i in a.steps]
        if not todo:
            continue
        if time.time() - begin > a.minutes * 60:
            print("時間切れ。続きは次の回で")
            break
        speaker = speaker or Speaker()
        speaker.deadline = time.time() + VOICES["minutes_per_work"] * 60
        try:
            read_aloud(speaker, sc, record, record_path, todo)
        except ValueError as e:  # この作品だけあきらめて、ほかの作品は続ける
            print(e, flush=True)
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
