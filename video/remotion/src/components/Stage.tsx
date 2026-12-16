import React, {useMemo} from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate} from 'remotion';
import {C} from '../theme';

const rand = (seed: number) => {
  const x = Math.sin(seed * 127.1 + 311.7) * 43758.5453;
  return x - Math.floor(x);
};

export const Particles: React.FC<{count?: number; opacity?: number}> = ({count = 46, opacity = 0.5}) => {
  const frame = useCurrentFrame();
  const {height, width} = useVideoConfig();
  const dots = useMemo(
    () =>
      Array.from({length: count}, (_, i) => ({
        x: rand(i) * width,
        y: rand(i + 99) * height,
        r: 0.6 + rand(i + 7) * 2.2,
        sp: 0.15 + rand(i + 13) * 0.5,
        ph: rand(i + 21) * Math.PI * 2,
      })),
    [count, height, width]
  );
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      {dots.map((d, i) => {
        const y = (d.y - frame * d.sp) % height;
        const yy = y < 0 ? y + height : y;
        const tw = 0.4 + 0.6 * Math.abs(Math.sin(frame * 0.03 + d.ph));
        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              left: d.x + Math.sin(frame * 0.01 + d.ph) * 12,
              top: yy,
              width: d.r,
              height: d.r,
              borderRadius: '50%',
              background: C.goldSoft,
              opacity: opacity * tw * 0.7,
              boxShadow: `0 0 ${d.r * 3}px ${C.gold}`,
            }}
          />
        );
      })}
    </AbsoluteFill>
  );
};

export const Stage: React.FC<{children?: React.ReactNode; particles?: boolean; glow?: string}> = ({
  children,
  particles = true,
  glow,
}) => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{background: `radial-gradient(120% 90% at 50% 38%, ${C.ink2} 0%, ${C.ink} 70%)`}}>
      {glow ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(60% 50% at 50% 45%, ${glow} 0%, transparent 70%)`,
            opacity: 0.5 + 0.1 * Math.sin(frame * 0.02),
          }}
        />
      ) : null}
      {particles ? <Particles /> : null}
      {children}
      {/* 暗角 */}
      <AbsoluteFill
        style={{
          background: 'radial-gradient(115% 100% at 50% 50%, transparent 55%, rgba(0,0,0,0.55) 100%)',
          pointerEvents: 'none',
        }}
      />
      {/* 底部压光 */}
      <AbsoluteFill
        style={{
          background: 'linear-gradient(to top, rgba(0,0,0,0.5) 0%, transparent 22%)',
          pointerEvents: 'none',
        }}
      />
      {/* 颗粒 */}
      <AbsoluteFill
        style={{
          opacity: 0.05,
          mixBlendMode: 'overlay',
          backgroundImage:
            "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='140' height='140'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E\")",
          pointerEvents: 'none',
        }}
      />
    </AbsoluteFill>
  );
};