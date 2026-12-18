import React, { CSSProperties, ReactNode } from "react";
import task from "../../public/v12/generated/task.json";
import report from "../../public/v7/record.json";

const ink = "#342b23",
  green = "#236357",
  gold = "#e6c58a",
  red = "#a74527";
const cream = "#fbf6e9",
  serif = '"Noto Serif SC",serif';
const at = (
  left: number,
  top: number,
  width: number,
  height?: number,
): CSSProperties => ({ position: "absolute", left, top, width, height });
const ease = (t: number) =>
  0.5 - 0.5 * Math.cos(Math.PI * Math.min(1, Math.max(0, t)));
const pane: CSSProperties = {
  background: "linear-gradient(135deg,#fffdf7,#f7f0e4)",
  border: "2px solid #ded3c1",
  borderRadius: 28,
};
const text = (
  x: number,
  y: number,
  w: number,
  s: number,
  msg: ReactNode,
  extra: CSSProperties = {},
) => (
  <div style={{ ...at(x, y, w), fontSize: s, lineHeight: 1.4, ...extra }}>
    {msg}
  </div>
);
const paths = ["提取前景", "生成网格", "联合质检", "自动修复", "复检瓶口"];
const notes = [
  "BiRefNet 分离背景",
  task.engine + " · 正面单图",
  "几何检测 + 视觉判断",
  "沿口沿向内开腔",
  "核对开口与内壁",
];
export const stops = [42, 116, 200, 280, 374, 456];
export const splitAt = (t: number) => 3 + 94 * ease((t - 290) / 78);

type Props = {
  t: number;
  story?: boolean;
  image: (path: string, style: CSSProperties) => ReactNode;
  playing?: boolean;
  seek?: (f: number) => void;
  toggle?: () => void;
};
export const storyStops = [42, 98, 164, 250, 340, 415];
export const storySplit = (t: number) => 3 + 94 * ease((t - 260) / 70);
export function Replay({
  t,
  image,
  playing,
  seek,
  toggle,
  story = false,
}: Props) {
  const beats = story ? storyStops : stops;
  const stage = beats.filter((a) => t >= a).length - 1;
  const overview = story && stage === 5;
  const other = !story && stage === 5,
    split = story ? storySplit(t) : splitAt(t);
  const transition = ease((t - 415) / 17);
  const route = story
    ? ["提取前景", "生成初版", "视觉质检", "调用修复工具", "复检瓶口"]
    : paths;
  const detail = story
    ? [
        "分离双耳瓶与背景",
        "从照片生成三维网格",
        "对照原照与模型俯视图",
        "保留外壁，向内开腔",
        "检查开口与内壁",
      ]
    : notes;
  const gen = (name: string, style: CSSProperties) =>
    image("v12/generated/" + name, style);
  const status = [
    "等待回放",
    "分离背景",
    "生成初版",
    "发现封口",
    "正在修复",
    "完成复检",
    story ? "瓶口已修复" : "独立任务",
  ][stage + 1];
  const title = [
    "正面实拍",
    "提取器物",
    "V1　/　瓶口网格",
    "V1　/　俯视检查",
    "V1 → V2　/　同角度对照",
    "V2　/　俯视复检",
    story ? "粉彩双耳瓶　/　整器示意" : "混元 2mini　/　整器",
  ][stage + 1];
  const footer = [
    "单张正面照",
    "保留双耳与器身",
    "局部放大　·　俯视",
    "瓶口被一层网格封住",
    "左侧修复后　 /　 右侧修复前",
    "已打开瓶口　·　内壁可见",
    story ? "" : "独立复跑　·　原照贴图",
  ][stage + 1];
  const mask = ease((t - 46) / 39);
  const zoom = 1 + 0.12 * ease((t - beats[1]) / (story ? 72 : 89));
  const alert =
    ease((t - beats[2] + 3) / 19) * (1 - ease((t - beats[3] + 19) / 18));
  const color = stage === 2 ? red : green;
  const icon = (n: string) => (
    <span
      style={{
        border: "1.5px solid #ac7558",
        color: "#985235",
        font: "23px " + serif,
        display: "inline-grid",
        placeItems: "center",
        width: 40,
        height: 40,
        borderRadius: 40,
        marginRight: 15,
      }}
    >
      {n}
    </span>
  );
  return (
    <div
      style={{
        ...at(0, 0, 1920, 1080),
        background: "radial-gradient(ellipse at 45% 38%,#fffdf7,#eee8db)",
        color: ink,
        fontFamily: '"Noto Sans SC",sans-serif',
        overflow: "hidden",
      }}
    >
      <style>
        {
          ".trace-btn{cursor:pointer;border:0;font:inherit;color:inherit;padding:0;background:transparent}.trace-btn:focus-visible{outline:4px solid #d59e59}"
        }
      </style>
      <div style={{ ...at(0, 0, 1920, 148), overflow: "hidden" }}>
        {image("v7/generated/intro.jpg", at(0, -110, 1920))}
      </div>
      {text(
        78,
        157,
        1160,
        30,
        <>
          <strong
            style={{
              color: green,
              borderLeft: "6px solid " + green,
              paddingLeft: 17,
              marginRight: 24,
            }}
          >
            智能体任务回放
          </strong>
          {story
            ? "粉彩双耳瓶　 /　 瓶口修复"
            : other
              ? "同一张照片　 /　 混元 2mini 整器重建"
              : "粉彩双耳瓶　 /　 " + task.engine + " 瓶口修复"}
        </>,
        { fontFamily: serif, fontWeight: 630 },
      )}
      {text(1288, 159, 552, 26, "已省略计算等待", {
        textAlign: "right",
        color: "#786750",
      })}
      <div style={{ ...at(76, 225, 374, 682), ...pane }}>
        {text(27, 26, 345, 35, <>{icon("壹")}原始照片</>, {
          fontFamily: serif,
          fontWeight: 700,
        })}
        {gen("mask.png", {
          ...at(21, 43, 326),
          filter: "drop-shadow(0 6px 6px #261b171a)",
        })}
        {stage >= 1 && !other && !overview && (
          <div
            style={{
              ...at(138, 90, 96, 34),
              border: "3px solid #b86236",
              borderRadius: "50%",
              opacity: ease((t - beats[1]) / 13),
              boxShadow: "0 0 0 4px #fff8deaa",
            }}
          />
        )}
        {text(0, 466, 370, 32, "粉彩双耳瓶", {
          fontFamily: serif,
          textAlign: "center",
          fontWeight: 720,
        })}
        {text(0, 521, 370, 25, "正面实拍　·　单图输入", {
          textAlign: "center",
          color: "#796450",
        })}
        <button
          className="trace-btn"
          onClick={toggle}
          style={{
            ...at(30, 590, 310, 65),
            background: "linear-gradient(115deg,#b29159,#876834)",
            color: "#fffaf1",
            borderRadius: 11,
            fontSize: 27,
            boxShadow: "0 7px 15px #63442124",
          }}
        >
          {(!toggle && t < 42) || (!playing && t === 0)
            ? "▶　播放任务"
            : t >= 545
              ? "↻　重新播放"
              : playing
                ? "Ⅱ　暂停回放"
                : "▶　继续回放"}
        </button>
      </div>
      <div
        style={{
          ...at(478, 225, 795, 682),
          background:
            "radial-gradient(ellipse at 46% 37%,#93785a,#463626 64%,#271e17)",
          borderRadius: 28,
          overflow: "hidden",
          color: cream,
          boxShadow: "0 8px 25px #47331b25",
        }}
      >
        {text(35, 25, 655, 29, title, {
          fontFamily: serif,
          letterSpacing: 2,
          fontWeight: 600,
        })}
        {stage <= 0 && (
          <div
            style={{
              ...at(198, 77, 399, 531),
              borderRadius: 12,
              overflow: "hidden",
            }}
          >
            {gen("source.jpg", { ...at(0, -16, 399), opacity: 1 - mask })}
            {gen("mask.png", {
              ...at(0, -16, 399),
              opacity: mask === 0 ? 0 : 1,
            })}
            {mask > 0 && mask < 1 && (
              <div
                style={{
                  ...at(0, 525 * mask, 399, 2),
                  background: gold,
                  boxShadow: "0 0 18px #f8dd92",
                }}
              />
            )}
          </div>
        )}
        {stage >= 1 && !other && (!overview || transition < 1) && (
          <>
            <div
              style={{
                ...at(139, 86, 516, 516),
                opacity: overview ? 1 - transition : 1,
                borderRadius: "100%",
                overflow: "hidden",
                boxShadow:
                  "0 0 0 2px #ddc6a1,0 0 0 13px #d8ac6714,0 10px 38px #21170766",
              }}
            >
              <div
                style={{
                  ...at(0, 0, 516, 516),
                  transform: "scale(" + zoom + ")",
                }}
              >
                {stage <= 3 && gen("v1.png", at(0, 0, 516))}
                {stage === 1 &&
                  gen("wire.png", {
                    ...at(0, 0, 516),
                    opacity: 0.72 * (1 - ease((t - beats[2] + 42) / 40)),
                    filter: "brightness(.28) sepia(.35)",
                  })}
                {stage >= 3 &&
                  gen("v2.png", {
                    ...at(0, 0, 516),
                    clipPath:
                      stage === 3
                        ? "inset(0 " + (50 + (50 - split) / zoom) + "% 0 0)"
                        : undefined,
                  })}
              </div>
              {stage === 3 && (
                <div
                  style={{
                    ...at(5.16 * split - 2, 0, 4, 516),
                    background: "#fffbe8",
                    boxShadow: "0 0 9px #302610",
                  }}
                >
                  <div
                    style={{
                      ...at(-24, 232, 51, 51),
                      borderRadius: "50%",
                      textAlign: "center",
                      background: "#fffbe8",
                      color: "#534128",
                      fontSize: 31,
                      lineHeight: "47px",
                    }}
                  >
                    ↔
                  </div>
                </div>
              )}
            </div>
            {stage === 2 && (
              <div
                style={{
                  ...at(263, 207, 270, 270),
                  border: "5px dashed #ab4525",
                  opacity: alert,
                  borderRadius: "50%",
                  transform: "scale(" + (1.17 - alert * 0.17) + ")",
                  boxSizing: "border-box",
                }}
              />
            )}
            {stage === 3 && seek && (
              <input
                type="range"
                aria-label="拖动对比瓶口"
                min={beats[3] + 10}
                max={beats[4] - 6}
                value={Math.round(t)}
                onChange={(e) => seek(Number(e.target.value))}
                style={{
                  ...at(139, 98, 516, 495),
                  opacity: 0,
                  cursor: "ew-resize",
                }}
              />
            )}
          </>
        )}
        {overview &&
          image("v13/generated/pull" + Math.round(t - 415) + ".png", {
            ...at(397.5 - 261, 36, 522),
            opacity: transition,
            filter: "drop-shadow(0 9px 18px #21140e45)",
          })}
        {other &&
          image(
            "v7/generated/r" +
              Math.round(42 + 87 * ease((t - 456) / 88)) +
              ".png",
            { ...at(153, 65, 489), objectFit: "contain" },
          )}
        {text(0, 619, 795, 28, footer, {
          background: other
            ? "linear-gradient(transparent,#30241b 45%)"
            : "transparent",
          paddingTop: other ? 8 : 0,
          textAlign: "center",
          color: "#ffebc9",
          letterSpacing: 1,
          textShadow: "0 2px 8px #251803",
        })}
      </div>
      <div style={{ ...at(1301, 225, 542, 682), ...pane }}>
        {text(
          26,
          26,
          330,
          35,
          <>
            {icon("贰")}
            {other ? "任务结果" : "迭代记录"}
          </>,
          { fontFamily: serif, fontWeight: 700 },
        )}
        {text(348, 35, 162, 25, status, {
          textAlign: "right",
          fontWeight: 650,
          color,
        })}
        {!other && (
          <>
            <div style={{ ...at(49, 131, 3, 389), background: "#ded9cd" }} />
            <div
              style={{
                ...at(
                  49,
                  131,
                  3,
                  Math.min(
                    389,
                    Math.max(
                      0,
                      (stage - 1 + ease((t - (beats[stage] ?? 0)) / 15)) * 97,
                    ),
                  ),
                ),
                background: green,
              }}
            />
            {route.map((name, i) => {
              const active = i === stage,
                done = stage > i || (i === 4 && stage === 4);
              const hue = i === 2 && stage >= 2 ? red : green;
              return (
                <button
                  className="trace-btn"
                  key={name}
                  onClick={() =>
                    seek?.(beats[i] + (i === 3 ? (story ? 45 : 48) : 32))
                  }
                  style={{
                    ...at(18, 92 + i * 97, 502, 92),
                    borderRadius: 13,
                    background: active
                      ? i === 2
                        ? "#f5e1d4"
                        : "#e2ece3"
                      : "transparent",
                    color: active ? hue : done ? ink : "#847b70",
                    textAlign: "left",
                  }}
                >
                  <span
                    style={{
                      ...at(11, 26, 42, 42),
                      borderRadius: "50%",
                      background: active || done ? hue : "#f7f3e9",
                      lineHeight: "40px",
                      color: active || done ? "#fffef6" : "#827567",
                      fontSize: 22,
                      border: "1px solid #8c826c50",
                      textAlign: "center",
                    }}
                  >
                    {i === 2 && stage >= 2 ? "!" : done ? "✓" : "0" + (i + 1)}
                  </span>
                  {text(76, 4, 400, 30, name, {
                    fontWeight: active ? 760 : 600,
                  })}
                  {text(77, 48, 415, 24, detail[i], {
                    color: active ? hue : "#796d5f",
                  })}
                  {active && i !== 2 && i !== 4 && (
                    <div
                      style={{
                        ...at(445, 31, 24, 24),
                        borderRadius: "50%",
                        border: "3px solid #99b8a9",
                        borderTopColor: green,
                        transform: "rotate(" + t * 10 + "deg)",
                      }}
                    />
                  )}
                </button>
              );
            })}
            <div style={{ ...at(28, 595, 481, 2), background: "#dbcfb9" }} />
            {text(
              31,
              613,
              480,
              25,
              [
                "待启动　 /　 自动修复",
                "输入　 /　 正面照片",
                "输出　 /　 初版 V1",
                "V1 封口　→　触发修复",
                "保留 V1　→　生成 V2",
                "V2 已开口　·　对称性待复核",
                "瓶口复检通过　·　已保留修复版",
              ][stage + 1],
              { color, fontWeight: 620 },
            )}
          </>
        )}
        {other && (
          <>
            {[
              ["建形引擎", "Hunyuan3D-2mini"],
              ["模型网格", report.faces.toLocaleString("en-US") + " 个三角面"],
              ["几何检查", "瓶口敞开，网格水密"],
            ].map(([name, note], i) => (
              <div
                key={name}
                style={{
                  ...at(35, 110 + i * 143, 465, 132),
                  borderTop: "2px solid #ddcfba",
                }}
              >
                {text(3, 16, 450, 25, name, { color: "#786750" })}
                {text(3, 64, 460, 33, note, { fontWeight: 650, color: green })}
              </div>
            ))}
            <button
              className="trace-btn"
              style={{
                ...at(38, 563, 455, 78),
                fontSize: 27,
                borderRadius: 12,
                background: "#e1eade",
                color: green,
              }}
              onClick={() => seek?.(414)}
            >
              ←　回看瓶口修复记录
            </button>
          </>
        )}
      </div>
    </div>
  );
}
