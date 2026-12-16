# -*- coding: utf-8 -*-
"""能量弧线/鼓点/段落细查"""
import numpy as np, librosa, scipy.signal as ss, json

BGM = r"D:\Project\storm-journey\dist\audio\bgm.mp3"
y, sr = librosa.load(BGM, sr=22050, mono=True)
dur = len(y)/sr
hop = 512
t = librosa.times_like(librosa.feature.rms(y=y, hop_length=hop)[0], sr=sr, hop_length=hop)
rms = librosa.feature.rms(y=y, hop_length=hop)[0]
b,a = ss.butter(4, 150/(sr/2), btype='low'); ylow = ss.filtfilt(b,a,y)
rmslow = librosa.feature.rms(y=ylow, hop_length=hop)[0]
oenv = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
ot = librosa.times_like(oenv, sr=sr, hop_length=hop)
harm, perc = librosa.effects.hpss(y)
rp = librosa.feature.rms(y=perc, hop_length=hop)[0]
rh = librosa.feature.rms(y=harm, hop_length=hop)[0]

def binmean(v, tt, t0, t1):
    m = (tt>=t0)&(tt<t1)
    return float(np.mean(v[m])) if m.any() else 0.0

print("4s bins: start  rmsDB  lowDB  percRatio  onsetRate")
prev=None
for t0 in np.arange(0, dur, 4):
    t1=min(t0+4,dur)
    r=binmean(rms,t,t0,t1); rl=binmean(rmslow,t,t0,t1)
    pr=binmean(rp,t,t0,t1)/(binmean(rh,t,t0,t1)+1e-9)
    on=float(np.sum(oenv[(ot>=t0)&(ot<t1)]>np.mean(oenv)*1.5))
    db=20*np.log10(r+1e-9); dbl=20*np.log10(rl+1e-9)
    mark=''
    if prev is not None and db-prev>3: mark=' <== JUMP'
    print(f"{t0:6.1f}  {db:6.1f}  {dbl:6.1f}  {pr:5.2f}  {on:4.0f}{mark}")
    prev=db

# 局部速度稳定性
tg = librosa.feature.tempogram(y=y, sr=sr, hop_length=hop)
ac = librosa.feature.tempo(y=y, sr=sr, hop_length=hop, aggregate=None)
at = librosa.times_like(ac, sr=sr, hop_length=hop)
print("\nlocal tempo (8s bins):")
for t0 in np.arange(0, dur, 8):
    m=(at>=t0)&(at<min(t0+8,dur))
    if m.any(): print(f"{t0:6.1f}  {np.median(ac[m]):6.1f}")

# 前12秒精细 onset（秒, 强度）用于开头卡点
print("\nstrong onsets 0-12s:")
pk = librosa.onset.onset_detect(onset_envelope=oenv, sr=sr, hop_length=hop, units='time', backtrack=False)
st = oenv[np.clip(librosa.time_to_frames(pk, sr=sr, hop_length=hop),0,len(oenv)-1)]
for p,s in zip(pk,st):
    if p<12: print(f"  {p:6.3f}  {s:6.2f}")