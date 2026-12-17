import React from "react";
import { AbsoluteFill, Img, useCurrentFrame, staticFile } from "remotion";
const black = "#162b2c",
  jade = "#287164",
  red = "#a43722",
  gold = "#e3b471",
  ivory = "#f2efe8",
  ser = "Noto Serif SC",
  sans = "Noto Sans SC";
const u = (t: number) => Math.min(1, Math.max(0, t));
const ease = (t: number) => 1 - (1 - u(t)) ** 4;
const s = (t: number) => 0.5 - 0.5 * Math.cos(Math.PI * u(t));
const box = (x: number, y: number, w: number, h?: number) => ({
  position: "absolute" as const,
  left: x,
  top: y,
  width: w,
  height: h,
});
const img = (n: string, x: number, y: number, w: number, props = {}) => (
  <Img src={staticFile("v6/" + n + ".png")} style={{ ...box(x, y, w), ...props }} />
);
const display = (x: number, y: number, w: number, size: number, children: React.ReactNode, styles = {}) => (
  <div style={{ ...box(x, y, w), fontFamily: ser, fontWeight: 850, fontSize: size, lineHeight: 1.24, ...styles }}>
    {children}
  </div>
);
const tag = (x: number, y: number, w: number, str: string, props = {}) =>
  display(x, y, w, 27, str, { fontFamily: sans, fontWeight: 500, letterSpacing: 3, ...props });
const lines = (x: number, y: number, len: number, vertical = false, color = "#ad9675") => (
  <div style={{ ...box(x, y, vertical ? 1 : len, vertical ? len : 1), background: color }} />
);
function Rim({ f }: { f: number }) {
  const t = s((f - 344) / 64),
    cut = s((f - 359) / 44),
    angle = 0.28 + Math.sin(t * 2.3) * 0.15;
  const p = (r: number, y: number, a: number) => [1330 + Math.cos(a) * r, 370 + y - Math.sin(a) * r * angle];
  const line = (arr: number[][], color: string, sw: number, op = 1, fill = "none") => (
    <polyline
      points={arr.map((q) => q.join(",")).join(" ")}
      stroke={color}
      strokeWidth={sw}
      opacity={op}
      fill={fill}
      strokeLinejoin="round"
    />
  );
  const seq = (n: number, fun: (t: number) => number[]) => Array.from({ length: n + 1 }, (_, i) => fun(i / n));
  const rows = (n: number, fun: (t: number) => React.ReactNode) =>
    Array.from({ length: n + 1 }, (_, i) => <React.Fragment key={i}>{fun(i / n)}</React.Fragment>);
  const R = (v: number) => 336 - 154 * (1 - Math.exp(-v * 5)) + 72 * v * v * v;
  const from = -Math.PI / 2 + cut * 1.04,
    to = Math.PI * 1.5 - cut * 1.04;
  const height = 415 * t;
  return (
    <svg width="1920" height="1080" style={{ position: "absolute", inset: 0 }}>
      {line(
        [
          [1330, 142],
          [1330, 982],
        ],
        "#9dbeb3",
        1,
        0.45,
      )}
      {rows(29, (v) =>
        line(
          seq(88, (a) => p(R(v), v * 485, Math.PI * a)),
          "#93cabc",
          1.5,
          0.26,
        ),
      )}
      {rows(28, (a) =>
        line(
          seq(35, (v) => p(R(v), v * 485, Math.PI * a)),
          "#93cabc",
          1.4,
          0.26,
        ),
      )}
      {line(
        seq(100, (a) => p(R(height / 485) - 27, height, Math.PI * 2 * a)),
        gold,
        3,
        0.9,
        "#373832",
      )}
      {rows(21, (v) =>
        line(
          seq(88, (a) => p(R((v * height) / 485) - 27, height * v, a * Math.PI)),
          gold,
          1.6,
          0.55 * t,
        ),
      )}
      {rows(26, (a) =>
        line(
          seq(40, (v) => p(R((v * height) / 485) - 27, height * v, Math.PI * a)),
          gold,
          1.8,
          0.6 * t,
        ),
      )}
      {rows(30, (v) =>
        line(
          seq(90, (a) => p(R(v), v * 485, Math.PI + (to - Math.PI) * a)),
          "#a9dcca",
          1.8,
          0.78,
        ),
      )}
      {rows(30, (v) =>
        line(
          seq(90, (a) => p(R(v), v * 485, from * (1 - a))),
          "#a9dcca",
          1.8,
          0.78,
        ),
      )}
      {rows(21, (a) =>
        line(
          seq(35, (v) => p(R(v), v * 485, from * a)),
          "#a9dcca",
          1.35,
          0.63,
        ),
      )}
      {rows(21, (a) =>
        line(
          seq(35, (v) => p(R(v), v * 485, Math.PI + (to - Math.PI) * a)),
          "#a9dcca",
          1.35,
          0.63,
        ),
      )}
      {[to, from].map((a) =>
        line(
          [
            ...seq(40, (v) => p(R(v), v * 485, a)),
            ...seq(40, (v) => p(R(((1 - v) * height) / 485) - 27, (1 - v) * height, a)),
            p(336, 0, a),
          ],
          gold,
          3,
          cut,
          "#795e3e",
        ),
      )}
      {[336, 309].map((r) =>
        line(
          seq(120, (a) => p(r, 0, from + (to - from) * a)),
          r === 336 ? "#fbf6e6" : gold,
          4,
        ),
      )}
    </svg>
  );
}
export function Opening({revisit=false}:{revisit?:boolean}) {
  const f = useCurrentFrame(),
    d = f >= 339 && f < 469,
    rev = ease((f - 78) / 12);
  const c = d ? ivory : black,
    acc = d ? gold : jade;
  const top =
    f < 209
      ? "01    /    正视"
      : f < 339
        ? "02    /    俯视"
        : d
          ? "03    /    剖面示意"
          : "04    /    同角度复核";
  const move = s((f - 143) / 32);
  return (
    <AbsoluteFill
      style={{
        fontFamily: sans,
        overflow: "hidden",
        background: d
          ? "radial-gradient(ellipse at 68% 46%,#1a3938,#0a1b1e 76%)"
          : "radial-gradient(ellipse at 53% 45%,#fffcf5 0%,#f5f1e8 66%,#e7dfd0)",
        color: c,
      }}
    >
      {lines(95, 120, 1730, false, d ? "#53716b" : "#b9ae98")}
      {tag(96, 49, 810, "器 见 千 年     /     瓷 器 三 维 重 建", { fontSize: 26, color: acc })}
      {tag(1160, 49, 668, top, { textAlign: "right", fontSize: 26, color: acc })}
      {f < 209 && (
        <>
          {[0, 1].map((i) => {
            const x = i ? 1410 : 510,
              k = (1.08 - 0.08 * ease(f / 24) + 0.018 * s(f / 130)) * (1 + 0.96 * move * i);
            return (
              <div
                key={i}
                style={{
                  ...box(x - 214, 179, 428, 720),
                  transform:
                    "translate(" +
                    (i ? -74 * move : -380 * move) +
                    "px," +
                    (i ? 345 * move : 0) +
                    "px) scale(" +
                    k +
                    ")",
                  opacity: i ? 1 : 1 - move,
                  mixBlendMode: "normal",
                }}
              >
                {img(i ? "b" : "a", 0, 0, 428)}
              </div>
            );
          })}
          {[510, 1410].map((x, i) => (
            <div
              key={i}
              style={{
                ...box(x - 280, 907, 560),
                opacity: 1 - move,
                fontSize: 39,
                fontFamily: ser,
                textAlign: "center",
                fontWeight: 700,
              }}
            >
              <span style={{ color: i ? red : jade, fontSize: 45 }}>{i ? "B" : "A"}</span>
              {f >= 78 && (
                <span
                  style={{
                    display: "inline-block",
                    opacity: rev,
                    transform: "translateY(" + (1 - rev) * 22 + "px)",
                  }}
                >
                  　{i ? "重建模型" : "原始照片"}
                </span>
              )}
            </div>
          ))}
          <div style={{ opacity: 1 - move, ...box(690, 0, 540, 1080), textAlign: "center" }}>
            {lines(270, 219, 89, true)}
            {display(0, 358, 540, 91, "哪一边")}
            {display(
              0,
              485,
              540,
              95,
              <>
                是<span style={{ color: red }}>照片</span>？
              </>,
              { opacity: ease((f - 9) / 11), transform: "translateY(" + (1 - ease((f - 9) / 11)) * 40 + "px)" },
            )}
            {lines(270, 680, 117, true)}
          </div>
          {f >= 143 && (
            <div style={{ opacity: ease((f - 143) / 11) }}>
              {tag(155, 365, 600, "双耳瓶   /   第四轮重建", { color: jade })}
              {display(
                150,
                435,
                850,
                100,
                <>
                  换个角度，
                  <br />
                  <span style={{ color: red }}>看瓶口。</span>
                </>,
              )}
              <svg width={1920} height={1080} style={{ position: "absolute", inset: 0, opacity: move }}>
                <ellipse
                  cx={1336}
                  cy={245}
                  rx={334}
                  ry={68}
                  stroke={red}
                  fill="none"
                  strokeWidth={4}
                  strokeDasharray={1500}
                  strokeDashoffset={1500 * (1 - ease((f - 168) / 24))}
                />
              </svg>
            </div>
          )}
        </>
      )}
      {f >= 209 && f < 339 && (
        <>
          {display(127, 370, 734, 88, "模型的瓶口，")}
          {display(122, 496, 850, 120, "竟然封死了。", {
            color: red,
            opacity: ease((f - 274) / 7),
            transform: "scale(" + (1 + 0.22 * (1 - ease((f - 274) / 10))) + ")",
            transformOrigin: "left center",
          })}
          {tag(132, 724, 710, "双耳瓶   /   第四轮重建", { color: jade })}
          <div
            style={{
              ...box(900, 181, 880, 760),
              mixBlendMode: "normal",
              clipPath: "circle(339px at 50% 50%)",
              transform: "scale(" + (0.92 + 0.08 * ease((f - 209) / 18) + (0.042 * (f - 209)) / 130) + ")",
            }}
          >
            {img("pre", 96, 139, 688, { maskImage: "linear-gradient(black 87%,transparent 100%)" })}
          </div>
          <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
            <circle cx="1340" cy="561" r="376" fill="none" stroke="#bbae92" strokeWidth="2" />
            <circle
              cx="1340"
              cy="561"
              r="361"
              fill="none"
              stroke={red}
              strokeWidth={4}
              strokeDasharray="2300"
              strokeDashoffset={2300 * (1 - s((f - 222) / 53))}
              transform="rotate(-90 1340 561)"
            />
            {Array.from({ length: 72 }, (_, i) => (
              <path
                d={"M1340 185 v-" + (i % 6 ? 9 : 25)}
                stroke="#a69b82"
                strokeWidth={i % 6 ? 1 : 3}
                transform={"rotate(" + i * 5 + " 1340 561)"}
              />
            ))}
          </svg>
        </>
      )}
      {d && (
        <>
          <Rim f={f} />
          {tag(139, 294, 720, "几何修复    /    瓶颈截面", { color: gold })}
          {display(130, 371, 800, 98, "沿着瓶颈，")}
          {display(132, 508, 808, 110, "向内开腔。", {
            color: gold,
            opacity: ease((f - 364) / 13),
            transform: "translateY(" + (1 - ease((f - 364) / 13)) * 36 + "px)",
          })}
          {lines(139, 722, 115, false, gold)}
          {tag(139, 770, 850, "保留外壁，补出口沿和内壁。", {
            color: "#c7dbd3",
            opacity: ease((f - 394) / 12),
            fontSize: 38,
          })}
        </>
      )}
      {f >= 469 && (
        <>
          {display(
            0,
            162,
            1920,
            75,
            <>
              {revisit ? <>同一张照片，<span style={{ color: jade }}>瓶口怎么打开的？</span></> : <>同一张照片，<span style={{ color: jade }}>再看瓶口。</span></>}
            </>,
            { textAlign: "center" },
          )}
          {lines(960, 324, 515, true)}
          {[0, 1].map((i) => (
            <div
              key={i}
              style={{
                ...box(i ? 1030 : 130, 332, 760, 555),
                mixBlendMode: "normal",
                transform:
                  "translateY(" +
                  (1 - ease((f - 469 - i * 9) / 14)) * 48 +
                  "px) scale(" +
                  (1 + 0.024 * s((f - 469) / 128)) +
                  ")",
                opacity: i ? ease((f - 478) / 12) : 1,
              }}
            >
              {img(i ? "post" : "pre", 0, 0, 760, { maskImage: "linear-gradient(black 84%,transparent 100%)" })}
            </div>
          ))}
          {tag(88, 907, 840, "第四轮    /    瓶口封闭", { color: red, textAlign: "center", fontSize: 38 })}
          {tag(990, 907, 840, "第五轮    /    生成内腔", {
            color: jade,
            textAlign: "center",
            fontSize: 38,
            opacity: ease((f - 482) / 13),
          })}
        </>
      )}
    </AbsoluteFill>
  );
}
