# -*- coding: utf-8 -*-
"""开场样片渲染：0-13.5s，0.9x 卡点，1920x1080@30。
所有切镜/文字/特效钉在实测重拍上；配套合成音效；ffmpeg 编码。"""
import json, math, os, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
import soundfile as sf
import imageio_ffmpeg

ROOT = r"D:\软创赛\QiJianQianNian\video"
FRAMES = os.path.join(ROOT, "frames")
os.makedirs(FRAMES, exist_ok=True)
W, H, FPS = 1920, 1080, 30
DUR = 13.5
N = int(DUR * FPS)
BW, BH = 2074, 1166  # 1.08x 超采样底图

INK = (11, 14, 19); GOLD = (201, 162, 39); MOON = (242, 239, 233)
EN_COLOR = (172, 167, 156)

ana = json.load(open(os.path.join(ROOT, "analysis", "bgm_analysis.json"), encoding="utf-8"))
beats = [t / 0.9 for t in ana["beats_s"]]
downs = [t / 0.9 for t in ana["downbeats_s"]]

# ---------- 事件表（全部落在实测拍点上） ----------
T = {
    "cutA": downs[0],          # 0.439 第一记重拍：画面切入
    "streak": 1.522,           # 强 onset：玻璃反光扫过
    "hook": downs[1],          # 2.606 主钩子大字
    "hookEN": 3.689,           # 强 onset：英文副题
    "cutB": downs[2],          # 4.773 切展柜
    "b1": 5.857,               # 拍点：一层玻璃，
    "b2": downs[3],            # 6.966 重拍：隔开千年。+金线
    "bEN": 8.023,              # 强 onset：英文
    "cutC": downs[4],          # 9.133 切照片卡片
    "collapse": 10.191,        # 强 onset：塌成一条线
    "cCN": downs[5],           # 11.300 重拍：照片，不会转身。
    "cEN": 11.842,             # 拍点：英文
}

def ease_out(x): return 1 - (1 - x) ** 3
def ease_in(x): return x ** 2.2
def clamp01(x): return max(0.0, min(1.0, x))
def prog(t, t0, d): return clamp01((t - t0) / d)

# ---------- 字体 ----------
def cn_font(size, weight="Black"):
    f = ImageFont.truetype(r"C:\Windows\Fonts\NotoSerifSC-VF.ttf", size)
    f.set_variation_by_name(weight); return f
EN = lambda s: ImageFont.truetype(r"C:\Windows\Fonts\georgiai.ttf", s)

def text_sprite(text, font, fill, tracking=0):
    widths = [font.getbbox(c)[2] - font.getbbox(c)[0] if c.strip() else font.getbbox("国")[2] // 2 for c in text]
    adv = [font.getlength(c) for c in text]
    w = int(sum(adv) + tracking * (len(text) - 1)) + 40
    h = int(font.size * 1.6)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 20
    for c, a in zip(text, adv):
        d.text((x, font.size * 0.18), c, font=font, fill=fill + (255,))
        x += a + tracking
    bbox = im.getbbox()
    return im.crop(bbox) if bbox else im

CN120 = cn_font(118); CN110 = cn_font(104)
SP_HOOK = text_sprite("你从未真正见过它。", CN120, MOON, 10)
SP_HOOK_EN = text_sprite("You've never really seen it.", EN(42), EN_COLOR, 2)
SP_B1 = text_sprite("一层玻璃，", CN110, MOON, 8)
SP_B2 = text_sprite("隔开千年。", CN110, MOON, 8)
SP_B_EN = text_sprite("A pane of glass. A thousand years apart.", EN(38), EN_COLOR, 2)
SP_C = text_sprite("照片，不会转身。", CN120, MOON, 10)
SP_C_EN = text_sprite("A photo can't turn around.", EN(42), EN_COLOR, 2)
SP_TAG = text_sprite("开场样片 · 0.9× · 110.7 BPM", cn_font(22, "Regular"), (120, 118, 112), 2)

def paste_sprite(canvas, sp, cx, cy, alpha=1.0, scale=1.0):
    if alpha <= 0: return
    w, h = sp.size
    if scale != 1.0:
        w, h = max(1, int(w * scale)), max(1, int(h * scale))
        sp = sp.resize((w, h), Image.LANCZOS)
    if alpha < 1.0:
        sp = sp.copy(); sp.putalpha(sp.getchannel("A").point(lambda v: int(v * alpha)))
    canvas.paste(sp, (int(cx - w / 2), int(cy - h / 2)), sp)

def slam(t, t0, d=0.16):
    p = prog(t, t0, d)
    return ease_out(p), 1.0 + 0.06 * (1 - ease_out(p))

# ---------- 素材与调色 ----------
photo = Image.open(r"D:\软创赛\QiJianQianNian\benchmark\simple-v1\inputs\P02-relief-meiping.jpg").convert("RGB")
photo = ImageEnhance.Contrast(photo).enhance(1.10)
photo = ImageEnhance.Color(photo).enhance(0.90)
ph = np.asarray(photo).astype(np.float32)
ph = np.clip((ph - 8) * 1.04, 0, 255)  # 压黑
ph[:, :, 2] = np.clip(ph[:, :, 2] * 1.03, 0, 255)  # 微冷
photo = Image.fromarray(ph.astype(np.uint8))
photo = photo.filter(ImageFilter.UnsharpMask(radius=2, percent=60))

def feather_mask(size, feather):
    m = Image.new("L", size, 255)
    d = ImageDraw.Draw(m)
    for i in range(feather):
        v = int(255 * i / feather)
        d.rectangle([i, i, size[0] - 1 - i, size[1] - 1 - i], outline=v)
    return m

# 底图背景（超采样尺寸）
def make_bg():
    y = np.linspace(0, 1, BH)[:, None]
    top = np.array([5, 7, 11]); mid = np.array([12, 15, 21]); bot = np.array([8, 10, 15])
    grad = np.where(y < 0.5, top + (mid - top) * (y / 0.5), mid + (bot - mid) * ((y - 0.5) / 0.5))
    bg = np.repeat(grad[:, None, :], BW, axis=1)
    yy, xx = np.mgrid[0:BH, 0:BW]
    r = np.sqrt(((xx - BW * 0.5) / (BW * 0.7)) ** 2 + ((yy - BH * 0.42) / (BH * 0.8)) ** 2)
    glow = np.clip(1 - r, 0, 1) ** 2 * 10
    bg[:, :, 0] += glow * 0.5; bg[:, :, 1] += glow * 0.8; bg[:, :, 2] += glow
    return Image.fromarray(np.clip(bg, 0, 255).astype(np.uint8))
BG = make_bg()

# Shot A 底图：腹部刻花特写
cropA = photo.crop((18, 175, 700, 562))  # ≈16:9
macroA = cropA.resize((BW, BH), Image.LANCZOS).filter(ImageFilter.UnsharpMask(radius=2, percent=80))
baseA = BG.copy(); baseA.paste(macroA, (0, 0))
baseA = Image.blend(baseA, BG, 0.0)
# 边缘融入黑暗
edge = Image.new("L", (BW, BH), 0)
de = ImageDraw.Draw(edge)
de.rectangle([0, 0, BW, BH], fill=255)
edge = edge.filter(ImageFilter.GaussianBlur(0))
fadeA = np.ones((BH, BW), np.float32)
fx = np.minimum(np.arange(BW), BW - 1 - np.arange(BW)) / 260
fy = np.minimum(np.arange(BH), BH - 1 - np.arange(BH)) / 200
fadeA = np.clip(np.minimum(fx[None, :], fy[:, None]), 0, 1) ** 1.5
arrA = np.asarray(baseA).astype(np.float32) * fadeA[:, :, None] + np.asarray(BG).astype(np.float32) * (1 - fadeA[:, :, None])
baseA = Image.fromarray(arrA.astype(np.uint8))

# Shot B 底图：展柜全景
baseB = BG.copy()
phB = photo.resize((778, 980), Image.LANCZOS)
px, py = (BW - 778) // 2, 96
# 地面倒影
refl = phB.transpose(Image.FLIP_TOP_BOTTOM).filter(ImageFilter.GaussianBlur(7))
ra = np.asarray(refl).astype(np.float32)
fadeR = np.linspace(0.16, 0, refl.size[1])[:, None, None]
bgarr = np.asarray(baseB).astype(np.float32)
ry0 = py + 980 + 6
if ry0 + refl.size[1] <= BH:
    bgarr[ry0:ry0 + refl.size[1], px:px + 778] = bgarr[ry0:ry0 + refl.size[1], px:px + 778] * (1 - fadeR) + ra * fadeR
baseB = Image.fromarray(np.clip(bgarr, 0, 255).astype(np.uint8))
fm = feather_mask(phB.size, 26)
baseB.paste(phB, (px, py), fm)
dB = ImageDraw.Draw(baseB, "RGBA")
# 展柜金框
dB.rectangle([px - 66, py - 40, px + 778 + 66, py + 980 + 26], outline=GOLD + (70,), width=2)
dB.rectangle([px - 58, py - 32, px + 778 + 58, py + 980 + 18], outline=(240, 238, 230, 22), width=1)
# 顶部射灯
spot = np.zeros((BH, BW), np.float32)
yy, xx = np.mgrid[0:BH, 0:BW]
cone = np.clip(1 - np.abs(xx - BW / 2) / (140 + yy * 0.55), 0, 1) * np.clip(1 - yy / BH, 0, 1) ** 1.6
spot = cone * 26
arrB = np.asarray(baseB).astype(np.float32)
arrB[:, :, 0] += spot * 0.9; arrB[:, :, 1] += spot; arrB[:, :, 2] += spot * 0.95
baseB = Image.fromarray(np.clip(arrB, 0, 255).astype(np.uint8))
# 静态玻璃斜反光（烘焙）
def streak_sprite(w, h, alpha):
    s = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(s)
    cx = w // 2
    for i in range(-w // 2, w // 2):
        v = int(alpha * math.exp(-((i) / (w * 0.16)) ** 2))
        d.line([(cx + i + h // 3, 0), (cx + i - h // 3, h)], fill=v)
    return s
STREAK = streak_sprite(420, 1500, 60)
def add_streak(img, x, alpha=1.0):
    a = STREAK.point(lambda v: int(v * alpha))
    layer = Image.new("RGB", STREAK.size, (235, 238, 240))
    img.paste(layer, (int(x) - 210, -160), a)
add_streak(baseB, BW * 0.30, 0.5)
add_streak(baseB, BW * 0.72, 0.35)

# Shot C 卡片
cardW, cardH = 430, 541
card = Image.new("RGBA", (cardW + 24, cardH + 24), (0, 0, 0, 0))
dc = ImageDraw.Draw(card)
dc.rectangle([12, 12, 12 + cardW, 12 + cardH], fill=(238, 236, 229, 255))
card.paste(photo.resize((cardW - 20, cardH - 20), Image.LANCZOS), (22, 22))
CARD = card
CARD2 = CARD.resize((CARD.size[0] * 2, CARD.size[1] * 2), Image.LANCZOS)

def find_coeffs(src, dst):
    M = []
    for (x, y), (X, Y) in zip(dst, src):
        M.append([x, y, 1, 0, 0, 0, -x * X, -x * Y])
        M.append([0, 0, 0, x, y, 1, -y * X, -y * Y])
    A = np.array(M, dtype=np.float64)
    B = np.array([c for p in src for c in p], dtype=np.float64)
    res = np.linalg.solve(A, B)
    return res.tolist()

# ---------- 全局叠加层 ----------
rng = np.random.default_rng(7)
PARTS = []
for i in range(70):
    PARTS.append(dict(x=rng.uniform(0, W), y=rng.uniform(0, H), v=rng.uniform(8, 26),
                      sway=rng.uniform(6, 22), ph=rng.uniform(0, 6.28), s=rng.uniform(1.2, 3.4), a=rng.uniform(0.10, 0.42)))
pspr = Image.new("L", (24, 24), 0)
dp = ImageDraw.Draw(pspr)
for r in range(12, 0, -1):
    dp.ellipse([12 - r, 12 - r, 12 + r, 12 + r], fill=int(255 * (1 - r / 12) ** 2))
yy, xx = np.mgrid[0:H, 0:W]
vig = 1 - 0.34 * np.clip(np.sqrt(((xx - W / 2) / (W * 0.72)) ** 2 + ((yy - H / 2) / (H * 0.72)) ** 2) - 0.35, 0, 1) ** 1.4
scrim = 1 - 0.42 * np.clip((yy - 700) / 380, 0, 1) ** 1.6

def zoom_crop(base, z):
    cw, ch = BW / z, BH / z
    x0, y0 = (BW - cw) / 2, (BH - ch) / 2
    return base.crop((int(x0), int(y0), int(x0 + cw), int(y0 + ch))).resize((W, H), Image.LANCZOS)

def draw_particles(img, t, alpha=1.0):
    from PIL import ImageChops
    layer = Image.new("L", (W, H), 0)
    for p in PARTS:
        y = (p["y"] - p["v"] * t) % (H + 60) - 30
        x = p["x"] + p["sway"] * math.sin(t * 0.5 + p["ph"])
        s = int(p["s"] * 4)
        sp = pspr.resize((s * 2, s * 2))
        sp = sp.point(lambda v: int(v * p["a"] * alpha * (0.7 + 0.3 * math.sin(t * 2 + p["ph"]))))
        x0, y0 = int(x) - s, int(y) - s
        region = layer.crop((x0, y0, x0 + sp.size[0], y0 + sp.size[1]))
        layer.paste(ImageChops.lighter(region, sp), (x0, y0))
    gold = Image.new("RGB", (W, H), GOLD)
    img.paste(gold, (0, 0), layer)

def moving_streak(img, t):
    p = prog(t, T["streak"] - 0.45, 1.1)
    if 0 < p < 1:
        x = -500 + (W + 1000) * ease_in(p) if p < 0.5 else -500 + (W + 1000) * p
        a = math.sin(p * math.pi)
        add_streak(img, x, a * 0.9)

def beat_dot(img, t):
    d = ImageDraw.Draw(img, "RGBA")
    near = min(beats, key=lambda b: abs(b - t))
    dt = t - near
    if 0 <= dt < 0.3:
        a = int(160 * (1 - dt / 0.3))
        is_down = any(abs(near - dd) < 0.02 for dd in downs)
        r = 7 if is_down else 4
        col = GOLD + (a,) if is_down else (150, 148, 140, a)
        d.ellipse([46 - r, H - 46 - r, 46 + r, H - 46 + r], fill=col)

# ---------- 逐帧 ----------
def render_frame(i):
    t = i / FPS
    if t < T["cutA"]:
        img = Image.new("RGB", (W, H), (3, 4, 6))
    elif t < T["cutB"]:
        z = 1.0 + 0.09 * prog(t, T["cutA"], T["cutB"] - T["cutA"])
        img = zoom_crop(baseA, z)
        moving_streak(img, t)
        a, s = slam(t, T["hook"])
        paste_sprite(img, SP_HOOK, W / 2, 812, a, s)
        paste_sprite(img, SP_HOOK_EN, W / 2, 936, ease_out(prog(t, T["hookEN"], 0.4)))
    elif t < T["cutC"]:
        z = 1.07 - 0.07 * ease_out(prog(t, T["cutB"], T["cutC"] - T["cutB"]))
        img = zoom_crop(baseB, z)
        a1, s1 = slam(t, T["b1"], 0.14)
        a2, s2 = slam(t, T["b2"])
        full = SP_B1.size[0] + 24 + SP_B2.size[0]
        x1 = W / 2 - full / 2 + SP_B1.size[0] / 2
        x2 = W / 2 + full / 2 - SP_B2.size[0] / 2
        paste_sprite(img, SP_B1, x1, 906, a1, s1)
        paste_sprite(img, SP_B2, x2, 906, a2, s2)
        up = prog(t, T["b2"] + 0.10, 0.30)
        if up > 0:
            d = ImageDraw.Draw(img, "RGBA")
            uw = int(SP_B2.size[0] * 0.62 * ease_out(up))
            ux = int(x2 - SP_B2.size[0] * 0.30)
            d.rectangle([ux, 972, ux + uw, 976], fill=GOLD + (210,))
        paste_sprite(img, SP_B_EN, W / 2, 1016, ease_out(prog(t, T["bEN"], 0.4)))
    else:
        img = BG.copy().resize((W, H), Image.LANCZOS)
        # 旋转卡片
        if t < T["collapse"]:
            th = ease_in(prog(t, T["cutC"], T["collapse"] - T["cutC"])) * (math.pi / 2 * 0.985)
        else:
            th = math.pi / 2 * 0.985 + 0.01 * math.sin((t - T["collapse"]) * 9)
        cw = max(3, int(CARD2.size[0] * abs(math.cos(th)) / 2))
        chh = CARD2.size[1] // 2
        sin = math.sin(th)
        hl, hr = chh * (1 + 0.05 * sin), chh * (1 - 0.20 * sin)
        cx, cy = W / 2, 470
        dst = [(0, (chh - hl) / 2), (0, (chh + hl) / 2), (cw, (chh + hr) / 2), (cw, (chh - hr) / 2)]
        src = [(0, 0), (0, CARD2.size[1]), (CARD2.size[0], CARD2.size[1]), (CARD2.size[0], 0)]
        coeffs = find_coeffs(src, dst)
        rot = CARD2.transform((cw, chh), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
        # 旋转高光
        if sin > 0.15:
            gl = Image.new("L", rot.size, 0)
            dg = ImageDraw.Draw(gl)
            gx = int(cw * (0.2 + 0.6 * sin))
            dg.line([(gx, 0), (gx - 30, chh)], fill=int(70 * sin), width=max(2, cw // 8))
            rot.paste(Image.new("RGBA", rot.size, (245, 246, 248, 255)), (0, 0), gl)
        shadow = Image.new("RGBA", (cw + 60, chh + 60), (0, 0, 0, 0))
        ds = ImageDraw.Draw(shadow)
        ds.rectangle([30, 30, 30 + cw, 30 + chh], fill=(0, 0, 0, 110))
        shadow = shadow.filter(ImageFilter.GaussianBlur(14))
        img.paste(shadow, (int(cx - cw / 2 - 30), int(cy - chh / 2 - 22)), shadow)
        img.paste(rot, (int(cx - cw / 2), int(cy - chh / 2)), rot)
        # 塌缩闪光
        dg2 = prog(t, T["collapse"], 0.4)
        if 0 < dg2 < 1:
            arr = np.asarray(img).astype(np.float32)
            ga = (1 - dg2) ** 2
            line = np.exp(-((np.arange(W) - cx) / 3.0) ** 2) * 200 * ga
            arr[:, :, :] += line[None, :, None]
            star = np.exp(-(((xx - cx) / 60) ** 2 + ((yy - cy) / 8) ** 2)) * 160 * ga
            arr[:, :, 0] += star; arr[:, :, 1] += star; arr[:, :, 2] += star * 0.9
            img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        a, s = slam(t, T["cCN"])
        paste_sprite(img, SP_C, W / 2, 880, a, s)
        paste_sprite(img, SP_C_EN, W / 2, 992, ease_out(prog(t, T["cEN"], 0.35)))
    # 粒子 / 暗角 / 颗粒 / 标签 / 拍点指示
    if t >= T["cutA"]:
        draw_particles(img, t, 0.9)
    arr = np.asarray(img).astype(np.float32) * (vig * scrim)[:, :, None]
    g = np.random.default_rng(i).normal(0, 2.0, (H, W, 1))
    arr += g
    # 切入白闪
    for cut, strength in ((T["cutA"], 14), (T["cCN"], 10)):
        dt = t - cut
        if 0 <= dt < 0.07: arr += strength * (1 - dt / 0.07)
    if t > DUR - 0.28: arr *= max(0.0, (DUR - t) / 0.28)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    paste_sprite(img, SP_TAG, W - 260, H - 40, 0.8)
    beat_dot(img, t)
    img.save(os.path.join(FRAMES, f"{i:04d}.png"), compress_level=1)
    if i % 60 == 0: print(f"frame {i}/{N} t={t:.2f}", flush=True)

# ---------- 音效 ----------
SR = 44100
def env_exp(n, tau): return np.exp(-np.arange(n) / (SR * tau))
def boom(f0=95, f1=46.25, dur=1.2, gain=0.5):
    n = int(SR * dur); t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t / 0.09)
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * env_exp(n, 0.30)
    click = np.random.default_rng(1).normal(0, 0.4, int(SR * 0.006))
    s[:len(click)] += click * np.linspace(1, 0, len(click))
    return s * gain
def thud(gain=0.4):
    n = int(SR * 0.5); t = np.arange(n) / SR
    s = np.sin(2 * np.pi * 78 * t) * env_exp(n, 0.09)
    nz = np.random.default_rng(2).normal(0, 0.3, int(SR * 0.03))
    nz = np.convolve(nz, np.ones(8) / 8, 'same')
    s[:len(nz)] += nz
    return s * gain
def whoosh(dur=0.65, gain=0.22):
    n = int(SR * dur); t = np.arange(n) / SR
    nz = np.random.default_rng(3).normal(0, 1, n)
    from scipy.signal import lfilter
    a = np.linspace(0.02, 0.25, n)
    s = lfilter([1], [1, -0.9], nz) * 0.2
    s = np.convolve(s, np.ones(3) / 3, 'same')
    e = np.sin(np.pi * t / dur) ** 1.5
    return s * e * gain * 3
def shimmer(gain=0.11):
    n = int(SR * 1.4); t = np.arange(n) / SR
    s = np.zeros(n)
    for k, f in enumerate([1480, 1760, 2217, 2960]):
        st = int(SR * 0.035 * k)
        seg = np.sin(2 * np.pi * f * t[:n - st] + 0.4 * np.sin(2 * np.pi * 5 * t[:n - st])) * env_exp(n - st, 0.4)
        s[st:] += seg * (1 - 0.18 * k)
    return s * gain
def crack(gain=0.32):
    n = int(SR * 0.35); t = np.arange(n) / SR
    nz = np.random.default_rng(4).normal(0, 1, int(SR * 0.012))
    f = 250 + 1250 * np.exp(-t / 0.05)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(n, 0.07)
    s[:len(nz)] += nz * 0.8
    return s * gain
def air(gain=0.10):
    n = int(SR * 0.12); t = np.arange(n) / SR
    s = np.sin(2 * np.pi * 930 * t) * env_exp(n, 0.03)
    nz = np.random.default_rng(5).normal(0, 0.15, n) * env_exp(n, 0.025)
    return (s + nz) * gain

SFX = [
    (T["cutA"], boom(gain=0.55)), (T["streak"], whoosh()), (T["hook"], thud(0.42)),
    (T["hookEN"], shimmer(0.09)), (T["cutB"], whoosh(0.7, 0.26)), (T["b1"], air(0.13)),
    (T["b2"], thud(0.40)), (T["b2"] + 0.02, shimmer(0.12)), (T["bEN"], air(0.09)),
    (T["cutC"], whoosh(0.7, 0.26)), (T["collapse"], crack()), (T["cCN"], boom(88, 44, 1.2, 0.5)),
    (T["cEN"], air(0.10)),
]

def build_audio():
    bgm, sr = sf.read(os.path.join(ROOT, "bgm_0.9x.wav"))
    seg = bgm[:int(DUR * sr)].copy()
    if seg.ndim == 1: seg = np.stack([seg, seg], 1)
    for t0, s in SFX:
        i0 = int(t0 * sr)
        L = min(len(s), len(seg) - i0)
        if L > 0: seg[i0:i0 + L, 0] += s[:L]; seg[i0:i0 + L, 1] += s[:L]
    peak = np.max(np.abs(seg))
    if peak > 0.97: seg = np.tanh(seg / peak * 1.2) * 0.95
    out = os.path.join(ROOT, "sample", "opening_audio.wav")
    sf.write(out, seg, sr)
    return out

def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("all", "frames"):
        for i in range(N): render_frame(i)
    if mode in ("all", "encode"):
        audio = build_audio()
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        out = os.path.join(ROOT, "sample", "opening_sample_0.9x.mp4")
        cmd = [ff, "-y", "-framerate", str(FPS), "-i", os.path.join(FRAMES, "%04d.png"),
               "-i", audio, "-c:v", "libx264", "-crf", "17", "-preset", "medium",
               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", out]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0: print(r.stderr[-2000:]); sys.exit(1)
        print("DONE", out)

if __name__ == "__main__":
    main()