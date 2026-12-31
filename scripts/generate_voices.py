"""まだ声の付いていない場面を、Irodori-TTS v5で読み上げる。

1. 題材ごとの気質に合う女性の声を、言葉の指定から1つ作る（data/voices/<作品>.mp3）。
   男性のような低い声ができることがあるので、高さを測り、範囲（pitch_hz）の外なら作り直す。
2. その声を手本に渡し、10場面を同じ人の声で読む。話し方は場面ごとの気持ちに合わせる（config/voices.json）。
3. 読み上げを文字に起こし、台詞と読みが違えば別の乱数で読み直す。いちばん近いものを使う。

記録はシナリオとは別の data/voices/<作品>.json に置く（イラスト生成と同時に動いても衝突しないように）。
台詞を書き直した場面は、次の実行で読み直す。
"""
import argparse
import difflib
import json
import pathlib
import re
import time

import librosa
import numpy as np
import pyopenjtalk
import soundfile
from faster_whisper import WhisperModel
from irodori_tts.inference_runtime import InferenceRuntime, RuntimeKey, SamplingRequest, download_hf_checkpoint

from lines import bare, chosen

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/settings.json").read_text("utf-8"))
VOICES = json.loads((ROOT / "config/voices.json").read_text("utf-8"))
MODEL = "Aratako/Irodori-TTS-v5-Small"
LOUDNESS = 0.09  # 場面ごとの音量の差を、この大きさへ半分だけ寄せる（強弱は残す）


def reading(text):
    return re.sub(r"[^ァ-ヴー]", "", pyopenjtalk.g2p(text, kana=True))


def pitch(audio, rate):
    """声の高さ（Hz、真ん中の値）。"""
    return float(np.nanmedian(librosa.pyin(librosa.resample(audio, orig_sr=rate, target_sr=16000), fmin=70, fmax=500, sr=16000)[0]))


class Speaker:
    def __init__(self):
        self.tts = InferenceRuntime.from_key(RuntimeKey(checkpoint=download_hf_checkpoint(MODEL), model_device="cpu"))
        self.ears = WhisperModel("small", device="cpu", compute_type="int8")

    def misread(self, audio, rate, text):
        """読みの違いの割合（0なら台詞のとおり）。"""
        heard = "".join(s.text for s in self.ears.transcribe(librosa.resample(audio, orig_sr=rate, target_sr=16000), language="ja")[0])
        return 1 - difflib.SequenceMatcher(None, reading(text), reading(heard), autojunk=False).ratio(), heard

    def say(self, spoken, plain, seed, tries, span=None, **voice):
        best = None
        for n in range(tries):
            out = self.tts.synthesize(SamplingRequest(text=spoken, seed=seed + n, num_steps=VOICES["steps"], **voice))
            audio = out.audio.squeeze().numpy()
            audio, _ = librosa.effects.trim(audio, top_db=45)
            gap, heard = self.misread(audio, out.sample_rate, plain)
            hz = pitch(audio, out.sample_rate)
            off = max(0, span[0] - hz, hz - span[1]) if span and hz == hz else 0 if not span else 999  # 範囲からのずれ
            print(f"  試し{n + 1}: {hz:.0f}Hz、読み違い {gap:.3f}", flush=True)
            if best is None or (off, gap) < (best["off"], best["misread"]):
                best = {"off": off, "hz": round(hz) if hz == hz else None, "audio": audio, "rate": out.sample_rate, "seed": seed + n, "misread": round(gap, 3), "heard": heard}
            if not off and gap <= VOICES["max_misread"]:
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
    """声の足りない場面の番号。人物の性別が変わった作品は、手本の声から全部作り直す。女性の声だけを用意しているので、男性の作品は読まない。"""
    if person_of(sc) != "1girl":
        return []
    done = record.get("steps", {}) if record.get("person") == person_of(sc) else {}
    return [i for i, two in enumerate(lines_of(sc), 1)
            if done.get(f"{i:02d}", {}).get("text") != "".join(two) or not (ROOT / "site" / done[f"{i:02d}"]["file"]).exists()]


def read_aloud(speaker, sc, record, record_path, todo):
    person, seed, theme = sc["character"], sc["character"]["image_seed"], sc["theme"]
    sample = ROOT / f"data/voices/{sc['id']}.mp3"
    if not sample.exists() or record.get("person") != person_of(sc):
        caption = VOICES["voice"][theme["id"]]
        text = VOICES["sample"]["text"].format(pronoun=person["pronoun"])
        take = speaker.say(text, re.sub(r"\[.*?\]", "", text), seed, VOICES["sample_tries"], VOICES["pitch_hz"],
                           voice_caption=caption, style_caption=VOICES["sample"]["style"])
        if take["off"]:
            raise ValueError(f"{sc['id']}: 人物に合う高さの声ができなかった（{take['hz']}Hz）。config/voices.json の言葉を見直す")
        save(sample, take)
        record.update(model=MODEL, person=person_of(sc), voice=caption, sample_seed=take["seed"], hz=take["hz"], steps={})
        print(f"{sc['id']}: 声を作成。読み違い {take['misread']}", flush=True)
    for i in todo:
        two, how, start = lines_of(sc)[i - 1], VOICES["delivery"][i - 1], time.time()
        text = "".join(two)
        # 文の切れ目で息をつがせる。「。」がないと2文がつながって読まれる
        spoken = how["tag"] + "[pause]".join(t if t[-1] in "？?！!。…" else t + "。" for t in two)
        take = speaker.say(spoken, text, seed + i * 100, VOICES["tries"], ref_wav=str(sample), style_caption=how["style"].format(**theme))
        file = f"voices/{sc['id']}/{i:02d}.mp3"
        save(ROOT / "site" / file, take)
        record["steps"][f"{i:02d}"] = {"file": file, "text": text, "seconds": round(len(take["audio"]) / take["rate"], 2),
                                       "seed": take["seed"], "misread": take["misread"]}
        record["steps"] = dict(sorted(record["steps"].items()))
        record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", "utf-8")
        print(f"{sc['id']} {i:02d}: {record['steps'][f'{i:02d}']['seconds']}秒、読み違い {take['misread']}「{take['heard']}」（{time.time() - start:.0f}秒で作成）", flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--only", help="この作品だけを読む")
    p.add_argument("--steps", type=int, nargs="*", help="この場面だけを読む（試すとき用）")
    p.add_argument("--minutes", type=float, default=100, help="これを過ぎたら次の作品には進まない")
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
        try:
            read_aloud(speaker, sc, record, record_path, todo)
        except ValueError as e:  # この作品だけあきらめて、ほかの作品は続ける
            print(e, flush=True)
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
