import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile } from "remotion";
import { FontGate } from "../FontGate";
import { Opening } from "../v6/Opening";
import { Gallery, Geometry, Create, Learn, Explain, Finale } from "../v6/Scenes";
import { Workshop } from "./Workshop";
import plan from "./plan.json";
const scenes = [Opening, Gallery, Geometry, Workshop, Create, Learn, Explain, Finale];
export function FilmV7() {
  return (
    <FontGate>
      <AbsoluteFill style={{ background: "#f6f0e5", fontFamily: "Noto Sans SC", color: "#172f2e" }}>
        <Audio src={staticFile("audio/bgm.wav")} />
        {scenes.map((Scene, i) => {
          const from = Number(plan[i][1]);
          return (
            <Sequence
              key={i}
              name={String(plan[i][0])}
              from={from}
              durationInFrames={Number(plan[i + 1]?.[1] ?? 5284) - from}
            >
              <Scene />
            </Sequence>
          );
        })}
      </AbsoluteFill>
    </FontGate>
  );
}
