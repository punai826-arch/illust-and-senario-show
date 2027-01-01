"""読み上げの抑揚を測る（記録用）。

sway: 声の高さが動く速さ（半音/秒）。大きいと、細かく揺れて芝居がかって聞こえる
spread: 声の高さの散らばり（半音）
ending: 2つの文の文末の高さ（作品の真ん中の高さから何半音か）。低いと、文末が落ちすぎて聞こえる
"""
import librosa
import numpy as np

FRAMES = 20  # 0.2秒。文末として見る長さ


def measure(audio, rate):
    f0 = librosa.pyin(librosa.resample(audio, orig_sr=rate, target_sr=16000), fmin=70, fmax=500, sr=16000,
                      frame_length=1024, hop_length=160)[0]
    if np.isnan(f0).all():
        return {"hz": 0, "sway": 99.0, "spread": 99.0, "ending": -99.0}
    middle = float(np.nanmedian(f0))
    tone = 12 * np.log2(f0 / middle)
    tone[np.abs(tone) > 9] = np.nan  # 高さの読み取り間違い（1オクターブずれ）を除く
    step = np.abs(np.diff(tone))
    voiced = np.flatnonzero(~np.isnan(tone))
    # 2文の切れ目は、真ん中あたりでいちばん長く声が途切れる所
    gaps = [(voiced[k + 1] - voiced[k], k) for k in range(len(voiced) - 1) if .2 < voiced[k] / len(tone) < .85]
    cut = max(gaps)[1] if gaps else len(voiced) - 1
    ends = [np.median(tone[voiced[max(0, cut + 1 - FRAMES):cut + 1]]), np.median(tone[voiced[-FRAMES:]])]
    return {"hz": round(middle), "sway": round(float(np.nanmean(step[~np.isnan(step) & (step < 3)])) * 100, 1),
            "spread": round(float(np.nanstd(tone)), 2), "ending": round(float(np.mean(ends)), 2)}
