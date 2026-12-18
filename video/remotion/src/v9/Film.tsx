import React from "react";
import {
  AbsoluteFill,
  Audio,
  Freeze,
  Sequence,
  staticFile,
  useCurrentFrame,
} from "remotion";
import { FontGate } from "../FontGate";
import { Opening, Learn, Create } from "../v8/Journey";
import { Gallery, Finale, Explain } from "../v6/Scenes";
import {
  Frame,
  Arch,
  turn,
  txt,
  label,
  green,
  verm,
  rise,
  seal,
  ease,
  line,
} from "../v6/Art";
import plan from "./plan.json";
import { Architecture, Methods } from "./Methods";
import { Results } from "./Results";
import { Photo, Agent } from "./Demos";

function Need() {
  const f = useCurrentFrame(),
    t = f - 270;
  if (t < 0)
    return (
      <Freeze frame={Math.floor((f * 260) / 270)}>
        <Gallery study />
      </Freeze>
    );
  return (
    <Frame>
      {txt(0, 52, 1920, 137, "器见千年", {
        textAlign: "center",
        letterSpacing: 22,
        ...rise(t),
      })}
      <div style={{ opacity: ease((t - 8) / 16) }}>{seal(1326, 85, 79)}</div>
      {label(0, 249, 1920, 44, "面向学生与文博爱好者的 AI 古瓷学习平台", {
        color: green,
        textAlign: "center",
        ...rise(t, 14),
      })}
      {["song", "jade", "rose", "blue", "ming"].map((name, i) => {
        const x = [266, 594, 960, 1326, 1654][i],
          h = [384, 447, 528, 447, 384][i];
        return (
          <div key={name} style={rise(t, 20 + Math.abs(i - 2) * 9, 26)}>
            <Arch x={x} y={899 - h} w={h * 0.64} h={h} />
            {turn(
              name,
              Math.min(
                [129, 130, 260, 391, 119][i],
                [0, 0, 120, 192, 0][i] + 0.49 * t,
              ),
              x,
              886 - h,
              h,
            )}
          </div>
        );
      })}
      {line(110, 941, 1700 * ease((t - 35) / 42), "#b89d6a")}
      {txt(
        0,
        965,
        1920,
        41,
        <>
          把照片变成三维模型，
          <span style={{ color: verm }}>转着看、动手画、对照学。</span>
        </>,
        { textAlign: "center", ...rise(t, 54) },
      )}
    </Frame>
  );
}
function Study() {
  const f = useCurrentFrame();
  if (f < 150) return <Finale study frame={Math.floor((f * 229) / 150)} />;
  if (f < 300)
    return <Explain study frame={Math.floor(((f - 150) * 228) / 150)} />;
  return <Explain study frame={228 + Math.floor(((f - 300) * 199) / 150)} />;
}
const scenes = [
  (f: number) => (
    <Freeze frame={Math.floor((f * 599) / 540)}>
      <Opening />
    </Freeze>
  ),
  () => <Need />,
  () => <Architecture />,
  () => <Methods />,
  () => <Photo />,
  () => <Agent />,
  (f: number) => (
    <Freeze frame={Math.floor((f * 521) / 390)}>
      <Create />
    </Freeze>
  ),
  (f: number) => (
    <Freeze frame={Math.floor((f * 392) / 360)}>
      <Learn />
    </Freeze>
  ),
  () => <Study />,
  () => <Results />,
  (f: number) => <Finale study frame={649 + Math.floor((f * 131) / 135)} />,
];
function Shot({ index }: { index: number }) {
  return scenes[index](useCurrentFrame());
}
export function FilmV9() {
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
        {plan.map(([name, start], index) => (
          <Sequence
            key={name}
            name={String(name)}
            from={Number(start)}
            durationInFrames={
              Number(plan[index + 1]?.[1] ?? 5284) - Number(start)
            }
          >
            <Shot index={index} />
          </Sequence>
        ))}
      </AbsoluteFill>
    </FontGate>
  );
}
