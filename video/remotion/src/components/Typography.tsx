import React from 'react';
import {useCurrentFrame, interpolate} from 'remotion';
import {C, SERIF, SANS, ITALIC, easeOut, clamp01} from '../theme';

const reveal = (frame: number, start: number, dur = 14) => {
  const t = easeOut(clamp01((frame - start) / dur));
  return {
    opacity: t,
    transform: `translateY(${(1 - t) * 34}px)`,
    filter: `blur(${(1 - t) * 6}px)`,
  };
};

export const Kicker: React.FC<{children: React.ReactNode; start: number; color?: string}> = ({
  children,
  start,
  color = C.gold,
}) => {
  const frame = useCurrentFrame();
  return (
    <div
      style={{
        ...reveal(frame, start, 12),
        fontFamily: SANS,
        fontSize: 26,
        letterSpacing: 10,
        color,
        fontWeight: 500,
        textTransform: 'uppercase',
      }}
    >
      {children}
    </div>
  );
};

export const BigTitle: React.FC<{
  children: React.ReactNode;
  start: number;
  size?: number;
  color?: string;
  weight?: number;
  spacing?: number;
}> = ({children, start, size = 108, color = C.moon, weight = 900, spacing = 6}) => {
  const frame = useCurrentFrame();
  return (
    <div
      style={{
        ...reveal(frame, start, 18),
        fontFamily: SERIF,
        fontSize: size,
        fontWeight: weight,
        color,
        letterSpacing: spacing,
        lineHeight: 1.12,
        textShadow: '0 4px 40px rgba(0,0,0,0.6)',
      }}
    >
      {children}
    </div>
  );
};

export const Sub: React.FC<{children: React.ReactNode; start: number; size?: number; color?: string}> = ({
  children,
  start,
  size = 34,
  color = C.dim,
}) => {
  const frame = useCurrentFrame();
  return (
    <div style={{...reveal(frame, start, 16), fontFamily: SANS, fontSize: size, color, fontWeight: 300, letterSpacing: 2}}>
      {children}
    </div>
  );
};

export const En: React.FC<{children: React.ReactNode; start: number; size?: number}> = ({children, start, size = 30}) => {
  const frame = useCurrentFrame();
  return (
    <div
      style={{
        ...reveal(frame, start, 16),
        fontFamily: ITALIC,
        fontStyle: 'italic',
        fontSize: size,
        color: C.faint,
        letterSpacing: 1,
      }}
    >
      {children}
    </div>
  );
};

export const GoldRule: React.FC<{start: number; width?: number}> = ({start, width = 120}) => {
  const frame = useCurrentFrame();
  const t = easeOut(clamp01((frame - start) / 16));
  return (
    <div
      style={{
        width: width * t,
        height: 2,
        background: `linear-gradient(90deg, transparent, ${C.gold}, transparent)`,
        opacity: t,
      }}
    />
  );
};