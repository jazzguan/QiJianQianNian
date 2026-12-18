import React from "react";
import { Img, staticFile, useCurrentFrame } from "remotion";
import { BookFilm } from "../v10/Film";
import { scenes } from "../v12/Film";
import { Replay, storySplit } from "../v12/Replay";
import { Caption, Pointer, soft } from "../v6/Art";
import { Workshop } from "../v8/Models";

const lines: [number, string, string][] = [
  [0, "给智能体一张双耳瓶的正面照。", "粉彩双耳瓶　 /　 任务回放"],
  [82, "模型建好了，瓶口也做对了吗？", "生成初版　 /　 从正面转到俯视"],
  [
    164,
    "从上往下看，瓶口竟被封住了。",
    "视觉大模型比对原照与模型　 /　 几何检测确认封口",
  ],
  [
    250,
    "智能体调用修复工具，沿瓶颈向内开腔。",
    "局部修复　 /　 保留外壁，补出内壁",
  ],
  [340, "再从上方检查，瓶口已经打开。", "第二版　 /　 瓶口复检通过"],
  [
    421,
    "模型生成后，智能体还能查错、修复、再验证。",
    "整器示意　 /　 同一原照的三维展示模型",
  ],
];
function Agent() {
  const t = useCurrentFrame() - 244;
  if (t < 0 || t >= 546) return <Workshop />;
  const [start, main, sub] = [...lines].reverse().find(([a]) => t >= a)!;
  return (
    <>
      <Replay
        t={t}
        story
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
      {t >= 250 && t < 340 && (
        <Pointer
          x={617 + 5.16 * storySplit(t)}
          y={570}
          t={t < 267 ? t - 260 : Math.max(9, t - 317)}
        />
      )}
      <Caption main={main} sub={sub} f={t - start} />
    </>
  );
}
const chapters = scenes.map((scene, i) => (i === 4 ? Agent : scene));
export function FilmV13() {
  return <BookFilm chapters={chapters} />;
}
