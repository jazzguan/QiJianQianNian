import React from 'react';
import {AbsoluteFill, useCurrentFrame, interpolate} from 'remotion';
import {Stage} from '../components/Stage';
import {BigTitle, Sub, En, GoldRule} from '../components/Typography';
import {C, SERIF, SANS, easeOut, clamp01} from '../theme';

const TEAM = ['管锦泽', '张展华', '赵佳政', '张汇智'];

export const Outro: React.FC = () => {
  const frame = useCurrentFrame();
  const fade = interpolate(frame, [60, 84], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill style={{opacity: fade}}>
      <Stage glow="rgba(201,162,39,0.1)">
        <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center'}}>
          <BigTitle start={2} size={110} spacing={6}>让千年，被看见。</BigTitle>
          <div style={{height: 30}} />
          <GoldRule start={16} width={220} />
          <div style={{height: 40}} />
          <div style={{display: 'flex', gap: 40, opacity: easeOut(clamp01((frame - 22) / 16))}}>
            {TEAM.map((n) => (
              <span key={n} style={{fontFamily: SERIF, fontSize: 38, fontWeight: 700, color: C.moon, letterSpacing: 3}}>{n}</span>
            ))}
          </div>
          <div style={{height: 26}} />
          <Sub start={30} size={26} color={C.dim}>AI 应用与实践 · 课程结题 · 山东大学</Sub>
          <div style={{height: 14}} />
          <En start={38} size={22}>BGM · 秋成《若如初见》</En>
        </AbsoluteFill>
      </Stage>
    </AbsoluteFill>
  );
};