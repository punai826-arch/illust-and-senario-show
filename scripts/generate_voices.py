"""まだ声の付いていない場面を、Irodori-TTS v5で読み上げる。

1. 女性の声を、言葉の指定から1つ作る（data/voices/<作品>.mp3）。気質の決まった題材はそれに合わせ、
   ほかの題材は、揺れの少ない声（default_voices）から人物ごとに選ぶ。
   男性のような低い声ができることがあるので、高さを測り、範囲（pitch_hz）の外なら作り直す。
2. その声を手本に渡し、全場面を同じ人の声で読む。話し方は場面ごとの気持ちに合わせる（config/voices.json）。
3. 抑揚を測り、声が揺れすぎたり文末が下がりすぎたりした場面は読み直す（scripts/prosody.py）。
   読み直しても外れる場面が多い作品は、手本の声が合っていないので、手本から作り直す。
4. 読み上げを文字に起こし、台詞と読みが違えば別の乱数で読み直す。いちばん近いものを使う。

記録はシナリオとは別の data/voices/<作品>.json に置く（イラスト生成と同時に動いても衝突しないように）。
台詞を書き直した場面は、次の実行で読み直す。
"""
import argparse
import difflib
import json
import pathlib
import re
import shutil
import tempfile
import time

import librosa
import numpy as np
import pyopenjtalk
import soundfile
from faster_whisper import WhisperModel
from irodori_tts.inference_runtime import InferenceRuntime, RuntimeKey, SamplingRequest, download_hf_checkpoint

from lines import bare, chosen
from prosody import measure, sample_excess, scene_excess, work_excess

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "config/settings.json").read_text("utf-8"))
VOICES = json.loads((ROOT / "config/voices.json").read_text("utf-8"))
MODEL = "Aratako/Irodori-TTS-v5-Small"
LOUDNESS = 0.09  # 場面ごとの音量の差を、この大きさへ半分だけ寄せる（強弱は残す）

SLIGHT = .05  # 範囲からの外れがこれ以下なら、声が合わない場面としては数えない


def reading(text):
    return re.sub(r"[^ァ-ヴー]", "", pyopenjtalk.g2p(text, kana=True))


class Speaker:
    deadline = float("inf")  # これを過ぎたら作り直しをやめ、手元のいちばん良いものを使う

    def __init__(self):
        self.tts = InferenceRuntime.from_key(RuntimeKey(checkpoint=download_hf_checkpoint(MODEL), model_device="cpu"))
        self.ears = WhisperModel("small", device="cpu", compute_type="int8")

    def misread(self, audio, rate, text):
        """読みの違いの割合（0なら台詞のとおり）。"""
        heard = "".join(s.text for s in self.ears.transcribe(librosa.resample(audio, orig_sr=rate, target_sr=16000), language="ja")[0])
        return 1 - difflib.SequenceMatcher(None, reading(text), reading(heard), autojunk=False).ratio(), heard

    def say(self, spoken, plain, seed, tries, sample=False, **voice):
        """何度か読ませ、いちばん良いものを返す。手本（sample）では声の高さも見る。"""
        best = None
        for n in range(tries):
            if n and time.time() > self.deadline:
                break
            out = self.tts.synthesize(SamplingRequest(text=spoken, seed=seed + n, num_steps=VOICES["steps"], **voice))
            audio, _ = librosa.effects.trim(out.audio.squeeze().numpy(), top_db=45)
            gap, heard = self.misread(audio, out.sample_rate, plain)
            tone = measure(audio, out.sample_rate)
            low, high = VOICES["pitch_hz"]
            wrong_hz = max(0, low - tone["hz"], tone["hz"] - high) if sample else 0
            off = wrong_hz + (sample_excess if sample else scene_excess)(tone)
            print(f"  試し{n + 1}: {tone}、外れ {off}、読み違い {gap:.3f}", flush=True)
            misread = max(0, gap - VOICES["max_misread"])
            if best is None or (off + misread * 5, gap) < best["rank"]:
                best = {"rank": (off + misread * 5, gap), "off": off, "wrong_hz": wrong_hz, "tone": tone, "audio": audio, "rate": out.sample_rate,
                        "seed": seed + n, "misread": round(gap, 3), "heard": heard}
            if not off and not misread:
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


def same_person(sc, record):
    return record.get("person") == person_of(sc) and record.get("image_seed") == sc["character"]["image_seed"]


def caption_of(sc):
    names = VOICES["default_voices"]
    return VOICES["voice"].get(sc["theme"]["id"]) or VOICES["voice"][names[sc["character"]["image_seed"] % len(names)]]


def work(sc, record):
    """声の足りない場面の番号。人物が変わった作品は、手本の声から全部作り直す。女性の声だけを用意しているので、男性の作品は読まない。"""
    if person_of(sc) != "1girl":
        return []
    done = record.get("steps", {}) if same_person(sc, record) else {}
    return [i for i, two in enumerate(lines_of(sc), 1)
            if done.get(f"{i:02d}", {}).get("text") != "".join(two) or not (ROOT / "site" / done[f"{i:02d}"]["file"]).exists()]


def make_sample(speaker, sc, seed):
    person = sc["character"]
    caption = caption_of(sc)
    text = VOICES["sample"]["text"].format(pronoun=person["pronoun"])
    take = speaker.say(text, re.sub(r"\[.*?\]", "", text), seed, VOICES["sample_tries"], sample=True,
                       voice_caption=caption, style_caption=VOICES["sample"]["style"])
    if take["wrong_hz"]:
        raise ValueError(f"{sc['id']}: 女性の高さの声ができなかった（{take['tone']['hz']}Hz）。config/voices.json の言葉を見直す")
    return take, {"model": MODEL, "person": person_of(sc), "image_seed": person["image_seed"], "voice": caption, "sample_seed": take["seed"], "hz": take["tone"]["hz"]}


def read_scene(speaker, sc, sample, i):
    two, how, start = lines_of(sc)[i - 1], VOICES["delivery"][str(len(sc["steps"]))][i - 1], time.time()
    # 文の切れ目で息をつがせる。「。」がないと2文がつながって読まれる
    spoken = how["tag"] + "[pause]".join(t if t[-1] in "？?！!。…" else t + "。" for t in two)
    take = speaker.say(spoken, "".join(two), sc["character"]["image_seed"] + i * 100, VOICES["tries"],
                       ref_wav=str(sample), style_caption=how["style"].format(**sc["theme"]))
    print(f"{sc['id']} {i:02d}: 外れ {take['off']}、読み違い {take['misread']}「{take['heard']}」（{time.time() - start:.0f}秒で作成）", flush=True)
    return take


def store(sc, record, record_path, i, take):
    file = f"voices/{sc['id']}/{i:02d}.mp3"
    save(ROOT / "site" / file, take)
    record["steps"][f"{i:02d}"] = {"file": file, "text": "".join(lines_of(sc)[i - 1]), "seconds": round(len(take["audio"]) / take["rate"], 2),
                                   "seed": take["seed"], "misread": take["misread"], **take["tone"]}
    record["steps"] = dict(sorted(record["steps"].items()))
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", "utf-8")


def read_aloud(speaker, sc, record, record_path, todo):
    sample = ROOT / f"data/voices/{sc['id']}.mp3"
    if sample.exists() and same_person(sc, record):  # 声が決まっている作品の、足りない場面だけを読む
        for i in todo:
            store(sc, record, record_path, i, read_scene(speaker, sc, sample, i))
        return
    # 新しい作品は、手本の声を変えながら、抑揚が範囲に収まる声を探す。収まらなければ、いちばん近いものを使う
    best, seed = None, sc["character"]["image_seed"]
    allowed = int(len(sc["steps"]) * VOICES["max_off_share"])  # 外れてもよい場面の数。6場面なら1、10場面なら2
    for n in range(VOICES["voices"]):
        if n and time.time() > speaker.deadline:
            break
        voice, info = make_sample(speaker, sc, seed)
        seed, takes = voice["seed"] + 1, {}
        with tempfile.TemporaryDirectory() as d:
            trial = pathlib.Path(d) / "sample.mp3"
            save(trial, voice)
            for i in todo:
                takes[i] = read_scene(speaker, sc, trial, i)
                if sum(t["off"] > SLIGHT for t in takes.values()) > allowed:
                    break  # この手本は合わない
        whole = len(takes) == len(todo)
        off = work_excess([t["tone"] for t in takes.values()])
        good = whole and not off and sum(t["off"] > SLIGHT for t in takes.values()) <= allowed
        print(f"{sc['id']}: 手本{n + 1}は{'採用' if good else '不採用'}（作品全体の外れ {off}、{len(takes)}場面まで）", flush=True)
        if best is None or (not whole, off) < best[0]:
            best = ((not whole, off), voice, info, takes)
        if good:
            break
    _, voice, info, takes = best
    shutil.rmtree(ROOT / f"site/voices/{sc['id']}", ignore_errors=True)  # 前の人物の声を残さない
    save(sample, voice)
    record.clear()
    record.update(info, steps={})
    for i in todo:
        store(sc, record, record_path, i, takes.get(i) or read_scene(speaker, sc, sample, i))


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
        except (ValueError, KeyError) as e:  # この作品だけあきらめて、ほかの作品は続ける
            print(f"{sc['id']}: {e!r}", flush=True)
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
