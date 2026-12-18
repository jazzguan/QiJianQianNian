import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import {
  Frame,
  Arch,
  at,
  txt,
  label,
  pic,
  turn,
  line,
  soft,
  ease,
  green,
  verm,
  gold,
  paper,
  seal,
} from "../v6/Art";
const center = { textAlign: "center" as const };
const enter = (f: number, start = 0, duration = 27) => ({
  opacity: soft((f - start) / duration),
  transform: "translateY(" + 22 * (1 - soft((f - start) / duration)) + "px)",
});
function BookFrame({ f }: { f: number }) {
  const a = soft((f - 286) / 45);
  return (
    <AbsoluteFill>
      {pic("v10/generated/page" + f + ".jpg", 0, 0, 1920)}
      <div
        style={{
          ...at(0, 0, 1100, 1080),
          background: "linear-gradient(90deg,#071f23a6,transparent)",
          opacity: a,
        }}
      />
      <div style={{ opacity: 1 - soft((f - 489) / 44) }}>
        {label(124, 128, 800, 31, "青 花 梅 瓶　 /　 三 维 观 察", {
          color: gold,
          ...enter(f, 302, 32),
        })}
        {line(126, 211, 157 * ease((f - 315) / 47), gold, 3)}
        {txt(
          116,
          252,
          980,
          82,
          <>
            让梅瓶<span style={{ color: gold }}>走出课本，</span>
          </>,
          { color: paper, ...enter(f, 322, 34) },
        )}
        {txt(116, 386, 955, 82, "换个角度看青花。", {
          color: paper,
          ...enter(f, 366, 38),
        })}
      </div>
    </AbsoluteFill>
  );
}
export function Book() {
  return <BookFrame f={useCurrentFrame()} />;
}
export function Gallery({ spin = false }: { spin?: boolean } = {}) {
  const f = useCurrentFrame();
  const land = soft(f / 62),
    fade = 1 - soft(f / 50);
  return (
    <Frame>
      {["song", "jade", "rose", "blue", "ming"].map((name, i) => {
        const x = [266, 594, 960, 1326, 1654][i],
          h = [384, 447, 528, 447, 384][i];
        const t = Math.max(f - [61, 45, 29, 0, 29][i], 0);
        return (
          <div key={name} style={i === 3 ? {} : enter(t, 0, 43)}>
            <Arch x={x} y={899 - h} w={h * 0.64} h={h} />
            {i !== 3 &&
              turn(
                name,
                Math.min(
                  [129, 130, 260, 391, 119][i],
                  [0, 0, 120, 178, 0][i] + 0.395 * t,
                ),
                x,
                886 - h,
                h,
              )}
          </div>
        );
      })}
      {txt(0, 52, 1920, 137, "器见千年", {
        ...center,
        letterSpacing: 22,
        ...enter(f, 21, 39),
      })}
      <div style={{ opacity: soft((f - 47) / 28) }}>{seal(1326, 85, 79)}</div>
      {label(0, 247, 1920, 44, "面向学生与文博爱好者的 AI 古瓷学习平台", {
        ...center,
        color: green,
        ...enter(f, 58, 34),
      })}
      {line(110, 940, 1700 * ease((f - 55) / 68), "#b89d6a")}
      {txt(
        0,
        960,
        1920,
        43,
        <>
          把照片变成三维模型，
          <span style={{ color: verm }}>转着看、动手画、对照学。</span>
        </>,
        { ...center, ...enter(f, 98, 35) },
      )}
      {f < 51 && (
        <AbsoluteFill style={{ opacity: fade }}>
          {pic("v10/generated/page535.jpg", 0, 0, 1920)}
          <AbsoluteFill
            style={{
              background: "linear-gradient(90deg,#071f23a6,transparent 57%)",
            }}
          />
          <div
            style={{
              ...at(1150, 800, 455, 119),
              borderRadius: "50%",
              background: "radial-gradient(ellipse,#2116086b,transparent 69%)",
              opacity: 1 - soft(f / 24),
            }}
          />
        </AbsoluteFill>
      )}
      {pic(spin ? "v11/generated/spin"+f+".png" : "v10/generated/vessel.png", 0, 0, 1920, {
        transformOrigin: "1348px 515px",
        transform:
          "translate(" +
          -22 * land +
          "px," +
          157 * land +
          "px) scale(" +
          (1 - 0.505 * land) +
          ")",
      })}
    </Frame>
  );
}
const rows = [
  ["旋转建模", "提取规则器身的半轮廓"],
  ["多视角重建", "结合正面与侧面照片"],
  ["智能体重建", "AI 生成后做几何检查"],
  ["参数化造型", "用描述、尺寸或草图生成器身"],
];
export function Roadmap() {
  const f = useCurrentFrame();
  const focus = soft((f - 338) / 57);
  const stroke = (d: string, start: number) => (
    <path
      d={d}
      stroke="#b09154"
      strokeWidth="2.5"
      fill="none"
      pathLength={1}
      strokeDasharray={1}
      strokeDashoffset={1 - soft((f - start) / 43)}
    />
  );
  return (
    <Frame chapter="技术路线" sub="输入　 /　 建模　 /　 交互学习">
      {txt(
        0,
        158,
        1920,
        63,
        <>
          从<span style={{ color: verm }}>器形</span>出发，怎样读懂一件瓷器？
        </>,
        { ...center, ...enter(f) },
      )}
      <svg width={1920} height={1080} style={at(0, 0)}>
        {rows.map((_, i) => {
          const y = 351 + i * 147;
          return (
            <g key={y} opacity={i === 0 ? 1 : 1 - 0.67 * focus}>
              {stroke(
                "M413 " +
                  (i === 3 ? 792 : 498) +
                  " C530 " +
                  (i === 3 ? 792 : 498) +
                  " 481 " +
                  y +
                  " 587 " +
                  y,
                26 + i * 22,
              )}
              {stroke(
                "M1084 " + y + " C1200 " + y + " 1144 576 1289 576",
                117 + i * 10,
              )}
            </g>
          );
        })}
      </svg>
      <div style={enter(f, 18)}>
        {pic("v8/generated/source.png", 186, 315, 157, {
          height: 252,
          objectFit: "contain",
        })}
        {txt(78, 582, 370, 43, "器物照片", { ...center, color: green })}
      </div>
      <div style={{ opacity: 1 - 0.67 * focus }}>
        <div style={enter(f, 77)}>
          {txt(61, 743, 405, 43, "自由创作", { ...center, color: green })}
          {label(44, 817, 440, 28, "文字、语音、草图、尺寸", {
            ...center,
            letterSpacing: 0,
          })}
        </div>
      </div>
      {rows.map(([a, b], i) => (
        <div key={a} style={{ opacity: i === 0 ? 1 : 1 - 0.67 * focus }}>
          <div
            style={{
              ...at(581, 296 + 147 * i, 510, 110),
              ...enter(f, 45 + 22 * i),
            }}
          >
            {txt(0, 0, 510, 46, a, {
              ...center,
              color: i === 0 && focus > 0.5 ? verm : green,
            })}
            {label(0, 72, 510, 29, b, { ...center, letterSpacing: 1 })}
          </div>
        </div>
      ))}
      <div style={enter(f, 152, 41)}>
        <Arch x={1515} y={302} w={368} h={500} />
        {turn(
          "blue",
          Math.min(391, 183 + 0.56 * Math.max(f - 152, 0)),
          1515,
          309,
          480,
        )}
        {txt(1250, 825, 530, 41, "三维器物", { ...center, color: green })}
      </div>
      {line(125, 923, 1670 * ease((f - 173) / 48), "#ac9162", 1)}
      <div style={{ opacity: 1 - soft((f - 326) / 22) }}>
        {txt(
          0,
          951,
          1920,
          42,
          "转动观察　　·　　以形搜形　　·　　馆藏对比　　·　　AI 部位讲解",
          { ...center, color: green, ...enter(f, 188) },
        )}
      </div>
      {txt(0, 949, 1920, 46, "先看这只梅瓶。一张正面照，怎样变成立体的器身？", {
        ...center,
        color: verm,
        ...enter(f, 347),
      })}
    </Frame>
  );
}
