import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { Opening as Guess } from "../v6/Opening";
import { Gallery as Museum, Learn as Compare, Explain as Guide, Finale as Close } from "../v6/Scenes";
import {
  Frame,
  Caption,
  Pointer,
  at,
  clamp,
  soft,
  ease,
  rise,
  txt,
  label,
  green,
  verm,
  gold,
  line,
  pic,
  turn,
} from "../v6/Art";
import data from "./contours.json";
export const Opening = () => <Guess revisit />;
export const Gallery = () => <Museum study />;

export function Screen({
  name,
  scale = 1,
  x = 720,
  y = 466,
  tap,
  t = 0,
  pen = false,
}: {
  name: string;
  scale?: number;
  x?: number;
  y?: number;
  tap?: number[];
  t?: number;
  pen?: boolean;
}) {
  const k = (scale * 4) / 3;
  const left = 960 - Math.min(1440 - 720 / scale, Math.max(720 / scale, x)) * k;
  const top = 540 - Math.min(900 - 405 / scale, Math.max(405 / scale, y)) * k;
  const n = 1 - ease((t + 24) / 24);
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      {pic("v8/generated/" + name + ".jpg", left, top, k * 1440)}
      {tap &&
        (pen ? (
          <div
            style={{
              ...at(left + tap[0] * k - 9, top + tap[1] * k - 9, 18, 18),
              background: verm,
              boxShadow: "0 0 0 9px #ba653455",
              borderRadius: 15,
            }}
          />
        ) : (
          t >= -24 && t < 30 && <Pointer x={left + tap[0] * k + 76 * n} y={top + tap[1] * k + 40 * n} t={t} />
        ))}
    </AbsoluteFill>
  );
}

export function Create() {
  const f = useCurrentFrame();
  if (f < 130) {
    const k = soft(f / 129),
      n = Math.min(15, 1 + Math.floor(14 * clamp((f - 15) / 58)));
    return (
      <>
        <Screen name={f < 78 ? "type" + n : "jade"} scale={1.065 - 0.04 * k} x={698 + 22 * k} y={469} />
        <Caption
          main={f < 62 ? "没有照片，只有一个想法呢？" : "“青白釉玉壶春瓶，小口长颈，垂腹。”"}
          f={f < 62 ? f : f - 62}
        />
      </>
    );
  }
  if (f < 214) {
    const t = f - 130;
    return (
      <>
        <Screen name="voice" scale={1.04 + 0.03 * soft(t / 83)} x={702} y={471} />
        <Caption main="换成“小口短颈”，观察瓶身比例。" sub="语音描述　 /　 示例转写" f={t} />
      </>
    );
  }
  if (f < 299) {
    const t = f - 214;
    return (
      <>
        <Screen name="size" scale={1 + 0.048 * soft(t / 83)} x={694} y={471} />
        <Caption main="也可以直接给出口径、腹径和通高。" f={t} />
      </>
    );
  }
  const t = f - 299,
    idx = Math.min(data.cursor.length - 1, Math.round((data.cursor.length - 1) * clamp((t - 9) / 122)));
  const k = soft((t - 123) / 66);
  return (
    <>
      <Screen
        name={t < 139 ? "pen" + idx : "sketch"}
        tap={t < 139 ? data.cursor[idx] : undefined}
        pen
        scale={1.385 - 0.374 * k}
        x={553 + 164 * k}
        y={524 - 49 * k}
      />
      <Caption
        main={t < 139 ? "还记得那半条轮廓吗？这次，你来画。" : "松开鼠标，它就转成了一只瓶。"}
        f={t < 139 ? t : t - 139}
      />
    </>
  );
}
export function Learn() {
  const f = useCurrentFrame();
  if (f < 130) {
    const k = soft(f / 110);
    return (
      <>
        <Screen
          name="sketch"
          x={720 + 29 * k}
          y={486 + 31 * k}
          scale={1 + 0.067 * k}
          tap={[1228, 766]}
          t={f - 118}
        />
        {txt(
          62,
          694,
          510,
          46,
          <>
            这条曲线，
            <br />
            <span style={{ color: verm }}>古人也画过吗？</span>
          </>,
          {
            background: "#f8f2e7f7",
            borderLeft: "6px solid #a0653c",
            padding: "18px 34px",
            borderRadius: 5,
            ...rise(f, 2),
          },
        )}
        {label(0, 982, 1920, 38, "把刚画的轮廓，送进馆藏里找一找。", {
          textAlign: "center",
          background: "#15322f",
          height: 105,
          color: "#fff4de",
          paddingTop: 17,
          ...rise(f, 21),
        })}
      </>
    );
  }
  if (f < 325) {
    const t = f - 130,
      k = soft((t - 39) / 106);
    return (
      <>
        <Screen
          name={t < 82 ? "atlas" : "matchSong"}
          x={618 + 102 * k}
          y={410 + 28 * k}
          scale={1.18 - 0.14 * k}
          tap={t < 82 ? [265, 293] : undefined}
          t={t - 73}
        />
        <Caption
          main={t < 82 ? "相似结果里，有一只宋代梅瓶。" : "形状越接近，图谱上的点往往也越近。"}
          sub="以形搜形　 /　 239 条器形记录　 ·　 14 维特征投影"
          f={t < 82 ? t : t - 82}
        />
      </>
    );
  }
  if (f < 392) {
    const t = f - 325;
    return (
      <Frame chapter="从一条曲线到两件馆藏" sub="宋　 /　 明">
        {txt(
          104,
          309,
          920,
          84,
          <>
            再找一只<span style={{ color: verm }}>明代</span>的，
            <br />
            比一比。
          </>,
          rise(t),
        )}
        {turn("song", 0, 1141, 243, 665)}
        {turn("ming", 0, 1578, 240, 665, rise(t, 8))}
      </Frame>
    );
  }
  return <Compare frame={260 + f - 392} />;
}
export function Explain() {
  const f = useCurrentFrame();
  if (f < 99) return <Compare frame={520 + Math.floor(f * 1.3)} />;
  const t = f - 99;
  return (
    <Guide study frame={t < 228 ? t : t < 446 ? 228 + Math.floor(((t - 228) * 199) / 218) : 427 + t - 446} />
  );
}
export function Finale() {
  const f = useCurrentFrame();
  const points = [
    [0, 0],
    [187, 229],
    [302, 424],
    [472, 649],
    [585, 780],
  ];
  const j = points.findIndex((p) => p[0] > f);
  const [a, b] = points[j - 1],
    [c, d] = points[j];
  return <Close study frame={Math.floor(b + ((d - b) * (f - a)) / (c - a))} />;
}
