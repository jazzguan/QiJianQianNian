import React from "react";
import { Freeze, useCurrentFrame } from "remotion";
import {
  Frame,
  at,
  txt,
  label,
  rise,
  turn,
  line,
  pic,
  ease,
  soft,
  green,
  verm,
  gold,
} from "../v6/Art";
import { Geometry, Workshop } from "../v8/Models";

const center = { textAlign: "center" as const };
export function Architecture() {
  const f = useCurrentFrame();
  const edge = (d: string, start: number) => (
    <path
      d={d}
      fill="none"
      stroke="#b38d4d"
      strokeWidth="3"
      strokeDasharray="1"
      pathLength={1}
      strokeDashoffset={1 - ease((f - start) / 44)}
    />
  );
  return (
    <Frame chapter="系统架构" sub="输入　 /　 建模　 /　 学习">
      {txt(
        0,
        155,
        1920,
        70,
        <>
          从一张照片，到<span style={{ color: verm }}>一堂古瓷课</span>
        </>,
        { ...center, ...rise(f) },
      )}
      <svg width={1920} height={1080} style={at(0, 0)}>
        {edge("M377 476H506 M377 774H506", 28)}
        {edge(
          "M888 476 C1010 476 934 617 1059 617 M888 774 C1010 774 934 617 1059 617",
          66,
        )}
        {edge("M1400 617H1515 M1499 603L1515 617L1499 631", 112)}
        {[476, 774].map((y) => (
          <circle
            key={y}
            cx={377 + 129 * soft((f - 40) / 43)}
            cy={y}
            r={6}
            fill={verm}
            opacity={ease((f - 34) / 12)}
          />
        ))}
      </svg>
      {[
        ["器物照片", "正面照，可补侧照", "重建与质检", "提取轮廓或生成网格"],
        ["自由创作", "文字、语音、草图、尺寸", "参数化建模", "按剖面生成器身"],
      ].map(([a, b, c, d], i) => (
        <div key={a} style={at(0, 395 + 298 * i)}>
          <div style={rise(f, 8 + 12 * i)}>
            {txt(49, 0, 332, 49, a, { ...center, color: green })}
            {label(9, 98, 415, 29, b, { ...center, letterSpacing: 0 })}
          </div>
          <div style={rise(f, 47 + 12 * i)}>
            {txt(501, 0, 384, 49, c, { ...center, color: green })}
            {label(479, 98, 428, 30, d, center)}
          </div>
        </div>
      ))}
      <div style={rise(f, 86, 23)}>
        <div
          style={{
            ...at(1017, 345, 410, 554),
            borderRadius: "212px 212px 4px 4px",
            background: "radial-gradient(#fffdf6,#d4c1a45c)",
            border: "2px solid #b9a385",
          }}
        />
        {turn("blue", Math.min(391, 193 + Math.max(f - 88, 0)), 1222, 385, 495)}
        {txt(955, 918, 535, 44, "三维器物", { ...center, color: green })}
      </div>
      {["以形搜形", "馆藏对比", "AI 部位讲解"].map((item, i) => (
        <div
          key={item}
          style={{ ...at(1530, 381 + i * 186, 317), ...rise(f, 128 + 18 * i) }}
        >
          {label(0, 0, 317, 26, "0" + (i + 1), { ...center, color: verm })}
          {txt(0, 52, 317, 46, item, center)}
          {line(32, 132, 254, "#bfaa87", 1)}
        </div>
      ))}
    </Frame>
  );
}
function Pipeline({ f }: { f: number }) {
  const steps = [
    ["分离器物与背景", "BiRefNet"],
    ["生成三维网格", "Hunyuan3D-2mini"],
    ["修整耳孔，检查瓶口", "结合原照与几何规则"],
  ];
  const s = f < 65 ? 0 : f < 135 ? 1 : 2;
  return (
    <Frame dark chapter="智能体重建" sub="复杂器形　 /　 粉彩双耳瓶">
      {txt(
        100,
        180,
        1690,
        76,
        <>
          双耳要留下，<span style={{ color: gold }}>耳孔也要通。</span>
        </>,
        rise(f),
      )}
      {steps.map(([a, b], i) => (
        <div
          key={a}
          style={{
            ...at(116, 377 + i * 200, 870),
            ...rise(f, [7, 58, 126][i]),
          }}
        >
          {line(0, -28, 870, "#b7b17a75", 1)}
          {label(0, 0, 115, 39, "0" + (i + 1), { color: gold })}
          {txt(110, -8, 760, 54, a, { color: s === i ? gold : "#fff8e8" })}
          {label(112, 79, 800, 34, b, { color: "#c2d7ce" })}
        </div>
      ))}
      {pic("v6/a.png", 1204, 201, 423, { opacity: 1 - soft((f - 47) / 21) })}
      {pic("v7/front.png", 1088, 180, 660, { opacity: soft((f - 47) / 21) })}
      {pic("v7/color.png", 1088, 180, 660, {
        clipPath: "inset(0 0 " + 100 * (1 - soft((f - 124) / 55)) + "% 0)",
      })}
      {s === 2 && (
        <svg style={at(0, 0)} width={1920} height={1080}>
          {[1331, 1505].map((x) => (
            <ellipse
              key={x}
              cx={x}
              cy={393}
              rx={36}
              ry={65}
              fill="none"
              stroke={gold}
              strokeWidth={4}
              pathLength={1}
              strokeDasharray="1"
              strokeDashoffset={1 - ease((f - 168) / 29)}
            />
          ))}
        </svg>
      )}
      {label(
        1030,
        960,
        780,
        31,
        ["照片前景", "基础模型生成器形", "专项修整后，复核双耳与瓶口"][s],
        { ...center, color: gold },
      )}
    </Frame>
  );
}
function Routes({ f }: { f: number }) {
  return (
    <Frame chapter="重建方案" sub="路线选择　 /　 计算成本">
      {txt(0, 155, 1920, 69, "器形不同，重建方法也不同。", {
        ...center,
        ...rise(f),
      })}
      {["梅瓶", "扁壶", "双耳瓶"].map((name, i) => (
        <div
          key={name}
          style={{ ...at(119 + 578 * i, 258, 526, 735), ...rise(f, i * 8) }}
        >
          {i === 0
            ? turn(
                "blue",
                Math.min(391, 292 + Math.floor(f * 0.55)),
                263,
                0,
                494,
              )
            : i === 1
              ? pic("v8/generated/flask.png", 14, 4, 498, {
                  height: 488,
                  objectFit: "contain",
                })
              : pic(
                  "v7/generated/r" +
                    Math.min(129, 88 + Math.floor(f / 4)) +
                    ".png",
                  44,
                  0,
                  438,
                )}
          {txt(
            0,
            514,
            526,
            48,
            name + " · " + ["旋转成体", "多视角重建", "智能体重建"][i],
            center,
          )}
          {line(136, 611, 254, "#ba9b64")}
          {label(
            0,
            649,
            526,
            34,
            [
              "规则器形省去生成模型推理",
              "补拍侧面，约束厚度",
              "混元生成后再修整局部",
            ][i],
            { ...center, color: green, ...rise(f, 25 + i * 10) },
          )}
        </div>
      ))}
    </Frame>
  );
}
export function Methods() {
  const f = useCurrentFrame();
  if (f < 390)
    return (
      <Freeze frame={130 + Math.floor((f * 469) / 390)}>
        <Geometry />
      </Freeze>
    );
  if (f < 442)
    return (
      <Freeze frame={846 + Math.floor(((f - 390) * 65) / 52)}>
        <Geometry />
      </Freeze>
    );
  if (f < 630)
    return (
      <Freeze frame={f - 442}>
        <Workshop />
      </Freeze>
    );
  if (f < 870) return <Pipeline f={f - 630} />;
  return <Routes f={f - 870} />;
}
