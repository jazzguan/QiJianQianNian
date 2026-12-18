import React from "react";
import {
  AbsoluteFill,
  Audio,
  Sequence,
  staticFile,
  useCurrentFrame,
} from "remotion";
import { FontGate } from "../FontGate";
import { Geometry, Workshop } from "../v8/Models";
import { Create, Learn } from "../v8/Journey";
import { Caption, soft } from "../v6/Art";
import { Desktop } from "../v7/Workshop";
import { Book, Gallery, Roadmap } from "./Intro";
import { Compare, Details, Ending } from "./Lesson";
import plan from "./plan.json";

function Studio() {
  const f = useCurrentFrame();
  if (f < 314 || f >= 397) return <Workshop />;
  const t = ((f - 314) * 125) / 83,
    k = soft((t - 4) / 87);
  return (
    <>
      <Desktop
        name="issue"
        zoom={1.336 + 0.043 * k}
        x={868 + k}
        y={514 - 5 * k}
        tap={[1211, 437]}
        age={t - 114}
      />
      <Caption
        main="从上往下看，瓶口竟然封住了。"
        sub="双耳瓶　 /　 第四轮重建"
        f={t}
      />
    </>
  );
}
const scenes = [
  Book,
  Gallery,
  Roadmap,
  Geometry,
  Studio,
  Create,
  Learn,
  Compare,
  Details,
  Ending,
];
export function FilmV10() {
  return <BookFilm chapters={scenes}/>;
}
export function BookFilm({chapters}: {chapters: React.ComponentType[]}) {
  return (
    <FontGate>
      <AbsoluteFill
        style={{
          background: "#f6f0e5",
          fontFamily: "Noto Sans SC",
          color: "#172f2e",
        }}
      >
        <Audio src={staticFile("audio/bgm.wav")} />
        {chapters.map((Scene, i) => {
          const [name, start] = plan[i];
          return (
            <Sequence
              key={name}
              from={Number(start)}
              durationInFrames={
                Number(plan[i + 1]?.[1] ?? 5284) - Number(start)
              }
              name={String(name)}
            >
              <Scene />
            </Sequence>
          );
        })}
      </AbsoluteFill>
    </FontGate>
  );
}
