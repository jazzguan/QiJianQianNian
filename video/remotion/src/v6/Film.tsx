import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile } from "remotion";
import { FontGate } from "../FontGate";
import { Opening } from "./Opening";
import { Gallery, Geometry, Workshop, Create, Learn, Explain, Finale } from "./Scenes";
import plan from "./plan.json";
const scenes = [Opening, Gallery, Geometry, Workshop, Create, Learn, Explain, Finale];
export function Film() {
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
