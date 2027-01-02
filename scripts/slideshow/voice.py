"""台詞をK2-3481で読み上げ、Whisperで聞き取って、読み間違いがあれば読み直す。声のスタイルはNeutralだけなので、感情は話速、抑揚、補助文（assist_text）で付ける。"""
import argparse
import difflib
import json
import pathlib
import re

import librosa
import numpy as np
import pyopenjtalk
import soundfile
import torch
from faster_whisper import WhisperModel
from huggingface_hub import hf_hub_download
from style_bert_vits2.constants import Languages
from style_bert_vits2.nlp import bert_models
from style_bert_vits2.tts_model import TTSModel

from template import EMOTIONS, ROOT

VOICES = json.loads((ROOT / "config/voices.json").read_text("utf-8"))
MODEL, TRIES, MAX_MISREAD = VOICES["model"], VOICES["tries"], VOICES["max_misread"]
LOUDNESS = 0.09


def load_voice():
    bert_models.load_model(Languages.JP, MODEL["bert_model"], device_map="cpu")
    bert_models.load_tokenizer(Languages.JP, MODEL["bert_model"])
    folder = "model_assets/" + MODEL["repo"].split("/")[1]
    weight, config, style = (pathlib.Path(hf_hub_download(MODEL["repo"], f"{folder}/{f}")) for f in (MODEL["file"], "config.json", "style_vectors.npy"))
    tts = TTSModel(model_path=weight, config_path=config, style_vec_path=style, device="cpu")
    tts.load()
    return tts


def reading(text):
    return re.sub(r"[^ァ-ヴー]", "", pyopenjtalk.g2p(text, kana=True))


def gap(text, heard):
    """読みの違いの割合（0なら台詞のとおり）。漢字とかなの書き方の違いは数えない。"""
    return 1 - difflib.SequenceMatcher(None, reading(text), reading(heard), autojunk=False).ratio()


def read_aloud(tts, ears, text, emotion, seed):
    """読み間違いが許せる範囲になるまで読み直し、いちばん正しいものを返す。"""
    best = None
    for n in range(TRIES):
        audio, rate = speak(tts, text, emotion, seed + n * 100)
        heard = "".join(s.text for s in ears.transcribe(librosa.resample(audio, orig_sr=rate, target_sr=16000), language="ja")[0])
        miss = gap(text, heard)
        print(f"  {n + 1}回目: 読み違い{miss:.2f}「{heard}」", flush=True)
        if best is None or miss < best[2]:
            best = audio, rate, miss, heard
        if miss <= MAX_MISREAD:
            break
    return best


def speak(tts, text, emotion, seed):
    e = EMOTIONS[emotion]
    torch.manual_seed(seed)
    rate, pcm = tts.infer(text=text if text[-1] in "。？！…" else text + "。", language=Languages.JP, style=MODEL["style"],
                          length=e["length"], sdp_ratio=e["sdp_ratio"], intonation_scale=e["intonation_scale"],
                          assist_text=e["assist"], assist_text_weight=0.6, use_assist_text=True)
    audio = np.asarray(pcm).astype(np.float32) / 32768
    audio, _ = librosa.effects.trim(audio, top_db=45)
    loud = float(np.sqrt(np.mean(audio ** 2))) or LOUDNESS
    audio = audio * (LOUDNESS / loud) ** .7
    return audio / max(1, np.abs(audio).max() / .97), rate


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    out = pathlib.Path(ap.parse_args().work)
    work = json.loads((out / "work.json").read_text("utf-8"))
    tts, ears = load_voice(), WhisperModel("small", device="cpu", compute_type="int8")
    for s in work["slides"]:
        if not s["line"]:
            continue
        audio, rate, miss, heard = read_aloud(tts, ears, s["line"], s["emotion"], work["seed"] + s["slide"])
        soundfile.write(out / f"{s['slide']:02d}.wav", audio, rate)
        s["voice_seconds"] = round(len(audio) / rate, 2)
        s["misread"], s["heard"] = round(miss, 3), heard
        if miss > MAX_MISREAD:
            print(f"::warning::{s['slide']}枚目の読み上げを確かめてください。台詞「{s['line']}」、聞こえ方「{heard}」")
        print(f"{s['slide']}枚目 {s['emotion']} {s['voice_seconds']}秒 {s['line']}", flush=True)
    (out / "work.json").write_text(json.dumps(work, ensure_ascii=False, indent=2) + "\n", "utf-8")


if __name__ == "__main__":
    main()
