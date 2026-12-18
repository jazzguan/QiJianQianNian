import React from "react";
import { useCurrentFrame } from "remotion";
import {
  Frame,
  at,
  txt,
  label,
  line,
  rise,
  soft,
  ease,
  green,
  verm,
  ink,
  pic,
  turn,
} from "../v6/Art";

const rows = [
  {
    title: "找一件相似的瓷器，要等多久？",
    name: "形制指纹检索耗时",
    before: "1,224",
    after: "36",
    unit: "ms",
    left: "每次重载网格",
    right: "预存形制指纹",
    note: "同一检索环节，速度约为原来的 34 倍",
    scope: "工程测试　 /　 原方案每次加载 38 万面网格",
  },
  {
    title: "排在第一的，是同类器物吗？",
    name: "馆藏轮廓同类检索 Top-1",
    before: "80",
    after: "90",
    unit: "%",
    left: "固定权重",
    right: "学习特征权重",
    note: "20 次检索中，首位同类命中从 16 次增至 18 次",
    scope: "20 件馆藏留一验证　 /　 罐 7 件、梅瓶 9 件、瓶 4 件",
  },
  {
    title: "侧面看，瓶肩还会偏鼓吗？",
    name: "双耳瓶肩部截面厚度偏差",
    before: "16.5",
    after: "1.5",
    unit: "%",
    left: "局部校正前",
    right: "肩部圆度校正后",
    note: "本地部署　·　混元 2mini 单图基准峰值显存 4.08 GB",
    scope: "第七轮单件实验　 /　 同器高、同截面，相对混元官网参考模型",
  },
];
export function Results() {
  const f = useCurrentFrame(),
    i = Math.floor(f / 150),
    t = f % 150,
    d = rows[i];
  const p = soft(t / 148);
  return (
    <Frame
      chapter="优化成果"
      sub={["01　检索效率", "02　检索效果", "03　局部几何"][i]}
    >
      {txt(94, 188, 1720, 75, d.title, rise(t, 0, 10))}
      {label(103, 361, 1230, 39, d.name, { color: green, ...rise(t, 5) })}
      <div style={{ ...at(93, 466, 1110), ...rise(t, 9) }}>
        {[d.before, d.after].map((v, j) => (
          <div
            key={j}
            style={{
              ...at(j * 618, 0, 490),
              textAlign: "center",
              color: j ? verm : ink,
              ...rise(t, j * 14 + 9),
            }}
          >
            {txt(
              0,
              0,
              490,
              134,
              <>
                {v}
                <span style={{ fontSize: 50 }}> {d.unit}</span>
              </>,
              { fontVariantNumeric: "lining-nums" },
            )}
            {label(0, 201, 490, 36, j ? d.right : d.left)}
          </div>
        ))}
        <svg style={at(454, 61, 192, 66)} viewBox="0 0 192 66">
          <path
            d="M5 34H177L148 8M177 34L148 60"
            fill="none"
            stroke="#b28745"
            strokeWidth={5}
            pathLength={1}
            strokeDasharray="1"
            strokeDashoffset={1 - ease((t - 11) / 20)}
          />
        </svg>
      </div>
      <div
        style={{
          ...at(1237, 274, 585, 585),
          border: "2px solid #b6986055",
          borderRadius: "50%",
          boxShadow: "0 0 0 29px #ba965009,0 0 0 55px #ba965007",
        }}
      />
      {i === 0 ? (
        turn("blue", Math.round(215 + p * 154), 1534, 224, 697)
      ) : i === 1 ? (
        <>
          {turn("song", p * 97, 1402, 339, 462)}
          {turn("ming", p * 92, 1667, 334, 462)}
        </>
      ) : (
        <>
          {pic(
            "v7/generated/r" + Math.round(89 + 40 * p) + ".png",
            1240,
            215,
            580,
          )}
          <svg style={at(0, 0)} width={1920} height={1080}>
            <ellipse
              cx={1530}
              cy={516}
              rx={188}
              ry={22}
              stroke={verm}
              fill="#bf623024"
              strokeWidth={4}
              pathLength={1}
              strokeDasharray="1"
              strokeDashoffset={1 - ease((t - 12) / 30)}
            />
          </svg>
        </>
      )}
      {line(100, 849, 1088 * ease(t / 32), "#b99b69")}
      {txt(101, 884, 1720, 44, d.note, { color: green, ...rise(t, 30) })}
      {label(103, 975, 1780, 30, d.scope, { color: "#705f48", ...rise(t, 13) })}
    </Frame>
  );
}
