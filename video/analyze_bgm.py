# -*- coding: utf-8 -*-
"""BGM 节拍/结构分析：BPM、重拍秒数、段落、调性，输出 JSON + 摘要。"""
import json, sys
import numpy as np
import librosa

BGM = r"D:\Project\storm-journey\dist\audio\bgm.mp3"
OUT = r"D:\软创赛\QiJianQianNian\video\analysis\bgm_analysis.json"

sr = 22050
y, sr = librosa.load(BGM, sr=sr, mono=True)
dur = len(y) / sr

# 起始静音
_, trim_idx = librosa.effects.trim(y, top_db=40)
start_silence = trim_idx[0] / sr

hop = 512
oenv = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
tempo, beats = librosa.beat.beat_track(y=y, sr=sr, hop_length=hop, units='time', trim=False)
tempo = float(np.atleast_1d(tempo)[0])

# 低频（鼓/贝斯）能量包络，用于判定小节重拍相位
y_low = librosa.effects.preemphasis(y)  # placeholder replaced below
import scipy.signal as ss
b, a = ss.butter(4, 150 / (sr / 2), btype='low')
y_low = ss.filtfilt(b, a, y)
low_env = librosa.onset.onset_strength(y=y_low, sr=sr, hop_length=hop)
o_times = librosa.times_like(oenv, sr=sr, hop_length=hop)

def env_at(t, env):
    return np.interp(t, o_times, env)

# 4/4 假设下选重拍相位：低频 onset + 全频 onset 加权
scores = []
for phase in range(4):
    bt = beats[phase::4]
    s = 0.7 * env_at(bt, low_env).sum() + 0.3 * env_at(bt, oenv).sum()
    scores.append(float(s))
phase = int(np.argmax(scores))
downbeats = beats[phase::4]

# 段落分割（chroma + MFCC 凝聚聚类）
chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=hop)
mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13, hop_length=hop)
F = np.vstack([librosa.util.normalize(chroma, axis=0), librosa.util.normalize(mfcc, axis=0)])
k = 7
labels = librosa.segment.agglomerative(F, k)
bound_frames = librosa.segment.boundary_detection(labels) if hasattr(librosa.segment, 'boundary_detection') else None
seg_bounds = [0.0]
for i in range(1, len(labels)):
    if labels[i] != labels[i - 1]:
        seg_bounds.append(float(librosa.frames_to_time(i, sr=sr, hop_length=hop)))
seg_bounds.append(dur)
# 合并过短段 (<6s)
merged = [seg_bounds[0]]
for t in seg_bounds[1:]:
    if t - merged[-1] >= 6.0:
        merged.append(t)
if dur - merged[-1] > 1:
    merged.append(dur)
else:
    merged[-1] = dur

rms = librosa.feature.rms(y=y, hop_length=hop)[0]
cent = librosa.feature.spectral_centroid(y=y, sr=sr, hop_length=hop)[0]
flat = librosa.feature.spectral_flatness(y=y, hop_length=hop)[0]
t_axis = librosa.times_like(rms, sr=sr, hop_length=hop)

segments = []
for i in range(len(merged) - 1):
    t0, t1 = merged[i], merged[i + 1]
    m = (t_axis >= t0) & (t_axis < t1)
    low_m = (o_times >= t0) & (o_times < t1)
    segments.append({
        'start': round(t0, 2), 'end': round(t1, 2),
        'rms_db': round(float(20 * np.log10(np.mean(rms[m]) + 1e-9)), 1),
        'centroid_hz': round(float(np.mean(cent[m])), 0),
        'low_onset': round(float(np.mean(low_env[low_m])), 2),
        'flatness': round(float(np.mean(flat[m])), 4),
    })

# 调性估计（Krumhansl 模板）
maj = np.array([6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88])
minr = np.array([6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17])
cm = chroma.mean(axis=1)
best = None
for tonic in range(12):
    for name, prof in (('major', maj), ('minor', minr)):
        r = float(np.corrcoef(cm, np.roll(prof, tonic))[0, 1])
        if best is None or r > best[0]:
            best = (r, tonic, name)
names = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
key = f"{names[best[1]]} {best[2]}"

# 三种倍速
rates = {}
for r in (1.0, 0.95, 0.9):
    rates[str(r)] = {
        'duration_s': round(dur / r, 2),
        'bpm': round(tempo * r, 2),
        'first_downbeats_s': [round(float(t / r), 3) for t in downbeats[:16]],
    }

result = {
    'file': BGM, 'duration_s': round(dur, 3), 'start_silence_s': round(float(start_silence), 3),
    'bpm': round(tempo, 2), 'beat_interval_s': round(60 / tempo, 4),
    'beats_s': [round(float(t), 3) for t in beats],
    'downbeat_phase': phase, 'downbeats_s': [round(float(t), 3) for t in downbeats],
    'downbeat_phase_scores': [round(s, 2) for s in scores],
    'key_estimate': key, 'key_corr': round(best[0], 3),
    'segments': segments, 'rates': rates,
}
import os
os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(result, f, ensure_ascii=False, indent=1)

print(f"duration={dur:.2f}s  start_silence={start_silence:.2f}s  BPM={tempo:.2f}  beat={60/tempo:.3f}s  key={key}")
print(f"downbeat phase={phase} scores={[round(s,1) for s in scores]}")
print("first 12 downbeats:", [round(float(t),2) for t in downbeats[:12]])
print("first 20 beats:", [round(float(t),2) for t in beats[:20]])
print("segments:")
for s in segments:
    print(f"  {s['start']:7.2f}-{s['end']:7.2f}  rms={s['rms_db']:6.1f}dB  centroid={s['centroid_hz']:6.0f}Hz  lowOnset={s['low_onset']:5.2f}  flat={s['flatness']}")
print("rates:", json.dumps(rates, ensure_ascii=False))