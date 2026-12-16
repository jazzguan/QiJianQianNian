import React from 'react';
import {AbsoluteFill, OffthreadVideo, Img, staticFile, useCurrentFrame, interpolate} from 'remotion';
import {Stage} from '../components/Stage';
import {Kicker, BigTitle, Sub, En} from '../components/Typography';
import {C, SERIF, SANS, easeOut, easeInOut, clamp01} from '../theme';

// 通用 Demo 片段：真实前端录屏 + 标签 + 旁注
export const DemoClip: React.FC<{
  src: string;
  label: string;
  en: string;
  callout: string;
  rate?: number;
}> = ({src, label, en, callout, rate = 1}) => {
  const frame = useCurrentFrame();
  const t = easeOut(clamp01(frame / 16));
  const cout = easeOut(clamp01((frame - 20) / 18));
  return (
    <Stage glow="rgba(201,162,39,0.06)">
      {/* 顶部标签 */}
      <div style={{position: 'absolute', top: 46, left: 90, opacity: t, transform: `translateX(${(1 - t) * -24}px)`, display: 'flex', alignItems: 'center', gap: 16}}>
        <div style={{width: 10, height: 10, borderRadius: '50%', background: C.gold, boxShadow: `0 0 10px ${C.gold}`}} />
        <span style={{fontFamily: SERIF, fontSize: 40, fontWeight: 900, color: C.moon, letterSpacing: 2}}>{label}</span>
        <span style={{fontFamily: SANS, fontSize: 20, letterSpacing: 4, color: C.faint}}>{en}</span>
      </div>
      {/* 展屏：真实前端录屏 */}
      <div
        style={{
          position: 'absolute',
          left: '50%',
          top: 130,
          transform: `translateX(-50%) scale(${0.97 + 0.03 * t})`,
          width: 1560,
          height: 878,
          borderRadius: 16,
          overflow: 'hidden',
          border: '1px solid rgba(201,162,39,0.35)',
          boxShadow: '0 40px 120px rgba(0,0,0,0.7), 0 0 60px rgba(201,162,39,0.08)',
          opacity: t,
        }}
      >
        <OffthreadVideo src={staticFile(src)} playbackRate={rate} style={{width: '100%', height: '100%', objectFit: 'cover'}} />
      </div>
      {/* 底部旁注 */}
      <div style={{position: 'absolute', bottom: 36, left: 90, right: 90, opacity: cout, transform: `translateY(${(1 - cout) * 20}px)`}}>
        <div style={{fontFamily: SERIF, fontSize: 42, fontWeight: 700, color: C.moon, letterSpacing: 2}}>{callout}</div>
      </div>
    </Stage>
  );
};

// S16 Demo 开场
export const DemoIntro: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <Stage glow="rgba(201,162,39,0.1)">
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
        <Kicker start={2}>成果展示 · LIVE DEMO</Kicker>
        <div style={{height: 30}} />
        <BigTitle start={8} size={104} spacing={4}>现在，看它真的跑起来</BigTitle>
        <div style={{height: 26}} />
        <Sub start={30} size={34} color={C.celadon}>以下全部为真实前端实操录屏</Sub>
      </AbsoluteFill>
    </Stage>
  );
};

// S22 二十件矩阵
const GRID = [
  ['cma-94820', 'cma-111799', 'cma-119577', 'cma-125996'],
  ['cma-284746', 'cma-119681', 'cma-134979', 'cma-153286'],
  ['cma-311692', 'cma-149955', 'cma-137198', 'cma-140187'],
  ['cma-122443', 'cma-140168', 'cma-76524', 'cma-94798'],
  ['cma-154732', 'cma-84460', 'cma-93946', 'cma-94847'],
];
const DYN = ['唐', '宋', '元', '明', '清'];
export const MatrixFinale: React.FC = () => {
  const frame = useCurrentFrame();
  const zoom = 1.08 - 0.08 * easeInOut(clamp01(frame / 380));
  return (
    <Stage particles={false} glow="rgba(201,162,39,0.06)">
      <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
        <div style={{transform: `scale(${zoom})`}}>
          <div style={{display: 'flex', gap: 18}}>
            {GRID.map((col, ci) => (
              <div key={ci} style={{display: 'flex', flexDirection: 'column', gap: 18, alignItems: 'center'}}>
                <div style={{fontFamily: SERIF, fontSize: 34, fontWeight: 900, color: C.gold, opacity: easeOut(clamp01((frame - 10 - ci * 8) / 14))}}>{DYN[ci]}</div>
                {col.map((id, ri) => {
                  const st = 14 + ci * 8 + ri * 5;
                  const t = easeOut(clamp01((frame - st) / 16));
                  return (
                    <div key={id} style={{width: 200, height: 200, borderRadius: 8, overflow: 'hidden', border: `1px solid ${C.line}`, opacity: t, transform: `scale(${0.9 + 0.1 * t})`}}>
                      <Img src={staticFile(`photos/${id}.jpg`)} style={{width: '100%', height: '100%', objectFit: 'cover', filter: 'brightness(0.9)'}} />
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
      </AbsoluteFill>
      <AbsoluteFill style={{justifyContent: 'flex-end', alignItems: 'center', paddingBottom: 50, background: 'linear-gradient(to top, rgba(11,14,19,0.85) 0%, transparent 20%)'}}>
        <BigTitle start={200} size={64}>从一件，到一座窑。</BigTitle>
      </AbsoluteFill>
    </Stage>
  );
};