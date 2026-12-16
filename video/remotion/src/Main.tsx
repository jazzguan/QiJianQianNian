import React from 'react';
import {AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame} from 'remotion';
import {FontGate} from './FontGate';
import {db} from './beats';
import {PainMacro, PainTriad} from './shots/Act1';
import {ArchFlow, AgentSteps, ThreeTracks, Fingerprint, QualityScore, Decimation, MeasureAccuracy, CriticLoop} from './shots/Act2';
import {DemoIntro, MatrixFinale} from './shots/Act3';
import {HookReveal, BrandV2, PainV2, MultimodalIn, AgentLoopConsole, ImpactBoard, CinemaDemo, OutroV2} from './shots/V2';

const S: React.FC<{from: number; to: number; children: React.ReactNode}> = ({from, to, children}) => (
  <Sequence from={db(from)} durationInFrames={db(to) - db(from)}>{children}</Sequence>
);

// 全片重拍微冲击：每个重拍画面轻微呼吸 + 极淡闪光
const BeatPulse: React.FC = () => {
  const f = useCurrentFrame();
  const sec = f / 30;
  let d = Infinity;
  for (let i = 0; i < 81; i++) d = Math.min(d, Math.abs(sec - (0.439 + i * 2.1673)));
  const p = Math.max(0, 1 - d / 0.16);
  return <AbsoluteFill style={{pointerEvents: 'none', background: `rgba(242,239,233,${p * 0.035})`, boxShadow: `inset 0 0 160px rgba(201,162,39,${p * 0.12})`}} />;
};

export const Main: React.FC = () => {
  return (
    <FontGate>
      <AbsoluteFill style={{backgroundColor: '#0B0E13'}}>
        <Audio src={staticFile('audio/bgm.wav')} />

        {/* 第 0 幕 · 钩子：最酷的东西先抛出来 */}
        <Sequence from={0} durationInFrames={db(6)}><HookReveal /></Sequence>
        <S from={6} to={8}><BrandV2 /></S>

        {/* 第一幕 · 痛点 */}
        <S from={8} to={12}><PainV2 /></S>

        {/* 第二幕 · 方案与核心技术 */}
        <S from={12} to={14}><ArchFlow /></S>
        <S from={14} to={16}><AgentSteps /></S>
        <S from={16} to={22}><ThreeTracks /></S>
        <S from={22} to={24}><Fingerprint /></S>
        <S from={24} to={26}><QualityScore /></S>
        <S from={26} to={28}><Decimation /></S>
        <S from={28} to={30}><MeasureAccuracy /></S>
        <S from={30} to={36}><AgentLoopConsole /></S>
        <S from={36} to={39}><MultimodalIn /></S>
        <S from={39} to={41}><CriticLoop /></S>

        {/* 第三幕 · Demo（真实前端录屏） */}
        <S from={41} to={42}><DemoIntro /></S>
        <S from={42} to={50}>
          <CinemaDemo src="demo2/studio.mp4" rate={1.24} label="智能体重建工作台" en="AGENT STUDIO" callout="七个智能体协作：生成 → 评估 → 评审驳回 → 回炉 → 通过，再用一句指令精修" />
        </S>
        <S from={50} to={54}>
          <CinemaDemo src="demo2/home.mp4" rate={1.3} startFrom={64} label="首页 · 一张照片立起来" en="HOME" callout="企业级工作台入口，20 件馆藏三维文物随手旋转" />
        </S>
        <S from={54} to={58}>
          <CinemaDemo src="demo2/library.mp4" label="文物库 · 三维查看" en="LIBRARY" callout="唐宋元明清，每一件都能拖拽、缩放、看细节" />
        </S>
        <S from={58} to={62}>
          <CinemaDemo src="demo2/timeline.mp4" rate={1.07} label="时间轴 · 形态演化" en="TIMELINE" callout="沿着千年时间轴，看器型如何随朝代流变" />
        </S>
        <S from={62} to={66}>
          <CinemaDemo src="demo2/ai.mp4" rate={1.13} label="AI 讲解" en="AI EXPLAIN" callout="点选部位即时讲解，自由提问据馆藏作答" />
        </S>
        <S from={66} to={69}>
          <CinemaDemo src="demo2/learning.mp4" rate={1.3} label="学习中心" en="LEARNING" callout="63 道学习任务，答题即反馈" />
        </S>

        {/* 成果数字 */}
        <S from={69} to={75}><ImpactBoard /></S>

        {/* 收束 */}
        <S from={75} to={80}><MatrixFinale /></S>
        <Sequence from={db(80)} durationInFrames={5284 - db(80)}><OutroV2 /></Sequence>

        <BeatPulse />
      </AbsoluteFill>
    </FontGate>
  );
};
