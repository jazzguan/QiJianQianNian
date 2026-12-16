import React from 'react';
import {AbsoluteFill, useCurrentFrame, interpolate, Sequence} from 'remotion';
import {Stage} from '../components/Stage';
import {ModelView} from '../components/Model3D';
import {Kicker, BigTitle, Sub, En, GoldRule} from '../components/Typography';
import {C, easeOut, clamp01} from '../theme';

export const Brand: React.FC = () => {
  const frame = useCurrentFrame();
  const modelT = easeOut(clamp01(frame / 26));
  return (
    <Stage glow="rgba(201,162,39,0.10)">
      {/* 右侧 3D 梅瓶 */}
      <div
        style={{
          position: 'absolute',
          right: 60,
          top: 90,
          width: 820,
          height: 900,
          opacity: modelT,
          transform: `scale(${0.86 + 0.14 * modelT})`,
        }}
      >
        <ModelView src="models/hero-meiping.glb" width={820} height={900} speed={0.016} zoom={5.1} fit={2.5} />
      </div>
      {/* 左侧标题 */}
      <AbsoluteFill style={{justifyContent: 'center', paddingLeft: 130, paddingRight: 900}}>
        <Kicker start={4}>AI 应用与实践 · 课程结题</Kicker>
        <div style={{height: 26}} />
        <BigTitle start={6} size={150} spacing={10}>器见千年</BigTitle>
        <div style={{height: 20}} />
        <GoldRule start={16} width={200} />
        <div style={{height: 24}} />
        <En start={20} size={34}>QIJIAN QIANNIAN</En>
        <div style={{height: 18}} />
        <Sub start={26} size={38} color={C.celadon}>让每件瓷器，在数字世界转身</Sub>
      </AbsoluteFill>
    </Stage>
  );
};