import React from 'react';
import {AbsoluteFill, Img, staticFile, useCurrentFrame, interpolate} from 'remotion';
import {Stage} from '../components/Stage';
import {BigTitle, Sub, En, Kicker} from '../components/Typography';
import {C, SERIF, SANS, easeOut, easeInOut, clamp01} from '../theme';

// S01 釉面特写 + 钩子
export const PainMacro: React.FC = () => {
  const frame = useCurrentFrame();
  const kb = 1.06 + 0.1 * easeInOut(clamp01(frame / 130));
  const pan = interpolate(frame, [0, 130], [0, -40]);
  return (
    <AbsoluteFill style={{background: C.ink}}>
      <Img
        src={staticFile('photos/meiping-macro.jpg')}
        style={{
          position: 'absolute',
          width: '100%',
          height: '100%',
          objectFit: 'cover',
          transform: `scale(${kb}) translateY(${pan}px)`,
          filter: 'brightness(0.62) saturate(0.9)',
        }}
      />
      <AbsoluteFill style={{background: 'linear-gradient(to top, rgba(11,14,19,0.92) 8%, rgba(11,14,19,0.25) 55%, rgba(11,14,19,0.5) 100%)'}} />
      <AbsoluteFill style={{justifyContent: 'flex-end', alignItems: 'center', paddingBottom: 150}}>
        <BigTitle start={56} size={96} spacing={4}>你从未真正见过它。</BigTitle>
        <div style={{height: 22}} />
        <En start={78} size={32}>You have never truly seen it.</En>
      </AbsoluteFill>
      <AbsoluteFill style={{background: 'radial-gradient(115% 100% at 50% 50%, transparent 55%, rgba(0,0,0,0.6) 100%)'}} />
    </AbsoluteFill>
  );
};

// S02 展柜玻璃
export const PainGlass: React.FC = () => {
  const frame = useCurrentFrame();
  const streak = interpolate(frame, [10, 120], [-60, 130]);
  return (
    <Stage particles={false}>
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
        <div style={{position: 'relative', width: 620, height: 760}}>
          <Img
            src={staticFile('photos/hero-meiping-clean.jpg')}
            style={{width: '100%', height: '100%', objectFit: 'contain', borderRadius: 6, filter: 'brightness(0.92)'}}
          />
          {/* 玻璃反光斜纹 */}
          <div
            style={{
              position: 'absolute',
              inset: 0,
              borderRadius: 6,
              background: `linear-gradient(115deg, transparent ${streak - 18}%, rgba(255,255,255,0.16) ${streak}%, transparent ${streak + 16}%)`,
            }}
          />
          <div style={{position: 'absolute', inset: 0, borderRadius: 6, border: '1px solid rgba(255,255,255,0.12)'}} />
        </div>
      </AbsoluteFill>
      <AbsoluteFill style={{justifyContent: 'flex-end', alignItems: 'center', paddingBottom: 90}}>
        <BigTitle start={60} size={78}>一层玻璃，隔开千年。</BigTitle>
      </AbsoluteFill>
    </Stage>
  );
};

// S03 照片塌缩成线
export const PainCollapse: React.FC = () => {
  const frame = useCurrentFrame();
  const rot = interpolate(frame, [20, 110], [0, 88], {extrapolateRight: 'clamp'});
  const op = interpolate(frame, [95, 125], [1, 0.15], {extrapolateRight: 'clamp'});
  return (
    <Stage particles={false}>
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', perspective: 1400}}>
        <div
          style={{
            width: 560,
            height: 700,
            transform: `rotateY(${rot}deg)`,
            opacity: op,
            transformStyle: 'preserve-3d',
          }}
        >
          <Img
            src={staticFile('photos/moonflask.jpg')}
            style={{width: '100%', height: '100%', objectFit: 'cover', borderRadius: 6, filter: 'brightness(0.9)'}}
          />
        </div>
      </AbsoluteFill>
      <AbsoluteFill style={{justifyContent: 'flex-end', alignItems: 'center', paddingBottom: 110}}>
        <BigTitle start={64} size={82}>照片，不会转身。</BigTitle>
        <div style={{height: 18}} />
        <Sub start={86} size={30}>一个视角，锁死了千年的其余三面。</Sub>
      </AbsoluteFill>
    </Stage>
  );
};

// S04 三重痛点
const PAINS = [
  {t: '看不全', d: '背面与器底，永远缺失', icon: '◐'},
  {t: '量不准', d: '口径腹径，无从测起', icon: '⌖'},
  {t: '验不了', d: 'AI 生成，无人验收', icon: '?'},
];
export const PainTriad: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <Stage glow="rgba(127,168,160,0.06)">
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
        <Kicker start={2}>千年器物，困于一张照片</Kicker>
        <div style={{height: 60}} />
        <div style={{display: 'flex', gap: 70}}>
          {PAINS.map((p, i) => {
            const st = 16 + i * 16;
            const t = easeOut(clamp01((frame - st) / 16));
            return (
              <div
                key={p.t}
                style={{
                  width: 320,
                  padding: '46px 30px',
                  border: `1px solid ${C.line}`,
                  borderRadius: 10,
                  background: 'rgba(17,21,28,0.6)',
                  textAlign: 'center',
                  opacity: t,
                  transform: `translateY(${(1 - t) * 40}px)`,
                }}
              >
                <div style={{fontFamily: SERIF, fontSize: 64, color: C.gold, lineHeight: 1}}>{p.icon}</div>
                <div style={{height: 26}} />
                <div style={{fontFamily: SERIF, fontSize: 52, fontWeight: 900, color: C.moon, letterSpacing: 4}}>{p.t}</div>
                <div style={{height: 16}} />
                <div style={{fontFamily: SANS, fontSize: 25, color: C.dim, fontWeight: 300}}>{p.d}</div>
              </div>
            );
          })}
        </div>
      </AbsoluteFill>
    </Stage>
  );
};