import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import {
  Frame,
  Caption,
  at,
  soft,
  ease,
  clamp,
  rise,
  txt,
  label,
  green,
  verm,
  gold,
  ink,
  paper,
  line,
  pic,
  turn,
} from "../v6/Art";
import { Workshop as Replay } from "../v7/Workshop";
import { Screen } from "./Journey";
import contour from "./contours.json";

const plate = (key: string, cx: number, cy: number, h: number, opacity = 1) =>
  pic("v8/generated/" + key + ".png", cx - (h * 7) / 16, cy - h / 2, (h * 7) / 8, { opacity });
const bg = (cx: number, cy: number, r: number) => (
  <div
    style={{
      ...at(cx - r, cy - r, r * 2, r * 2),
      borderRadius: "50%",
      border: "2px solid #d1ad6855",
      boxShadow: "0 0 0 34px #dabb7a07, 0 0 0 92px #dabb7a05",
    }}
  />
);
const head = (a: string, b: string, t: number) => (
  <>
    {txt(
      102,
      296,
      947,
      84,
      <>
        {a}
        <br />
        <span style={{ color: gold }}>{b}</span>
      </>,
      rise(t, 0, 12),
    )}
    {line(108, 589, 132 * ease(t / 19), gold, 3)}
  </>
);
const small = (s: string, t: number) =>
  label(110, 667, 835, 38, s, { color: "#c9ddd3", letterSpacing: 1, lineHeight: 1.65, ...rise(t, 16) });

function Outline({ t }: { t: number }) {
  const trace = clamp((t - 7) / 77),
    only = soft((t - 74) / 48);
  const x = 1330,
    y = 572,
    h = 811;
  return (
    <Frame dark chapter="照片复原　 /　 青花梅瓶" sub="01　提取外轮廓">
      {bg(x, y, 397)}
      {head("一只梅瓶，", "从半条线开始。", t)}
      {small("瓶身近似旋转对称，先描出一侧轮廓。", t)}
      {pic("v8/generated/source.png", x - (h * contour.ratio) / 2, y - h / 2, h * contour.ratio, {
        opacity: 1 - only,
      })}
      <svg style={at(0, 0)} width="1920" height="1080">
        <path
          d="M1330 140 V1000"
          stroke="#e3c58d"
          strokeDasharray="10 9"
          strokeWidth={2.5}
          opacity={0.8 * ease(t / 18)}
        />
        {[-1, 1].map((sign) => (
          <g key={sign} opacity={sign > 0 ? 1 : 1 - only}>
            <polyline
              points={contour.blue
                .map((r, i) =>
                  [x + sign * h * ((1 - only) * r + only * contour.profile[i]), y + h * (i / 127 - 0.5)].join(
                    ",",
                  ),
                )
                .join(" ")}
              fill="none"
              stroke={gold}
              strokeWidth={5}
              pathLength="1"
              strokeDasharray="1"
              strokeDashoffset={1 - trace}
              strokeLinejoin="round"
            />
            <circle
              r={7}
              cx={x + sign * h * contour.blue[Math.round(127 * trace)]}
              cy={y + h * (trace - 0.5)}
              fill="#fff6c6"
              opacity={1 - only}
            />
          </g>
        ))}
      </svg>
      {label(1434, 137, 350, 26, "中轴", { color: gold, ...rise(t, 28) })}
    </Frame>
  );
}
function Sweep({ t }: { t: number }) {
  return (
    <Frame dark chapter="照片复原　 /　 青花梅瓶" sub="02　旋转成体">
      {bg(1330, 572, 397)}
      {head("沿着中轴，", "转一圈。", t)}
      {label(108, 664, 600, 90, Math.round(360 * soft(t / 119)) + "°", {
        fontFamily: "Noto Serif SC",
        color: gold,
        fontVariantNumeric: "tabular-nums",
      })}
      {label(110, 843, 813, 32, "瓶肩、瓶腹和圈足，一起成形。", { color: "#bfdbcf", ...rise(t, 40) })}
      {line(1329, 145, 2, "#dfbd788c", 850)}
      {plate("spin" + t, 1330, 572, 908)}
    </Frame>
  );
}
function Finish({ t }: { t: number }) {
  const stage = t < 65 ? 0 : t < 130 ? 1 : t < 209 ? 2 : 3;
  const a = t - [0, 65, 130, 209][stage];
  const n = Math.min(
    391,
    Math.round(t < 130 ? t : t < 165 ? 130 + ((t - 130) * 32) / 35 : 162 + (229 * (t - 165)) / 225),
  );
  const q = soft((t - 211) / 131);
  return (
    <Frame
      dark
      chapter="青花梅瓶　 /　 成品模型拆解"
      sub={["03　三角网格", "04　白模", "05　纹理映射", "06　旋转观察"][stage]}
    >
      {bg(1328, 570, 410)}
      {turn("blue", n, 1328 - 96 * q, 119, 925)}
      {head(
        ["放大看，", "关掉纹饰，", "把青花", "沿着丰肩，"][stage],
        ["全是三角形。", "只看器形。", "贴回曲面。", "找一朵花。"][stage],
        a,
      )}
      {stage === 0 && (
        <>
          {label(108, 654, 770, 40, "这只梅瓶由 49,498 个面组成。", { color: gold, ...rise(t, 7) })}
          <div
            style={{
              ...at(109, 759, 510, 210),
              overflow: "hidden",
              border: "1px solid #d7b377",
              borderRadius: 13,
            }}
          >
            {turn("blue", n, 247, -1294, 2870)}
          </div>
        </>
      )}
      {stage === 1 && small("小口、短颈，肩部向外舒展。", a)}
      {stage === 2 && small("同一个模型，换上釉色和纹样。", a)}
      {stage === 3 && (
        <div
          style={{
            ...at(107, 690, 613, 225),
            borderRadius: 13,
            overflow: "hidden",
            border: "2px solid #bd9d6c",
            background: "#0b2121",
            ...rise(a, 26),
          }}
        >
          {pic(
            "v7/generated/m" + Math.min(129, Math.max(0, Math.floor((a - 27) * 0.86))) + ".png",
            -192,
            -205,
            990,
          )}
        </div>
      )}
    </Frame>
  );
}
export function Geometry() {
  const f = useCurrentFrame();
  if (f < 130) {
    const k = soft((f - 20) / 72);
    return (
      <>
        <Screen
          name="studio"
          scale={1 + 0.041 * k}
          x={720 - 21 * k}
          y={469 + 5 * k}
          tap={[212, 701]}
          t={f - 119}
        />
        <Caption main="先试试这只青花梅瓶。" sub="照片复原　 /　 输入一张正面照" f={f} />
      </>
    );
  }
  if (f < 260) return <Outline t={f - 130} />;
  if (f < 390) return <Sweep t={f - 260} />;
  if (f < 781) return <Finish t={f - 390} />;
  if (f < 846) {
    const t = f - 781;
    return (
      <>
        <Screen
          name={t < 21 ? "wire" : t < 42 ? "clay" : "color"}
          scale={1.025}
          x={732}
          y={463}
          tap={t < 21 ? [1291, 304] : [1166, 304]}
          t={t - (t < 21 ? 17 : 38)}
        />
        <Caption main="可所有瓶子都能这样转出来吗？" f={t} />
      </>
    );
  }
  const t = f - 846;
  return (
    <Frame chapter="换一件文物" sub="从旋转对称到局部附件">
      {turn("blue", 391, 398, 176, 820)}
      {txt(
        706,
        379,
        568,
        73,
        <>
          那这两只
          <br />
          <span style={{ color: verm }}>耳朵呢？</span>
        </>,
        { textAlign: "center", ...rise(t) },
      )}
      {pic("v6/a.png", 1230, 166, 473, rise(t, 1))}
      <svg style={at(0, 0)} width="1920" height="1080">
        {[1356, 1572].map((x, i) => (
          <ellipse
            key={x}
            cx={x}
            cy={377}
            rx={42}
            ry={70}
            stroke={verm}
            strokeWidth={5}
            fill="none"
            pathLength={1}
            strokeDasharray={1}
            strokeDashoffset={1 - ease((t - 16 - 6 * i) / 26)}
          />
        ))}
      </svg>
    </Frame>
  );
}

function ErrorRing({ f }: { f: number }) {
  return (
    <Frame dark chapter="双耳瓶　 /　 错误示范" sub="把双耳也算进旋转轮廓">
      {bg(1340, 580, 390)}
      {head("好好的双耳，", "怎么连成圈了？", f)}
      {small("把双耳也旋转一周，就多了一圈凸起。", f)}
      {plate("rim" + Math.min(95, f), 1340, 580, 912)}
      {label(110, 846, 775, 32, "旋转建模的边界　 /　 局部附件", { color: gold, ...rise(f, 47) })}
    </Frame>
  );
}
function Flask({ t }: { t: number }) {
  return (
    <Frame chapter="换个方向看" sub="明代青花扁壶　 /　 The Met">
      {txt(
        90,
        283,
        801,
        78,
        <>
          这只扁壶，
          <br />
          又有<span style={{ color: verm }}>多厚？</span>
        </>,
        rise(t, 0, 10),
      )}
      {label(97, 619, 734, 41, "补一张侧照，约束厚度。", { color: green, ...rise(t, 15, 12) })}
      {["front", "side"].map((n, i) => (
        <div key={n} style={{ ...at(808 + i * 495, 177, 456, 774), ...rise(t, i * 10, 15) }}>
          {pic("v6/" + n + ".jpg", 0, 0, 456, { height: 674, objectFit: "contain", borderRadius: 15 })}
          {label(0, 700, 456, 33, i ? "侧面实拍" : "正面实拍", { textAlign: "center", color: green })}
        </div>
      ))}
    </Frame>
  );
}
function Group({ t }: { t: number }) {
  return (
    <Frame chapter="三维重建" sub="同一座数字展厅">
      {txt(0, 152, 1920, 68, "器形不同，重建的方法也不同。", { textAlign: "center", ...rise(t, 0, 10) })}
      {["青花梅瓶", "青花扁壶", "粉彩双耳瓶"].map((name, i) => (
        <div
          key={name}
          style={{ ...at(119 + 578 * i, 267, 526, 730), textAlign: "center", ...rise(t, i * 8, 19) }}
        >
          {i === 0
            ? turn("blue", Math.min(391, 337 + Math.round(t / 2)), 263, 4, 557)
            : i === 1
              ? pic("v8/generated/flask.png", 4, 47, 518)
              : pic("v7/generated/r" + Math.min(129, 95 + Math.floor(t / 3)) + ".png", 18, 6, 490)}
          {txt(0, 579, 526, 45, name)}
          {label(0, 663, 526, 34, ["旋转成体", "多视角重建", "智能体重建"][i], { color: green })}
        </div>
      ))}
    </Frame>
  );
}
export function Workshop() {
  const f = useCurrentFrame();
  if (f < 105) return <ErrorRing f={f} />;
  if (f < 188) return <Flask t={f - 105} />;
  if (f >= 790) return <Group t={f - 790} />;
  const cuts = [
    [188, 0],
    [244, 73],
    [314, 187],
    [397, 312],
    [489, 448],
    [600, 586],
    [690, 716],
    [790, 846],
  ];
  const j = cuts.findIndex(([n]) => n > f);
  const [a, b] = cuts[j - 1],
    [c, d] = cuts[j];
  return <Replay study frame={Math.floor(b + ((f - a) * (d - b)) / (c - a))} />;
}
