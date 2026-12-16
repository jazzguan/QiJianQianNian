import React from 'react';
import {AbsoluteFill, OffthreadVideo, Img, staticFile, useCurrentFrame, interpolate} from 'remotion';
import {Stage} from '../components/Stage';
import {ModelView} from '../components/Model3D';
import {Kicker, BigTitle, Sub} from '../components/Typography';
import {C, SERIF, SANS, ITALIC, easeOut, easeInOut, clamp01} from '../theme';
import {db, beatPulse} from '../beats';

/* ---------- 动效基元 ---------- */
// 重拍冲击：从放大+模糊瞬间收束
export const punch = (f: number, start: number, dur = 10, from = 1.22) => {
  const t = easeOut(clamp01((f - start) / dur));
  return {opacity: t, transform: `scale(${from + (1 - from) * t})`, filter: `blur(${(1 - t) * 10}px)`};
};
const rise = (f: number, start: number, dur = 16, dist = 40) => {
  const t = easeOut(clamp01((f - start) / dur));
  return {opacity: t, transform: `translateY(${(1 - t) * dist}px)`};
};
const lineGrow = (f: number, start: number, dur = 14) => easeOut(clamp01((f - start) / dur));

const PHOTO = 'photos/hero-meiping-clean.jpg';
const HERO = 'models/hero-meiping.glb';

/* ---------- S1 钩子：照片 → 线框 → 成型（首帧即画面） ---------- */
export const HookReveal: React.FC = () => {
  const f = useCurrentFrame();
  const d0 = db(0), d1 = db(1), d3 = db(3), d4 = db(4), d5 = db(5);
  const wire = interpolate(f, [0, d0 + 12, d1, d4, d5], [0, 0.16, 0.16, 0.08, 0], {extrapolateRight: 'clamp'});
  const reveal = interpolate(f, [d1, d4], [0, 1], {extrapolateRight: 'clamp'});
  const scan = interpolate(f, [6, d1], [0, 1], {extrapolateRight: 'clamp'});
  // 照片卡：先在左侧大幅展示，db1 后缩到底部作为“输入”
  const cardT = easeInOut(clamp01((f - d1) / 24));
  const card = {
    left: 110 + cardT * -20,
    top: 360 + cardT * 470,
    width: 430 - cardT * 230,
    transform: `rotate(${cardT * -6}deg)`,
  };
  const bp = beatPulse(f);
  return (
    <Stage glow="rgba(201,162,39,0.12)">
      {/* 3D 主角 */}
      <AbsoluteFill style={{left: '44%', width: '56%', transform: `scale(${1 + bp * 0.012})`}}>
        <ModelView src={HERO} width={1076} height={1080} speed={0.011} fit={3.0} zoom={6.3} reveal={reveal} wire={wire} ring />
      </AbsoluteFill>
      {/* 光晕 */}
      <AbsoluteFill style={{background: `radial-gradient(ellipse at 70% 50%, rgba(201,162,39,${0.08 + reveal * 0.1}), transparent 55%)`}} />

      {/* 首帧文字：一张照片 */}
      <div style={{position: 'absolute', left: 110, top: 150, opacity: f < d1 ? 1 : 1 - clamp01((f - d1) / 8)}}>
        <Kicker start={-20}>器见千年 · AI 智能体三维重建</Kicker>
        <BigTitle start={-20} size={132} spacing={4}>一张照片</BigTitle>
      </div>
      <div style={{position: 'absolute', left: 110, top: 150, ...punch(f, d1, 10, 1.12)}}>
        <Kicker start={0} color={C.celadon}>七步智能体 · 正在重建</Kicker>
        <BigTitle start={0} size={132} spacing={4}>一件文物</BigTitle>
      </div>

      {/* 照片卡 + 扫描线 */}
      <div style={{position: 'absolute', ...card, borderRadius: 14, overflow: 'hidden', border: '1px solid rgba(227,199,102,0.5)', boxShadow: '0 30px 80px rgba(0,0,0,0.6)', opacity: 1 - clamp01((f - d5) / 12)}}>
        <Img src={staticFile(PHOTO)} style={{width: '100%', display: 'block'}} />
        <div style={{position: 'absolute', left: 0, right: 0, top: `${scan * 100}%`, height: 2, background: C.gold, boxShadow: `0 0 24px ${C.gold}`, opacity: f < d1 + 6 ? 1 : 0}} />
        <div style={{position: 'absolute', inset: 0, background: 'linear-gradient(to bottom, transparent, rgba(201,162,39,0.25))', opacity: 1 - scan, display: f < d1 + 6 ? 'block' : 'none'}} />
      </div>

      {/* 大标题：立起来 */}
      <div style={{position: 'absolute', left: 100, bottom: 150, ...punch(f, d3, 12, 1.35)}}>
        <BigTitle start={0} size={190} spacing={6} color={C.moon}>立起来。</BigTitle>
      </div>
      <div style={{position: 'absolute', left: 110, bottom: 96, display: 'flex', gap: 18}}>
        {['可旋转 · 可度量', '多模态输入', '指令级精修'].map((t, i) => {
          const s = d4 + i * 20;
          return (
            <div key={t} style={{...rise(f, s, 12, 16), fontFamily: SANS, fontSize: 28, letterSpacing: 3, color: C.gold, border: `1px solid rgba(201,162,39,0.5)`, padding: '8px 18px', borderRadius: 999, background: 'rgba(11,14,19,0.6)'}}>{t}</div>
          );
        })}
      </div>
      {/* 右侧 HUD：度量线（贴右边缘，引线指向瓶身） */}
      {[['口径', 0.22], ['腹径', 0.5], ['器足', 0.8]].map(([name, yy], i) => {
        const t = lineGrow(f, d4 + i * 8, 14);
        return (
          <div key={name} style={{position: 'absolute', right: 40, top: `${Number(yy) * 100}%`, width: 200 * t, height: 1, background: `linear-gradient(90deg, transparent, ${C.gold})`, opacity: 0.9, display: f >= d4 ? 'block' : 'none'}}>
            <span style={{position: 'absolute', right: 0, top: -40, fontFamily: SERIF, fontSize: 28, color: C.gold, letterSpacing: 4}}>{name}</span>
          </div>
        );
      })}
    </Stage>
  );
};

/* ---------- S2 品牌 ---------- */
export const BrandV2: React.FC = () => {
  const f = useCurrentFrame();
  const sweep = interpolate(f, [0, 100], [-30, 130]);
  return (
    <Stage glow="rgba(201,162,39,0.14)">
      <AbsoluteFill style={{left: '38%', width: '62%', opacity: 0.75}}>
        <ModelView src={HERO} width={1190} height={1080} speed={0.014} fit={3.4} zoom={5.4} />
      </AbsoluteFill>
      <AbsoluteFill style={{background: 'linear-gradient(90deg, rgba(11,14,19,0.95) 0%, rgba(11,14,19,0.6) 45%, transparent 75%)'}} />
      <div style={{position: 'absolute', left: 110, top: 250, ...punch(f, 0, 12, 1.4)}}>
        <Kicker start={0}>AI 应用与实践 · 课程结题项目</Kicker>
        <div
          style={{
            marginTop: 18,
            fontFamily: SERIF, fontWeight: 900, fontSize: 230, lineHeight: 1, letterSpacing: 14, color: 'transparent',
            backgroundImage: `linear-gradient(100deg, ${C.moon} 0%, ${C.moon} 40%, ${C.gold} 50%, ${C.moon} 60%, ${C.moon} 100%)`,
            backgroundSize: '220% 100%', backgroundPosition: `${sweep}% 0`, WebkitBackgroundClip: 'text', backgroundClip: 'text',
          }}
        >
          器见千年
        </div>
        <div style={{marginTop: 26, width: 520 * lineGrow(f, 10, 18), height: 2, background: `linear-gradient(90deg, ${C.gold}, transparent)`}} />
        <div style={{marginTop: 30, ...rise(f, 16, 16)}}>
          <Sub start={0} size={40} color={C.moon}>一张照片 · 七个智能体 · 一件可度量的三维文物</Sub>
        </div>
        <div style={{marginTop: 14, ...rise(f, 28, 16)}}>
          <Sub start={0} size={26} color={C.dim}>QIJIAN QIANNIAN · Porcelain Intelligence with Agent 3D Reconstruction</Sub>
        </div>
      </div>
    </Stage>
  );
};

/* ---------- S3 痛点 ---------- */
export const PainV2: React.FC = () => {
  const f = useCurrentFrame();
  const base = db(8);
  const items = [
    ['01', '看不清', '器足、口沿、底款，照片只有一个角度'],
    ['02', '量不到', '腹径、口径、曲率，纸上数据无法核验'],
    ['03', '找不到', '形制相近的器物散落在各馆，无从比对'],
  ];
  return (
    <Stage glow="rgba(127,168,160,0.08)">
      <div style={{position: 'absolute', left: 90, top: 70, ...rise(f, 2, 12)}}>
        <Kicker start={0} color={C.celadon}>痛点 · WHY</Kicker>
        <BigTitle start={0} size={72}>博物馆里的瓷器，大多只活在<span style={{color: C.gold}}>照片</span>里</BigTitle>
      </div>
      {/* 左：平面照片（灰度，固定不转） */}
      <div style={{position: 'absolute', left: 90, top: 300, width: 560, height: 640, borderRadius: 16, overflow: 'hidden', border: `1px solid ${C.line}`, transform: `perspective(1200px) rotateY(-8deg)`, opacity: rise(f, 6).opacity}}>
        <Img src={staticFile(PHOTO)} style={{width: '100%', height: '100%', objectFit: 'cover', filter: 'grayscale(0.7) brightness(0.75)'}} />
        <div style={{position: 'absolute', left: 20, top: 18, fontFamily: SANS, fontSize: 22, letterSpacing: 4, color: C.moon, background: 'rgba(11,14,19,0.7)', padding: '6px 14px', borderRadius: 999}}>照片 · 不会转身</div>
      </div>
      {/* 右：三条痛点 */}
      <div style={{position: 'absolute', left: 720, right: 90, top: 300, display: 'flex', flexDirection: 'column', gap: 22}}>
        {items.map(([no, t, d], i) => {
          const s = db(9 + i) - base;
          return (
            <div key={no} style={{...punch(f, s, 10, 1.15), display: 'flex', alignItems: 'center', gap: 26, padding: '22px 30px', borderRadius: 18, background: 'linear-gradient(120deg, rgba(242,239,233,0.06), rgba(242,239,233,0.015))', border: '1px solid rgba(242,239,233,0.1)'}}>
              <div style={{fontFamily: ITALIC, fontStyle: 'italic', fontSize: 64, color: C.gold, width: 90}}>{no}</div>
              <div>
                <div style={{fontFamily: SERIF, fontSize: 48, fontWeight: 900, color: C.moon, letterSpacing: 4}}>{t}</div>
                <div style={{fontFamily: SANS, fontSize: 24, color: C.dim, marginTop: 6}}>{d}</div>
              </div>
            </div>
          );
        })}
      </div>
    </Stage>
  );
};

/* ---------- 多模态输入 ---------- */
const MODS = [['📷', '器物照片', '单图 / 多视角'], ['⌨', '自然语言', '“青白釉梅瓶，小口短颈”'], ['🎙', '语音描述', '口述器型特征'], ['✎', '轮廓草图', '手绘侧视轮廓'], ['⌖', '实测尺寸', '口径 / 腹径 / 通高']];
export const MultimodalIn: React.FC = () => {
  const f = useCurrentFrame();
  const base = db(36);
  const flow = easeInOut(clamp01((f - (db(38) - base)) / 30));
  return (
    <Stage glow="rgba(127,168,160,0.1)">
      <div style={{position: 'absolute', left: 90, top: 80, ...rise(f, 0, 10)}}>
        <Kicker start={0} color={C.celadon}>核心技术 · 多模态输入</Kicker>
        <BigTitle start={0} size={64}>任何一种方式，都能开始重建</BigTitle>
      </div>
      <div style={{position: 'absolute', left: 90, right: 90, top: 300, display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)', gap: 24}}>
        {MODS.map(([ic, t, d], i) => (
          <div key={t} style={{...punch(f, db(36 + Math.floor(i / 2)) - base + (i % 2) * 27, 12, 1.25), padding: '34px 26px', borderRadius: 22, background: 'linear-gradient(160deg, rgba(242,239,233,0.07), rgba(242,239,233,0.015))', border: '1px solid rgba(242,239,233,0.12)', textAlign: 'center'}}>
            <div style={{fontSize: 72}}>{ic}</div>
            <div style={{fontFamily: SERIF, fontSize: 38, fontWeight: 900, color: C.moon, marginTop: 18}}>{t}</div>
            <div style={{fontFamily: SANS, fontSize: 20, color: C.dim, marginTop: 10}}>{d}</div>
          </div>
        ))}
      </div>
      <div style={{position: 'absolute', left: 90, right: 90, top: 740, height: 2, background: `linear-gradient(90deg, ${C.gold} ${flow * 100}%, rgba(242,239,233,0.1) ${flow * 100}%)`}} />
      <div style={{position: 'absolute', left: 90, right: 90, top: 770, display: 'flex', justifyContent: 'space-between', fontFamily: SANS, fontSize: 26, color: flow > 0.9 ? C.gold : C.dim, letterSpacing: 3}}>
        <span>多模态输入</span><span style={{opacity: flow}}>→ 统一理解</span><span style={{opacity: flow}}>→ 七步智能体流水线</span>
      </div>
    </Stage>
  );
};

/* ---------- 智能体评审闭环控制台 ---------- */
const STAGES = ['理解需求', '测量轮廓', '生成候选', '几何评估', '纹理投影', '专家评审', '交付版本'];
const LOGS = [
  'Orchestrator ▸ 解析输入 · 识别器型：梅瓶',
  'Profiler ▸ 前景净化 · 提取 72 点轮廓',
  'Builder ▸ Hunyuan3D · 451,386 面',
  'Geometry Critic ▸ 腹径 MAPE 6.1% · 对称 0.93',
  'Review Board ▸ 评分 71.4 < 85 · 评审驳回，回炉',
  'Builder ▸ Round 2 · 注入评估反馈重新生成',
  'Review Board ▸ 评分 94.2 ≥ 85 · 通过',
  'Publisher ▸ 减面 120,000 · 交付 v5',
];
const Gauge: React.FC<{value: number; label: string; pass: boolean | null}> = ({value, label, pass}) => {
  const r = 120, c = 2 * Math.PI * r;
  return (
    <div style={{position: 'relative', width: 300, height: 300}}>
      <svg width={300} height={300} style={{transform: 'rotate(-90deg)'}}>
        <circle cx={150} cy={150} r={r} fill="none" stroke="rgba(242,239,233,0.08)" strokeWidth={14} />
        <circle cx={150} cy={150} r={r} fill="none" stroke={pass === false ? C.gold : C.celadon} strokeWidth={14} strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - value / 100)} />
      </svg>
      <div style={{position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center'}}>
        <div style={{fontFamily: SERIF, fontSize: 96, fontWeight: 900, color: C.moon, lineHeight: 1}}>{label}</div>
        <div style={{fontFamily: SANS, fontSize: 18, letterSpacing: 4, color: C.dim, marginTop: 8}}>五维加权评分</div>
      </div>
    </div>
  );
};
export const AgentLoopConsole: React.FC = () => {
  const f = useCurrentFrame();
  const base = db(30);
  const L = (i: number) => db(i) - base;
  const round1 = interpolate(f, [L(31), L(32)], [0, 71.4], {extrapolateRight: 'clamp'});
  const round2 = interpolate(f, [L(33), L(34)], [71.4, 94.2], {extrapolateRight: 'clamp'});
  const value = f < L(33) ? round1 : round2;
  const verdict: boolean | null = f < L(32) ? null : f < L(34) ? false : true;
  const stageT = interpolate(f, [L(30), L(32)], [0, 6], {extrapolateRight: 'clamp'});
  const stageT2 = interpolate(f, [L(32), L(34)], [2, 6], {extrapolateRight: 'clamp'});
  const active = f < L(32) ? stageT : stageT2;
  const logs = Math.floor(interpolate(f, [L(30) + 6, L(34)], [0, LOGS.length], {extrapolateRight: 'clamp'}));
  const panelIn = easeOut(clamp01(f / 14));
  return (
    <Stage glow="rgba(201,162,39,0.1)">
      <div style={{position: 'absolute', left: 90, top: 60, ...rise(f, 0, 10)}}>
        <Kicker start={0}>核心技术 · 智能体流水线</Kicker>
        <BigTitle start={0} size={64}>不达标，就<span style={{color: C.gold}}>回炉</span></BigTitle>
      </div>
      <div style={{position: 'absolute', left: 90, right: 90, top: 230, height: 760, borderRadius: 24, opacity: panelIn, transform: `translateY(${(1 - panelIn) * 40}px)`, background: 'linear-gradient(160deg, rgba(242,239,233,0.06), rgba(242,239,233,0.015))', border: '1px solid rgba(201,162,39,0.35)', boxShadow: '0 40px 120px rgba(0,0,0,0.7), 0 0 80px rgba(201,162,39,0.12)', display: 'grid', gridTemplateColumns: '1fr 1.1fr 1.2fr', padding: '36px 44px', gap: 36}}>
        {/* 流水线 */}
        <div>
          <div style={{fontFamily: SANS, fontSize: 18, letterSpacing: 5, color: C.dim}}>PIPELINE · ROUND {f < L(32) ? 1 : 2}</div>
          <div style={{marginTop: 18, display: 'flex', flexDirection: 'column', gap: 10}}>
            {STAGES.map((s, i) => {
              const on = active >= i;
              const isReview = i === 5;
              return (
                <div key={s} style={{display: 'flex', alignItems: 'center', gap: 14, opacity: on ? 1 : 0.35}}>
                  <div style={{width: 34, height: 34, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: SANS, fontSize: 15, fontWeight: 700, border: `1px solid ${on ? (isReview && verdict === false ? C.gold : C.celadon) : 'rgba(242,239,233,0.2)'}`, color: on ? C.moon : C.dim, background: isReview && verdict === false ? 'rgba(201,162,39,0.25)' : 'transparent'}}>{on ? (isReview && verdict === false ? '↺' : '✓') : i + 1}</div>
                  <div style={{fontFamily: SANS, fontSize: 24, color: on ? C.moon : C.dim}}>{s}</div>
                </div>
              );
            })}
          </div>
        </div>
        {/* 评分 */}
        <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center'}}>
          <Gauge value={value} label={value.toFixed(1)} pass={verdict} />
          <div style={{marginTop: 10, ...punch(f, L(32), 8, 1.5), display: verdict === false ? 'block' : 'none', fontFamily: SERIF, fontSize: 40, fontWeight: 900, color: C.gold, border: `2px solid ${C.gold}`, padding: '6px 22px', letterSpacing: 8, transform: 'rotate(-6deg)'}}>评审驳回 · 回炉</div>
          <div style={{marginTop: 10, ...punch(f, L(34), 8, 1.5), display: verdict === true ? 'block' : 'none', fontFamily: SERIF, fontSize: 40, fontWeight: 900, color: C.celadon, border: `2px solid ${C.celadon}`, padding: '6px 22px', letterSpacing: 8}}>评审通过 · 交付</div>
        </div>
        {/* 日志 */}
        <div style={{display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', gap: 12, fontFamily: SANS}}>
          {LOGS.slice(0, logs).map((l, i) => (
            <div key={i} style={{...rise(f, L(30) + 6 + i * ((L(34) - L(30) - 6) / LOGS.length), 8, 10), fontSize: 21, color: l.includes('驳回') ? C.gold : l.includes('通过') ? C.celadon : C.dim, letterSpacing: 1}}>
              <span style={{color: 'rgba(201,162,39,0.6)'}}>[+{(0.8 + i * 2.1).toFixed(1)}s]</span> {l}
            </div>
          ))}
          <div style={{...punch(f, L(35), 10, 1.15), display: f >= L(35) ? 'block' : 'none', marginTop: 14, fontSize: 24, color: C.moon, background: 'rgba(201,162,39,0.14)', border: `1px solid rgba(201,162,39,0.5)`, borderRadius: 12, padding: '14px 18px'}}>
            ✎ 指令精修：“颈部再收一点，釉面更温润” → 生成 v6
          </div>
        </div>
      </div>
    </Stage>
  );
};

/* ---------- Before / After 巨型计数 ---------- */
const Counter: React.FC<{f: number; start: number; to: number; decimals?: number; duration?: number}> = ({f, start, to, decimals = 0, duration = 40}) => {
  const t = easeOut(clamp01((f - start) / duration));
  return <>{(to * t).toLocaleString('en-US', {minimumFractionDigits: decimals, maximumFractionDigits: decimals})}</>;
};
export const ImpactBoard: React.FC = () => {
  const f = useCurrentFrame();
  const base = db(69);
  const cards = [
    {t: '形制指纹检索', before: '1224', after: 36, unit: 'ms', note: '33× 更快 · Top-1 90%', dec: 0},
    {t: '网格面数', before: '451,386', after: 120000, unit: '面', note: '减面 73% · IoU 0.915', dec: 0},
    {t: '腹径误差 MAPE', before: '—', after: 3.8, unit: '%', note: '中位 2.86% · 79% ≤ 5%', dec: 2},
  ];
  return (
    <Stage glow="rgba(201,162,39,0.1)">
      <div style={{position: 'absolute', left: 90, top: 70, ...rise(f, 0, 10)}}>
        <Kicker start={0}>成果 · BEFORE → AFTER</Kicker>
        <BigTitle start={0} size={64}>用数字说话</BigTitle>
      </div>
      <div style={{position: 'absolute', left: 90, right: 90, top: 260, display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 36}}>
        {cards.map((c, i) => {
          const s = db(69 + i * 2) - base;
          return (
            <div key={c.t} style={{...punch(f, s, 12, 1.18), padding: '40px 36px', borderRadius: 24, background: 'linear-gradient(160deg, rgba(242,239,233,0.06), rgba(242,239,233,0.015))', border: '1px solid rgba(201,162,39,0.35)'}}>
              <div style={{fontFamily: SANS, fontSize: 24, letterSpacing: 4, color: C.dim}}>{c.t}</div>
              <div style={{fontFamily: SANS, fontSize: 30, color: C.faint, marginTop: 26, textDecoration: 'line-through'}}>{c.before} {c.unit}</div>
              <div style={{fontFamily: SERIF, fontSize: 132, fontWeight: 900, color: C.gold, lineHeight: 1, marginTop: 6, whiteSpace: 'nowrap'}}>
                <Counter f={f} start={s} to={c.after} decimals={c.dec} />
                <span style={{fontSize: 40, marginLeft: 8}}>{c.unit}</span>
              </div>
              <div style={{fontFamily: SANS, fontSize: 24, color: C.moon, marginTop: 22}}>{c.note}</div>
            </div>
          );
        })}
      </div>
    </Stage>
  );
};

/* ---------- 影院级 Demo 装裱 ---------- */
export const CinemaDemo: React.FC<{src: string; label: string; en: string; callout: string; rate?: number; startFrom?: number}> = ({src, label, en, callout, rate = 1, startFrom = 0}) => {
  const f = useCurrentFrame();
  const t = easeOut(clamp01(f / 12));
  const push = 1 + 0.045 * easeInOut(clamp01(f / 260));
  return (
    <Stage glow="rgba(201,162,39,0.1)">
      <div style={{position: 'absolute', left: 90, top: 44, opacity: t, display: 'flex', alignItems: 'center', gap: 18, transform: `translateX(${(1 - t) * -30}px)`}}>
        <div style={{width: 12, height: 12, borderRadius: '50%', background: C.gold, boxShadow: `0 0 14px ${C.gold}`}} />
        <span style={{fontFamily: SERIF, fontSize: 46, fontWeight: 900, color: C.moon, letterSpacing: 3}}>{label}</span>
        <span style={{fontFamily: SANS, fontSize: 20, letterSpacing: 5, color: C.faint}}>{en}</span>
      </div>
      <div style={{position: 'absolute', left: '50%', top: 118, width: 1740, height: 979, marginLeft: -870, borderRadius: 18, overflow: 'hidden', border: '1px solid rgba(201,162,39,0.45)', boxShadow: '0 50px 140px rgba(0,0,0,0.8), 0 0 90px rgba(201,162,39,0.14)', transform: `scale(${(0.965 + 0.035 * t) * push})`, opacity: t}}>
        <OffthreadVideo src={staticFile(src)} startFrom={startFrom} playbackRate={rate} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
      </div>
      <div style={{position: 'absolute', left: 0, right: 0, bottom: 0, height: 150, background: 'linear-gradient(180deg, rgba(8,8,12,0) 0%, rgba(8,8,12,0.85) 70%)', pointerEvents: 'none'}} />
      <div style={{position: 'absolute', left: 90, bottom: 30, ...punch(f, 36, 10, 1.15)}}>
        <span style={{fontFamily: SERIF, fontSize: 44, fontWeight: 700, color: C.moon, letterSpacing: 2, textShadow: '0 4px 30px rgba(0,0,0,0.9)'}}>{callout}</span>
      </div>
    </Stage>
  );
};

/* ---------- 尾声 ---------- */
const NAMES = ['管锦泽', '张展华', '赵佳政', '张汇智'];
export const OutroV2: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <Stage glow="rgba(201,162,39,0.12)">
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
        <div style={{...punch(f, 0, 14, 1.3)}}>
          <BigTitle start={0} size={150} spacing={10}>让千年，被看见。</BigTitle>
        </div>
        <div style={{marginTop: 20, ...rise(f, 16, 16)}}>
          <Sub start={0} size={32} color={C.celadon}>器见千年 · Porcelain Intelligence</Sub>
        </div>
        <div style={{marginTop: 70, display: 'flex', gap: 60, alignItems: 'center'}}>
          {NAMES.map((n, i) => (
            <div key={n} style={{...rise(f, 30 + i * 7, 14, 24), textAlign: 'center'}}>
              <div style={{fontFamily: SERIF, fontSize: 54, fontWeight: 900, color: C.moon, letterSpacing: 6}}>{n}</div>
              <div style={{marginTop: 10, height: 2, width: 120, background: `linear-gradient(90deg, transparent, ${C.gold}, transparent)`}} />
            </div>
          ))}
        </div>
        <div style={{marginTop: 60, ...rise(f, 64, 16)}}>
          <div style={{fontFamily: SANS, fontSize: 24, letterSpacing: 6, color: C.dim}}>山东大学 · AI 应用与实践 · 2026</div>
        </div>
      </AbsoluteFill>
    </Stage>
  );
};
