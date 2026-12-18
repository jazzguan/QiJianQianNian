import React from "react";
import { AbsoluteFill, Freeze, useCurrentFrame } from "remotion";
import { BookFilm } from "../v10/Film";
import { Book, Gallery, Roadmap } from "../v10/Intro";
import { Compare, Details, Ending } from "../v10/Lesson";
import { Create, Learn } from "../v8/Journey";
import { Geometry } from "../v8/Models";
import { Agent } from "./Agent";
import { Caption, Pointer, pic, soft, ease } from "../v6/Art";
import { Walk } from "../v6/Scenes";

export function Photo() {
  const f = useCurrentFrame();
  if (f < 130) {
    const k = soft((f - 14) / 87);
    const width = 1920 + 125 * k,
      left = -22 * k,
      top = -70 - 64 * k;
    return (
      <AbsoluteFill>
        {pic("v9/generated/selected.jpg", left, top, width)}
        {f > 86 && (
          <Pointer
            x={left + 0.147 * width + 78 * (1 - ease((f - 86) / 30))}
            y={top + 0.487 * width}
            t={f - 116}
          />
        )}
        <Caption
          main="选一张青花梅瓶的正面照，点击「从照片重建」。"
          sub="照片复原　 /　 已省略计算等待"
          f={f}
        />
      </AbsoluteFill>
    );
  }
  if (f < 390 || f >= 846) return <Geometry />;
  // Retain the wireframe and clay studies. Complete the texture wipe at
  // local frame 684, i.e. frame 2000 in the one-based review player.
  if (f < 684) {
    const t =
      f < 520
        ? (f - 390) / 2
        : f < 620
          ? 65 + (f - 520) * 0.65
          : 130 + ((f - 620) * 32) / 64;
    return (
      <Freeze frame={390 + Math.floor(t)}>
        <Geometry />
      </Freeze>
    );
  }
  const t = f - 684;
  const k = soft(t / 154);
  return (
    <>
      <Walk
        name={"orb" + Math.round((63 * t) / 161)}
        zoom={1.01 + 0.225 * k}
        center={[720, 460 - 16 * k]}
      />
      <Pointer
        x={1080 - 330 * k}
        y={530 + 135 * k}
        t={t < 27 ? t - 18 : Math.max(10, t - 117)}
      />
      <Caption
        main={
          t < 104
            ? "拖动重建结果，换个角度看青花。"
            : "可所有瓶子都能这样转出来吗？"
        }
        sub="青花梅瓶　 /　 单图剖面复原"
        f={t < 104 ? t : t - 104}
      />
    </>
  );
}
const scenes = [
  Book,
  () => <Gallery spin />,
  Roadmap,
  Photo,
  Agent,
  Create,
  Learn,
  Compare,
  Details,
  Ending,
];
export function FilmV11() {
  return <BookFilm chapters={scenes} />;
}
