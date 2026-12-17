/* ------------------------------------------------------------------ */
/* 轮廓 → 旋转成体（Surface of Revolution）                            */
/* 与后端 catalog_mouths.py 的 trimesh.creation.revolve 同一几何原理：  */
/* 半侧轮廓 r(y) 绕中轴旋转 96 段生成器身。瓷器为轮制轴对称器，         */
/* 考古线图（profile drawing）复原三维即基于此法。                       */
/* ------------------------------------------------------------------ */

export type Pt = [number, number]; // [半径, 高度]
export type Params = {
  mouth: number; // 口径半径比例 0..1
  neck: number; // 颈部半径比例
  neckLen: number; // 颈长比例（占高）
  shoulderY: number; // 肩位（占高 0..1）
  belly: number; // 腹径半径比例
  bellyY: number; // 腹位（占高）
  foot: number; // 足径半径比例
  flare: number; // 外撇程度 0..1
  height: number; // 通高 cm
};

export const DEFAULT_PARAMS: Params = {
  mouth: 0.26, neck: 0.2, neckLen: 0.12, shoulderY: 0.34, belly: 1, bellyY: 0.5, foot: 0.42, flare: 0.3, height: 38,
};

type Seg = [Pt, Pt, Pt, Pt];

/** 参数 → 四段三次贝塞尔（口沿 → 颈 → 肩 → 腹 → 足），单位与 PorcelainShape 一致（高≈31） */
export function paramSegments(p: Params): Seg[] {
  const H = 31;
  const y0 = H;
  const yNeck = H - p.neckLen * H;
  const yShoulder = H - p.shoulderY * H;
  const yBelly = H - p.bellyY * H;
  const yFoot = 1.6;
  const R = 9.1 * p.belly;
  const m = R * p.mouth;
  const n = R * p.neck;
  const f = R * p.foot;
  const lip = m * (1 + 0.18 * p.flare);
  return [
    [[0.0001, y0], [lip * 0.4, y0], [lip * 0.8, y0], [lip, y0]],
    [[lip, y0], [lip, y0 - 0.9], [n * 1.08, yNeck + (y0 - yNeck) * 0.3], [n, yNeck]],
    [[n, yNeck], [n * 1.05, yNeck - (yNeck - yShoulder) * 0.45], [R * 0.94, yShoulder + (yNeck - yShoulder) * 0.25], [R, yShoulder]],
    [[R, yShoulder], [R * 1.0, yBelly + (yShoulder - yBelly) * 0.35], [f * 1.3, yBelly - (yBelly - yFoot) * 0.35], [f, yFoot]],
    [[f, yFoot], [f + 0.25, yFoot - 0.5], [f + 0.3, 0.6], [f + 0.3, 0]],
    [[f + 0.3, 0], [f * 0.6, 0], [0.0001, 0], [0.0001, 0]],
  ];
}

const cubic = (s: Seg, t: number): Pt => {
  const u = 1 - t;
  const x = u * u * u * s[0][0] + 3 * u * u * t * s[1][0] + 3 * u * t * t * s[2][0] + t * t * t * s[3][0];
  const y = u * u * u * s[0][1] + 3 * u * u * t * s[1][1] + 3 * u * t * t * s[2][1] + t * t * t * s[3][1];
  return [x, y];
};

/** 折线按弧长等距重采样 */
export function resample(points: Pt[], n: number): Pt[] {
  if (points.length < 2) return points;
  const d = [0];
  for (let i = 1; i < points.length; i++) d.push(d[i - 1] + Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1]));
  const total = d[d.length - 1];
  const out: Pt[] = [];
  let j = 0;
  for (let k = 0; k < n; k++) {
    const target = (total * k) / (n - 1);
    while (j < d.length - 2 && d[j + 1] < target) j++;
    const span = d[j + 1] - d[j] || 1;
    const t = (target - d[j]) / span;
    out.push([points[j][0] + (points[j + 1][0] - points[j][0]) * t, points[j][1] + (points[j + 1][1] - points[j][1]) * t]);
  }
  return out;
}

/** 移动平均平滑（草图去抖） */
export function smooth(points: Pt[], k = 2): Pt[] {
  return points.map((_, i) => {
    let sx = 0, sy = 0, c = 0;
    for (let j = Math.max(0, i - k); j <= Math.min(points.length - 1, i + k); j++) { sx += points[j][0]; sy += points[j][1]; c++; }
    return [sx / c, sy / c] as Pt;
  });
}

/** 参数 → 36 点轮廓（首尾补轴心点，便于 Lathe 封口） */
export function profileFromParams(p: Params, n = 36): Pt[] {
  const segs = paramSegments(p);
  const dense: Pt[] = [];
  segs.forEach((s, i) => {
    const steps = i >= 2 && i <= 3 ? 40 : 16;
    for (let k = 0; k < steps; k++) dense.push(cubic(s, k / steps));
  });
  dense.push(segs[segs.length - 1][3]);
  const pts = resample(dense, n);
  return pts;
}

/** 草图原始点（屏幕坐标，x 向右为半径）→ 归一化 36 点轮廓 */
export function profileFromSketch(raw: { x: number; y: number }[], box: { w: number; h: number }, heightCm = 38, n = 36): { profile: Pt[]; symmetry: number } {
  const H = 31;
  const ys = raw.map((p) => p.y);
  const yMin = Math.min(...ys), yMax = Math.max(...ys);
  const scale = H / Math.max(1, yMax - yMin);
  const axisX = box.w / 2;
  let pts: Pt[] = raw.map((p) => [Math.max(0.05, (p.x - axisX) * scale), (yMax - p.y) * scale] as Pt);
  pts = smooth(pts, 2);
  pts = resample(pts, n);
  // Use the same scale for height and radius so the drawing retains its proportions.
  // 对称性：旋转成体天然轴对称，这里度量的是草图左右两侧（若绘制了双侧）与中轴的偏差
  let sym = 1;
  if (box.w > 0) {
    const left = raw.filter((p) => p.x < axisX + 2).length;
    sym = left > raw.length * 0.3 ? 0.5 + 0.5 * (left / raw.length) : 1;
  }
  return { profile: pts, symmetry: Math.min(1, sym) };
}

/** 由轮廓真实量测：口径 / 腹径 / 通高（cm） */
export function measure(profile: Pt[], heightCm: number) {
  const H = 31;
  const k = heightCm / H;
  let maxR = 0, maxRy = 0;
  const body = profile.filter(([, y]) => y > 1.5 && y < H - 0.5);
  for (const [x, y] of body) if (x > maxR) { maxR = x; maxRy = y; }
  if (!body.length) return { mouth: 0, belly: 0, height: heightCm, foot: 0, bellyPos: 0, ratio: 0 };
  const top = body.reduce((a, b) => (b[1] > a[1] ? b : a), body[0]);
  const foot = body.reduce((a, b) => (b[1] < a[1] ? b : a), body[0]);
  return {
    mouth: 2 * top[0] * k,
    belly: 2 * maxR * k,
    height: heightCm,
    foot: 2 * foot[0] * k,
    bellyPos: 1 - maxRy / H,
    ratio: (2 * maxR * k) / heightCm,
  };
}

/* ------------------------------------------------------------------ */
/* 自然语言 → 语义解析 → 参数（规则词典）              */
/* 与后端 interactive_refine.py 的指令解析同一思路：动词/形容词 → 几何量 */
/* ------------------------------------------------------------------ */

const TYPES: Record<string, Partial<Params>> = {
  梅瓶: { mouth: 0.26, neck: 0.2, neckLen: 0.12, shoulderY: 0.34, bellyY: 0.5, foot: 0.42, flare: 0.3 },
  玉壶春: { mouth: 0.2, neck: 0.16, neckLen: 0.34, shoulderY: 0.6, bellyY: 0.72, foot: 0.45, flare: 0.9 },
  玉壶春瓶: { mouth: 0.2, neck: 0.16, neckLen: 0.34, shoulderY: 0.6, bellyY: 0.72, foot: 0.45, flare: 0.9 },
  蒜头瓶: { mouth: 0.22, neck: 0.15, neckLen: 0.3, shoulderY: 0.6, bellyY: 0.7, foot: 0.42, flare: 0.2 },
  罐: { mouth: 0.5, neck: 0.46, neckLen: 0.07, shoulderY: 0.25, bellyY: 0.48, foot: 0.5, flare: 0.1 },
  盖罐: { mouth: 0.5, neck: 0.46, neckLen: 0.07, shoulderY: 0.25, bellyY: 0.48, foot: 0.5, flare: 0.1 },
  碗: { mouth: 0.95, neck: 0.95, neckLen: 0.02, shoulderY: 0.1, bellyY: 0.45, foot: 0.36, flare: 1 },
  盘: { mouth: 1, neck: 1, neckLen: 0.01, shoulderY: 0.06, bellyY: 0.3, foot: 0.4, flare: 1 },
  瓶: { mouth: 0.3, neck: 0.24, neckLen: 0.15, shoulderY: 0.4, bellyY: 0.55, foot: 0.45, flare: 0.2 },
};

const MODS: { re: RegExp; apply: (p: Params) => void }[] = [
  { re: /小口/, apply: (p) => { p.mouth = Math.min(p.mouth, 0.24); } },
  { re: /大口|敞口/, apply: (p) => { p.mouth = Math.max(p.mouth, 0.7); } },
  { re: /直口/, apply: (p) => { p.flare = 0; } },
  { re: /短颈/, apply: (p) => { p.neckLen = Math.min(p.neckLen, 0.1); } },
  { re: /长颈|细长颈/, apply: (p) => { p.neckLen = Math.max(p.neckLen, 0.3); p.neck = Math.min(p.neck, 0.17); } },
  { re: /丰肩|鼓肩/, apply: (p) => { p.shoulderY = Math.min(p.shoulderY, 0.34); } },
  { re: /溜肩|削肩/, apply: (p) => { p.shoulderY = Math.max(p.shoulderY, 0.52); } },
  { re: /敛腹|收腹|瘦腹|修长/, apply: (p) => { p.belly = 0.86; p.foot = 0.36; } },
  { re: /鼓腹|圆腹|饱满|丰腴/, apply: (p) => { p.belly = 1.06; p.bellyY = Math.max(p.bellyY, 0.5); } },
  { re: /垂腹/, apply: (p) => { p.bellyY = 0.72; p.shoulderY = 0.58; } },
  { re: /折腹/, apply: (p) => { p.bellyY = 0.6; p.foot = 0.3; } },
  { re: /外撇|撇口|撇足/, apply: (p) => { p.flare = 1; } },
  { re: /圈足|直足/, apply: (p) => { p.flare = 0.1; } },
  { re: /高足/, apply: (p) => { p.foot = 0.3; } },
  { re: /(\d+(?:\.\d+)?)\s*(?:cm|厘米|公分|厘米高)/, apply: () => undefined },
];

export function parseText(text: string): { params: Params; type: string; glaze: string; hits: string[]; height: number } {
  const hits: string[] = [];
  let type = "";
  let base = TYPES["瓶"];
  for (const k of Object.keys(TYPES)) if (text.includes(k) && k.length > type.length) { type = k; base = TYPES[k]; }
  type ||= "瓶";
  const params: Params = { ...DEFAULT_PARAMS, ...base };
  const h = text.match(/高\s*(\d+(?:\.\d+)?)\s*(?:cm|厘米|公分)?/);
  if (h && Number(h[1])>0 && Number.isFinite(Number(h[1]))) { params.height = Number(h[1]); hits.push(`通高 ${h[1]} cm`); }
  for (const m of MODS) if (m.re.test(text)) { m.apply(params); if (!m.re.source.startsWith("(\\d")) hits.push(m.re.source.split("|")[0]); }
  const d = text.match(/(?:口径|腹径)\s*(\d+(?:\.\d+)?)/);
  if (d) hits.push(`${text.includes("口径") ? "口径" : "腹径"} ${d[1]} cm`);
  const glaze = /青花/.test(text) ? "#2f4f8f" : /青白|影青|青釉|粉青|天青/.test(text) ? "#9fbfb3" : /黑釉|褐彩|磁州/.test(text) ? "#3b2a22" : /白釉|甜白/.test(text) ? "#efe9dc" : /钧|红釉|祭红/.test(text) ? "#9b2d24" : /黄釉/.test(text) ? "#d8a94a" : "#f1ece2";
  return { params, type, glaze, hits, height: params.height };
}

/** 实测尺寸约束：口径/腹径/通高 → 非等比缩放轮廓 */
export function fitMeasured(profile: Pt[], mouthCm: number, bellyCm: number, heightCm: number): { profile: Pt[]; height: number } {
  const m = measure(profile, 31);
  const sx = bellyCm * 31 / (heightCm * m.belly);
  const mouthScale = mouthCm * 31 / (heightCm * m.mouth * sx);
  const out = profile.map(([x, y]) => {
    const t = y / 31;
    const k = x < m.mouth / 2 * 1.3 && t > 0.8 ? mouthScale : 1;
    return [Math.max(0.05, x * sx * k), (y / 31) * 31] as Pt;
  });
  return { profile: out, height: heightCm };
}
