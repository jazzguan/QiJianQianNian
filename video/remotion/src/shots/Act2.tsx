import React from 'react';
import {AbsoluteFill, useCurrentFrame, interpolate} from 'remotion';
import {Stage} from '../components/Stage';
import {ModelView} from '../components/Model3D';
import {Kicker, BigTitle, Sub, En} from '../components/Typography';
import {C, SERIF, SANS, easeOut, easeInOut, clamp01} from '../theme';

const Head: React.FC<{k: string; t: string; start?: number}> = ({k, t, start = 2}) => (
  <div style={{position: 'absolute', top: 70, left: 110}}>
    <Kicker start={start}>{k}</Kicker>
    <div style={{height: 16}} />
    <BigTitle start={start + 6} size={68} spacing={3}>{t}</BigTitle>
  </div>
);

const rv = (frame: number, st: number, dur = 16) => {
  const t = easeOut(clamp01((frame - st) / dur));
  return {opacity: t, transform: `translateY(${(1 - t) * 28}px)`};
};

// S07 架构流水线
const FLOW = [
  {t: '照片输入', e: 'INPUT', i: '▣'},
  {t: 'Agent 重建', e: 'AGENT', i: '⚙'},
  {t: '三维模型', e: 'MESH', i: '◈'},
  {t: '量化验证', e: 'VERIFY', i: '✓'},
  {t: '时空学习', e: 'LEARN', i: '✦'},
];
export const ArchFlow: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <Stage glow="rgba(201,162,39,0.07)">
      <Head k="整体架构" t="一条流水线，把照片变成文物" />
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', paddingTop: 120}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 0}}>
          {FLOW.map((n, i) => {
            const st = 20 + i * 13;
            const t = easeOut(clamp01((frame - st) / 14));
            const lineT = easeOut(clamp01((frame - st - 8) / 12));
            return (
              <React.Fragment key={n.t}>
                {i > 0 && (
                  <div style={{width: 70, height: 2, background: C.line, position: 'relative', margin: '0 4px'}}>
                    <div style={{position: 'absolute', left: 0, top: 0, height: 2, width: `${lineT * 100}%`, background: C.gold, boxShadow: `0 0 10px ${C.gold}`}} />
                  </div>
                )}
                <div style={{width: 230, padding: '38px 16px', textAlign: 'center', border: `1px solid ${C.line}`, borderRadius: 12, background: 'rgba(17,21,28,0.7)', opacity: t, transform: `scale(${0.9 + 0.1 * t})`}}>
                  <div style={{fontFamily: SERIF, fontSize: 52, color: C.gold, lineHeight: 1}}>{n.i}</div>
                  <div style={{height: 20}} />
                  <div style={{fontFamily: SERIF, fontSize: 36, fontWeight: 900, color: C.moon}}>{n.t}</div>
                  <div style={{height: 8}} />
                  <div style={{fontFamily: SANS, fontSize: 18, letterSpacing: 3, color: C.faint}}>{n.e}</div>
                </div>
              </React.Fragment>
            );
          })}
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// S08 Agent 七步
const STEPS = ['诊断', '净化', '多视角', '生成', '评审', '重试', '精修'];
export const AgentSteps: React.FC = () => {
  const frame = useCurrentFrame();
  const active = Math.min(6, Math.floor((frame - 16) / 13));
  return (
    <Stage glow="rgba(127,168,160,0.06)">
      <Head k="核心机制" t="七步 Agent 流水线" />
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', paddingTop: 100}}>
        <div style={{display: 'flex', gap: 26}}>
          {STEPS.map((s, i) => {
            const on = i <= active;
            const isLoop = i === 4 || i === 5;
            const t = easeOut(clamp01((frame - 16 - i * 13) / 12));
            return (
              <div key={s} style={{width: 150, textAlign: 'center', opacity: t}}>
                <div style={{width: 110, height: 110, margin: '0 auto', borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', border: `2px solid ${on ? (isLoop ? C.celadon : C.gold) : C.faint}`, background: on ? 'rgba(201,162,39,0.10)' : 'transparent', boxShadow: on ? `0 0 26px ${isLoop ? 'rgba(127,168,160,0.4)' : 'rgba(201,162,39,0.35)'}` : 'none', transition: 'all 0.2s'}}>
                  <span style={{fontFamily: SERIF, fontSize: 40, fontWeight: 900, color: on ? C.moon : C.faint}}>{i + 1}</span>
                </div>
                <div style={{height: 20}} />
                <div style={{fontFamily: SERIF, fontSize: 32, fontWeight: 700, color: on ? C.moon : C.faint}}>{s}</div>
              </div>
            );
          })}
        </div>
        <div style={{height: 50}} />
        <Sub start={110} size={30} color={C.celadon}>评审不通过 → 自动重试，直到达标</Sub>
      </AbsoluteFill>
    </Stage>
  );
};

// S09 三轨重建
const TRACKS = [
  {src: 'models/cma-119681.glb', t: '测量轨', d: '轮廓旋转体 · 可量测', n: '5.5 万面'},
  {src: 'models/hero-meiping.glb', t: '照片轨', d: '照片投影 · 带纹理', n: '5.0 万面'},
  {src: 'models/famille-rose.glb', t: '高精轨', d: '博物馆级 · 全细节', n: '199 万面'},
];
export const ThreeTracks: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <Stage particles={false} glow="rgba(74,123,166,0.06)">
      <Head k="三维重建" t="三轨重建，按需取精度" />
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', paddingTop: 130}}>
        <div style={{display: 'flex', gap: 60}}>
          {TRACKS.map((tr, i) => {
            const st = 18 + i * 16;
            const t = easeOut(clamp01((frame - st) / 18));
            return (
              <div key={tr.t} style={{width: 440, textAlign: 'center', opacity: t, transform: `translateY(${(1 - t) * 30}px)`}}>
                <div style={{width: 440, height: 480, margin: '0 auto'}}>
                  <ModelView src={tr.src} width={440} height={480} speed={0.014 + i * 0.002} zoom={5} fit={2.4} />
                </div>
                <div style={{fontFamily: SERIF, fontSize: 42, fontWeight: 900, color: C.gold, letterSpacing: 3}}>{tr.t}</div>
                <div style={{height: 8}} />
                <div style={{fontFamily: SANS, fontSize: 25, color: C.dim, fontWeight: 300}}>{tr.d}</div>
                <div style={{height: 6}} />
                <div style={{fontFamily: SANS, fontSize: 22, color: C.faint}}>{tr.n}</div>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// S10 器型指纹
export const Fingerprint: React.FC = () => {
  const frame = useCurrentFrame();
  const bars = Array.from({length: 14}, (_, i) => 0.3 + 0.7 * Math.abs(Math.sin(i * 1.7 + 0.5)));
  return (
    <Stage glow="rgba(201,162,39,0.08)">
      <Head k="检索创新" t="器型指纹，36 毫秒认出它" />
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', paddingTop: 80}}>
        <div style={{display: 'flex', alignItems: 'flex-end', gap: 12, height: 300}}>
          {bars.map((h, i) => {
            const t = easeOut(clamp01((frame - 18 - i * 3) / 14));
            return <div key={i} style={{width: 34, height: 300 * h * t, background: `linear-gradient(to top, ${C.gold}, ${C.goldSoft})`, borderRadius: 3, opacity: 0.5 + 0.5 * t, boxShadow: `0 0 12px rgba(201,162,39,0.3)`}} />;
          })}
        </div>
        <div style={{height: 40}} />
        <div style={{display: 'flex', gap: 90, alignItems: 'baseline'}}>
          <div style={rv(frame, 60)}>
            <span style={{fontFamily: SERIF, fontSize: 110, fontWeight: 900, color: C.moon}}>36</span>
            <span style={{fontFamily: SANS, fontSize: 40, color: C.gold, marginLeft: 8}}>ms</span>
            <div style={{fontFamily: SANS, fontSize: 24, color: C.dim, textAlign: 'center'}}>检索耗时 · 原 1224ms</div>
          </div>
          <div style={rv(frame, 74)}>
            <span style={{fontFamily: SERIF, fontSize: 110, fontWeight: 900, color: C.moon}}>90</span>
            <span style={{fontFamily: SANS, fontSize: 40, color: C.gold, marginLeft: 8}}>%</span>
            <div style={{fontFamily: SANS, fontSize: 24, color: C.dim, textAlign: 'center'}}>Top-1 命中 · 14 维指纹</div>
          </div>
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// S11 安静设问
export const QuietQuestion: React.FC = () => {
  const frame = useCurrentFrame();
  const t = easeInOut(clamp01((frame - 20) / 60));
  return (
    <Stage particles={false}>
      <div style={{position: 'absolute', left: '50%', top: '50%', transform: 'translate(-50%,-50%)', width: 700, height: 800, opacity: 0.5}}>
        <ModelView src="models/celadon-vase.glb" width={700} height={800} speed={0.006} zoom={5.2} fit={2.4} />
      </div>
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', background: 'rgba(11,14,19,0.45)'}}>
        <div style={{opacity: t, transform: `scale(${0.96 + 0.04 * t})`, textAlign: 'center'}}>
          <div style={{fontFamily: SERIF, fontSize: 84, fontWeight: 900, color: C.moon, letterSpacing: 4, lineHeight: 1.3}}>AI 生成的模型，<br />谁来验收？</div>
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// S12 评审-重试闭环
export const CriticLoop: React.FC = () => {
  const frame = useCurrentFrame();
  const ang = (frame - 16) * 0.02;
  const nodes = [
    {t: '生成', a: -Math.PI / 2},
    {t: '评审', a: Math.PI / 6},
    {t: '重试', a: (5 * Math.PI) / 6},
  ];
  const R = 230;
  return (
    <Stage glow="rgba(127,168,160,0.08)">
      <Head k="质量闭环" t="评审 — 重试闭环" />
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', paddingTop: 100}}>
        <div style={{position: 'relative', width: 620, height: 560}}>
          <svg width={620} height={560} style={{position: 'absolute', inset: 0}}>
            <circle cx={310} cy={280} r={R} fill="none" stroke={C.line} strokeWidth={2} strokeDasharray="6 8" />
            <circle cx={310 + R * Math.cos(ang)} cy={280 + R * Math.sin(ang)} r={7} fill={C.gold} />
          </svg>
          {nodes.map((n, i) => {
            const x = 310 + R * Math.cos(n.a) - 90;
            const y = 280 + R * Math.sin(n.a) - 60;
            const t = easeOut(clamp01((frame - 18 - i * 14) / 14));
            return (
              <div key={n.t} style={{position: 'absolute', left: x, top: y, width: 180, height: 120, borderRadius: 12, border: `1px solid ${C.line}`, background: 'rgba(17,21,28,0.85)', display: 'flex', alignItems: 'center', justifyContent: 'center', opacity: t}}>
                <span style={{fontFamily: SERIF, fontSize: 44, fontWeight: 900, color: C.moon}}>{n.t}</span>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// S13 五维质量评分
const DIMS = [
  {t: '结构', w: 30},
  {t: '轮廓', w: 30},
  {t: '纹理', w: 15},
  {t: '证据', w: 15},
  {t: '经济', w: 10},
];
const ENGINES = [
  {t: '测量轨', s: 94.2, c: C.gold},
  {t: 'Hunyuan', s: 78.3, c: C.celadon},
  {t: 'TripoSR', s: 60.8, c: C.blue},
];
export const QualityScore: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <Stage glow="rgba(201,162,39,0.07)">
      <Head k="量化验证" t="五维质量评分" />
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', paddingTop: 90}}>
        <div style={{display: 'flex', gap: 120, alignItems: 'center'}}>
          <div style={{width: 560}}>
            {DIMS.map((d, i) => {
              const t = easeOut(clamp01((frame - 18 - i * 8) / 16));
              return (
                <div key={d.t} style={{display: 'flex', alignItems: 'center', gap: 20, marginBottom: 22}}>
                  <span style={{fontFamily: SERIF, fontSize: 32, color: C.moon, width: 80}}>{d.t}</span>
                  <div style={{flex: 1, height: 22, background: 'rgba(255,255,255,0.06)', borderRadius: 11}}>
                    <div style={{width: `${(d.w / 30) * 100 * t}%`, height: 22, background: `linear-gradient(90deg, ${C.gold}, ${C.goldSoft})`, borderRadius: 11}} />
                  </div>
                  <span style={{fontFamily: SANS, fontSize: 26, color: C.dim, width: 60}}>{d.w}</span>
                </div>
              );
            })}
          </div>
          <div style={{display: 'flex', flexDirection: 'column', gap: 26}}>
            {ENGINES.map((e, i) => {
              const t = easeOut(clamp01((frame - 50 - i * 12) / 16));
              return (
                <div key={e.t} style={{opacity: t, transform: `translateX(${(1 - t) * 30}px)`}}>
                  <div style={{fontFamily: SANS, fontSize: 24, color: C.dim}}>{e.t}</div>
                  <div style={{fontFamily: SERIF, fontSize: 76, fontWeight: 900, color: e.c, lineHeight: 1}}>{e.s}</div>
                </div>
              );
            })}
          </div>
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// S14 拓扑保护减面
export const Decimation: React.FC = () => {
  const frame = useCurrentFrame();
  const t = easeOut(clamp01((frame - 20) / 40));
  const faces = Math.round(451386 - (451386 - 120000) * t);
  const grid = (n: number, op: number) => (
    <div style={{width: 300, height: 300, opacity: op, backgroundImage: `linear-gradient(${C.celadon} 1px, transparent 1px), linear-gradient(90deg, ${C.celadon} 1px, transparent 1px)`, backgroundSize: `${300 / n}px ${300 / n}px`, border: `1px solid ${C.line}`, borderRadius: 8}} />
  );
  return (
    <Stage glow="rgba(127,168,160,0.07)">
      <Head k="工程优化" t="减面 73%，形不变" />
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', paddingTop: 90}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 60}}>
          <div style={{textAlign: 'center'}}>{grid(26, 0.8)}<div style={{height: 16}} /><div style={{fontFamily: SANS, fontSize: 26, color: C.dim}}>原始网格</div></div>
          <div style={{fontFamily: SERIF, fontSize: 60, color: C.gold}}>→</div>
          <div style={{textAlign: 'center'}}>{grid(13, 0.8)}<div style={{height: 16}} /><div style={{fontFamily: SANS, fontSize: 26, color: C.dim}}>拓扑保护减面</div></div>
        </div>
        <div style={{height: 44}} />
        <div style={{display: 'flex', gap: 80, alignItems: 'baseline'}}>
          <div style={rv(frame, 40)}>
            <span style={{fontFamily: SERIF, fontSize: 84, fontWeight: 900, color: C.moon}}>{faces.toLocaleString()}</span>
            <span style={{fontFamily: SANS, fontSize: 30, color: C.dim, marginLeft: 8}}>面</span>
          </div>
          <div style={rv(frame, 56)}>
            <span style={{fontFamily: SANS, fontSize: 26, color: C.dim}}>经济分 </span>
            <span style={{fontFamily: SERIF, fontSize: 56, fontWeight: 900, color: C.gold}}>35.9 → 100</span>
          </div>
          <div style={rv(frame, 70)}>
            <span style={{fontFamily: SANS, fontSize: 26, color: C.dim}}>IoU </span>
            <span style={{fontFamily: SERIF, fontSize: 56, fontWeight: 900, color: C.celadon}}>0.924 → 0.915</span>
          </div>
        </div>
      </AbsoluteFill>
    </Stage>
  );
};

// S15 测量精度
export const MeasureAccuracy: React.FC = () => {
  const frame = useCurrentFrame();
  const t = easeOut(clamp01((frame - 18) / 30));
  return (
    <Stage glow="rgba(201,162,39,0.08)">
      <Head k="量化验证" t="腹径误差 3.8%" />
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', paddingTop: 80}}>
        <div style={{display: 'flex', alignItems: 'center', gap: 100}}>
          <div style={{position: 'relative', width: 460, height: 560}}>
            <ModelView src="models/hero-meiping.glb" width={460} height={560} speed={0.008} zoom={5} fit={2.4} />
            {/* 卡尺线 */}
            <div style={{position: 'absolute', left: 40, right: 40, top: 250, height: 2, background: C.gold, opacity: t, boxShadow: `0 0 10px ${C.gold}`}} />
            <div style={{position: 'absolute', left: 40, top: 240, width: 2, height: 22, background: C.gold, opacity: t}} />
            <div style={{position: 'absolute', right: 40, top: 240, width: 2, height: 22, background: C.gold, opacity: t}} />
          </div>
          <div>
            <div style={rv(frame, 30)}>
              <span style={{fontFamily: SERIF, fontSize: 150, fontWeight: 900, color: C.moon, lineHeight: 1}}>3.8</span>
              <span style={{fontFamily: SANS, fontSize: 50, color: C.gold}}>%</span>
              <div style={{fontFamily: SANS, fontSize: 28, color: C.dim}}>腹径 MAPE · 中位 2.86%</div>
            </div>
            <div style={{height: 36}} />
            <div style={rv(frame, 50)}>
              <span style={{fontFamily: SERIF, fontSize: 90, fontWeight: 900, color: C.celadon, lineHeight: 1}}>79</span>
              <span style={{fontFamily: SANS, fontSize: 36, color: C.celadon}}>%</span>
              <div style={{fontFamily: SANS, fontSize: 26, color: C.dim}}>样本误差 ≤ 5%（14 件）</div>
            </div>
          </div>
        </div>
      </AbsoluteFill>
    </Stage>
  );
};