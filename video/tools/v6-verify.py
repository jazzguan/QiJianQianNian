"""Check video timing, detect possible flashes and compare sampled audio with the master WAV."""
import json
import sys
version = next((v for v in ("v13", "v12", "v11", "v10", "v9", "v8", "v7") if "--"+v in sys.argv), "v6")
import subprocess
import wave
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np
from scipy.signal import correlate

root = Path(__file__).resolve().parents[1]
timeline = "v10" if version in ("v11", "v12", "v13") else version
plan = json.loads((root / f'remotion/src/{timeline}/plan.json').read_text('utf-8'))
full = root / f'out/qijianqiannian_{version}.mp4'
ff = imageio_ffmpeg.get_ffmpeg_exe()
frames, fps = 5284, 30
with wave.open(str(root / 'remotion/public/audio/bgm.wav'), 'rb') as track:
    rate = track.getframerate()
    assert (rate, track.getnchannels(), track.getsampwidth()) == (44100, 2, 2)
    wav = np.frombuffer(track.readframes(track.getnframes()), dtype='<i2').reshape(-1, 2).mean(axis=1)


def check(path, start, count):
    cap = cv2.VideoCapture(str(path))
    assert cap.isOpened(), path
    assert (int(cap.get(cv2.CAP_PROP_FRAME_COUNT)), cap.get(cv2.CAP_PROP_FPS),
            cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == (count, fps, 1920, 1080), path
    cap.release()
    pcm = subprocess.check_output([ff, '-loglevel', 'error', '-i', str(path), '-vn',
                                   '-ac', '1', '-ar', str(rate), '-f', 's16le', '-'])
    audio = np.frombuffer(pcm, dtype='<i2').astype(float)
    assert abs(len(audio) - count * rate // fps) < rate / fps, path
    offsets, scores = [], []
    for t in range(1, count // fps - 1, 5):
        pos = t * rate
        origin = pos + start * rate // fps
        a, ref = audio[pos:pos+rate], wav[origin:origin+rate]
        corr = correlate(a, ref, method='fft')
        j = int(np.argmax(corr))
        offsets.append(abs(j - len(ref) + 1))
        scores.append(corr[j] / (np.linalg.norm(a) * np.linalg.norm(ref)))
    print(f'{path.name}: {count} frames, max lag {max(offsets)} samples, min correlation {min(scores):.4f}', flush=True)
    assert max(offsets) < 100 and min(scores) > .96, path


for i, (key, start) in enumerate(plan):
    end = plan[i+1][1] if i+1 < len(plan) else frames
    check(root / f'out/{version}/{key}.mp4', start, end - start)
if version == "v8":
    check(root / 'out/v8/03-04-reconstruction.mp4', plan[2][1], plan[4][1] - plan[2][1])
if version == "v9":
    check(root / 'out/v9/05-06-reconstruction.mp4', plan[4][1], plan[6][1] - plan[4][1])
if timeline == "v10":
    check(root / f'out/{version}/opening.mp4', 0, plan[3][1])
    check(root / f'out/{version}/reconstruction.mp4', plan[3][1], plan[5][1] - plan[3][1])
check(full, 0, frames)
cap = cv2.VideoCapture(str(full))
changes, flat = [], []
previous = None
for j in range(frames):
    ok, img = cap.read()
    assert ok, j
    small = cv2.resize(img, (176, 99), interpolation=cv2.INTER_AREA)
    if small.std() < 7:
        flat.append(j)
    if previous is not None:
        changes.append(cv2.absdiff(previous, small).mean())
    previous = small
assert not cap.read()[0]
cap.release()
flashes = [i+1 for i in range(len(changes)-1) if min(changes[i], changes[i+1]) > 30]
print('Decoded', frames, 'frames. Inspect low contrast:', flat[:50], 'possible flashes:', flashes[:50])
