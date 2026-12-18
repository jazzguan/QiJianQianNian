import React from "react";
import { Img, staticFile, useCurrentFrame } from "remotion";
import { Workshop } from "../v8/Models";
import { Caption, Pointer, soft } from "../v6/Art";
import { Replay, splitAt } from "./Replay";
const lines: [number, string, string][] = [
  [0, "这只双耳瓶，智能体一次就能做好吗？", "任务回放　 /　 双耳瓶"],
  [
    79,
    "分离背景后，TripoSR 从正面照生成网格。",
    "BiRefNet 抠图　 →　 单图建形",
  ],
  [198, "俯视检查发现，初版的瓶口被封住了。", "V1　 /　 几何与视觉联合检查"],
  [280, "智能体保留外壁，向内开腔。", "自动修复　 /　 拖动对比两版瓶口"],
  [374, "复检确认，第二版的瓶口已经打开。", "V2　 /　 对称性仍需复核"],
  [456, "同一张照片，再看混元重建的整器。", "独立任务　 /　 混元 2mini"],
];
export function Agent() {
  const f = useCurrentFrame(),
    t = f - 244;
  if (t < 0 || t >= 546) return <Workshop />;
  const [at, main, sub] = [...lines].reverse().find(([start]) => t >= start)!;
  return (
    <>
      <Replay
        t={t}
        playing
        image={(path, style) => <Img src={staticFile(path)} style={style} />}
      />
      {t < 83 && (
        <Pointer
          x={267 + 165 * (1 - soft(t / 40))}
          y={838 - 150 * (1 - soft(t / 40))}
          t={t - 39}
        />
      )}
      {t >= 280 && t < 374 && (
        <Pointer
          x={617 + 5.16 * splitAt(t)}
          y={570}
          t={t < 297 ? t - 290 : Math.max(9, t - 355)}
        />
      )}
      <Caption main={main} sub={sub} f={t - at} />
    </>
  );
}
