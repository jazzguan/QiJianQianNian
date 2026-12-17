import React, { CSSProperties, ReactNode } from "react";
import { AbsoluteFill, Img, staticFile, useCurrentFrame } from "remotion";
export const ink = "#193632",
  green = "#23685f",
  verm = "#a73c27",
  gold = "#edc781",
  paper = "#f7f0e3",
  serif = "Noto Serif SC",
  sans = "Noto Sans SC";
export const clamp = (x: number) => Math.max(0, Math.min(1, x));
export const ease = (t: number) => 1 - (1 - clamp(t)) ** 4;
export const soft = (t: number) => 0.5 - 0.5 * Math.cos(Math.PI * clamp(t));
export const at = (left: number, top: number, width?: number, height?: number): CSSProperties => ({
  position: "absolute",
  left,
  top,
  width,
  height,
});
export const rise = (f: number, d = 0, dur = 14): CSSProperties => ({
  opacity: ease((f - d) / dur),
  transform: "translateY(" + (1 - ease((f - d) / dur)) * 48 + "px)",
});
export const txt = (x: number, y: number, w: number, sz: number, text: ReactNode, style: CSSProperties = {}) => (
  <div style={{ ...at(x, y, w), fontFamily: serif, fontWeight: 830, lineHeight: 1.3, fontSize: sz, ...style }}>
    {text}
  </div>
);
export const label = (x: number, y: number, w: number, sz: number, text: ReactNode, style: CSSProperties = {}) =>
  txt(x, y, w, sz, text, { fontFamily: sans, fontWeight: 500, letterSpacing: 2, ...style });
export const pic = (file: string, x: number, y: number, w: number, style: CSSProperties = {}) => (
  <Img src={staticFile(file)} style={{ ...at(x, y, w), ...style }} />
);
export const turn = (id: string, f: number, x: number, y: number, h: number, style: CSSProperties = {}) =>
  pic("v6/generated/" + id + Math.round(f) + ".png", x - (h * 7) / 16, y, (h * 7) / 8, style);
export const line = (x: number, y: number, w: number, color: string, h = 2) => (
  <div style={{ ...at(x, y, w, h), background: color }} />
);
export const seal = (x: number, y: number, size = 78) => (
  <div
    style={{
      ...at(x, y, size, size),
      background: verm,
      color: paper,
      border: "3px double " + paper,
      transform: "rotate(-4deg)",
      fontFamily: serif,
      fontWeight: 900,
      lineHeight: 1.02,
      fontSize: size * 0.4,
      paddingTop: size * 0.045,
      textAlign: "center",
    }}
  >
    器见
    <br />
    千年
  </div>
);
export function Frame({
  children,
  dark = false,
  chapter,
  sub,
}: {
  children: ReactNode;
  dark?: boolean;
  chapter?: string;
  sub?: string;
}) {
  const f = useCurrentFrame();
  const edge = dark ? "#7b9080" : "#b2a586",
    color = dark ? gold : green;
  return (
    <AbsoluteFill
      style={{
        overflow: "hidden",
        background: dark
          ? "radial-gradient(ellipse at 69% 45%,#224841,#0e2728 56%,#081b20)"
          : "radial-gradient(ellipse at 50% 38%,#fffcf5,#f6f0e4 62%,#e9dcc7)",
        color: dark ? paper : ink,
      }}
    >
      <div
        style={{
          ...at(-240 + Math.sin(f / 111) * 55, 470, 2500, 1100),
          borderRadius: "50%",
          border: "1px solid " + edge,
          opacity: dark ? 0.16 : 0.21,
          transform: "rotate(-12deg)",
          boxShadow:
            "0 0 0 22px transparent,0 0 0 23px " + edge + "55,0 0 0 66px transparent,0 0 0 67px " + edge + "33",
        }}
      />
      {children}
      {chapter && (
        <>
          {label(96, 48, 1050, 26, "器 见 千 年　 /　 " + chapter, { color, letterSpacing: 4 })}
          {label(1190, 48, 638, 26, sub, { color, textAlign: "right", letterSpacing: 3 })}
          {line(94, 116, 1732, edge, 1)}
        </>
      )}
    </AbsoluteFill>
  );
}
export function Arch({ x, y, w, h }: { x: number; y: number; w: number; h: number }) {
  return (
    <div
      style={{
        ...at(x - w / 2, y, w, h),
        borderRadius: w / 2 + "px " + w / 2 + "px 8px 8px",
        background: "radial-gradient(ellipse at 50% 40%,#a1835c,#534134 65%,#32281e)",
        border: "2px solid #9b7956",
        boxShadow: "0 0 0 10px #efe7d5, 0 0 0 12px #b79d73,0 18px 35px #4524122b",
      }}
    >
      <div
        style={{
          ...at(w * 0.13, h * 0.88, w * 0.74, h * 0.09),
          borderRadius: "50%",
          background: "radial-gradient(ellipse,#1b110def,transparent 68%)",
        }}
      />
    </div>
  );
}
export function Screen({
  name,
  scale = 1,
  focus = [720, 440],
  style = {},
}: {
  name: string;
  scale?: number;
  focus?: number[];
  style?: CSSProperties;
}) {
  return (
    <div style={{ ...at(0, 0, 1920, 1080), overflow: "hidden", ...style }}>
      {pic(
        "v6/generated/" + name + ".jpg",
        960 - ((focus[0] * 4) / 3) * scale,
        540 - ((focus[1] * 4) / 3) * scale,
        1920 * scale,
      )}
    </div>
  );
}
export function Pointer({ x, y, t }: { x: number; y: number; t: number }) {
  const r = clamp(t / 19);
  return (
    <div style={{ ...at(x, y), opacity: clamp(2 - t / 22) }}>
      <div
        style={{
          ...at(-55, -55, 110, 110),
          borderRadius: 99,
          border: "5px solid #dd8e35",
          opacity: 1 - r,
          transform: "scale(" + (r + 0.15) + ")",
        }}
      />
      <svg
        width="54"
        height="66"
        style={{ transform: "scale(" + (1 - 0.28 * Math.sin(Math.PI * clamp(t / 10))) + ")" }}
      >
        <path d="M4 4L42 37L24 38L16 56Z" fill="#392a20" stroke="white" strokeWidth="3" strokeLinejoin="round" />
      </svg>
    </div>
  );
}
export function Caption({ main, sub, f }: { main: string; sub?: string; f: number }) {
  return (
    <div
      style={{
        ...at(0, 910, 1920, 170),
        background: "linear-gradient(transparent,rgba(20,26,21,.91) 60%)",
        color: "#fff8e6",
      }}
    >
      {txt(0, 55, 1920, sub ? 47 : 54, main, {
        textAlign: "center",
        ...rise(f, 0, 9),
        textShadow: "0 2px 12px #0009",
      })}
      {sub && label(0, 125, 1920, 25, sub, { color: "#ffdea2", textAlign: "center", ...rise(f, 3) })}
    </div>
  );
}
