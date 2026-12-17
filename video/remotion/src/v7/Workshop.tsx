import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { Frame, Caption, Pointer, gold, paper, ink, at, soft, rise, line, txt, label, pic } from "../v6/Art";
import report from "../../public/v7/record.json";

export function Desktop({
  name,
  zoom = 1,
  x = 720,
  y = 455,
  tap,
  age = 0,
  drag = false,
}: {
  name: string;
  zoom?: number;
  x?: number;
  y?: number;
  tap?: number[];
  age?: number;
  drag?: boolean;
}) {
  const k = (zoom * 4) / 3;
  const left = 960 - Math.max(720 / zoom, Math.min(1440 - 720 / zoom, x)) * k;
  const top = 540 - Math.max(405 / zoom, Math.min(900 - 405 / zoom, y)) * k;
  const move = drag ? 0 : 1 - soft((age + 25) / 25);
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      {pic("v7/generated/" + name + ".jpg", left, top, 1440 * k)}
      {tap && age >= -25 && age < 36 && (
        <Pointer x={left + tap[0] * k + 90 * move} y={top + tap[1] * k + 68 * move} t={age} />
      )}
    </AbsoluteFill>
  );
}

const shot = (id: string, n: number, cx: number, cy: number, height: number) =>
  pic("v7/generated/" + id + n + ".png", cx - (height * 7) / 16, cy - height / 2, (height * 7) / 8);

function Run({ t }: { t: number }) {
  const steps = [
    ["提取照片前景", "BiRefNet"],
    ["生成器身", "Hunyuan3D-2mini"],
    ["几何检查", "瓶口打开　·　网格水密"],
  ];
  const current = t < 42 ? 0 : t < 82 ? 1 : 2;
  return (
    <Frame dark chapter="智能体重建　 /　 双耳瓶" sub="本机任务回放　 ·　 离线几何检查">
      {txt(
        103,
        204,
        1000,
        75,
        <>
          改完算法，
          <br />让<span style={{ color: gold }}>智能体</span>再跑一次。
        </>,
        rise(t, 0, 11),
      )}
      {steps.map(([a, b], i) => (
        <div key={a} style={{ ...at(110, 499 + i * 125, 854, 102), ...rise(t, [5, 42, 82][i], 11) }}>
          {line(0, 0, 830, "#9b9b744d", 1)}
          {label(0, 37, 116, 32, "0" + (i + 1), { color: gold })}
          {txt(90, 30, 340, 46, a)}
          {label(423, 40, 445, 31, b, { color: "#d8cfb1", letterSpacing: 1 })}
        </div>
      ))}
      {label(
        112,
        938,
        1080,
        29,
        "同一张原照　 /　 任务耗时约 " + Math.round(report.elapsedMs / 1000) + " 秒",
        { color: "#adc6b9", ...rise(t, 70) },
      )}
      <div
        style={{
          ...at(1040, 158, 742, 753),
          borderRadius: 400,
          border: "1px solid #d8c48957",
          boxShadow: "0 0 0 31px #bea88807,0 0 0 70px #bea88805",
        }}
      />
      <div style={{ ...at(1038, 135, 751, 812), overflow: "hidden" }}>
        {pic("v6/a.png", 153, 26, 447, { opacity: 1 - soft((t - 32) / 17) })}
        {pic("v7/front.png", 32, 12, 686, { opacity: soft((t - 32) / 17) })}
        {pic("v7/front.png", 32, 12, 686, {
          filter: "brightness(.42) sepia(.45) hue-rotate(104deg)",
          opacity: 0.35 * (1 - soft((t - 72) / 14)) * soft((t - 32) / 17),
        })}
        {pic("v7/color.png", 32, 12, 686, {
          clipPath: "inset(0 0 " + 100 * (1 - soft((t - 62) / 28)) + "% 0)",
        })}
        {t >= 62 && t < 90 && (
          <div
            style={{
              ...at(85, 12 + 784 * soft((t - 62) / 28), 576, 2),
              background: "#f4cb74",
              boxShadow: "0 0 14px #ffe59e",
            }}
          />
        )}
      </div>
      {label(990, 954, 843, 32, ["正面输入", "器形白模", "原照贴图　 /　 110,000 面"][current], {
        textAlign: "center",
        color: gold,
      })}
    </Frame>
  );
}

export function Workshop({frame,study=false}:{frame?:number;study?:boolean}) {
  const local=useCurrentFrame();
  const f=frame??local;
  if (f < 73) {
    const k = soft(f / 68);
    return (
      <>
        <Desktop
          name="studio"
          zoom={1 + 0.035 * k}
          x={720 + 18 * k}
          y={463 - 1 * k}
          tap={[1320, 133]}
          age={f - 62}
        />
        <Caption main={study?"换个办法，让智能体来重建。":"还记得开头那只双耳瓶吗？"} f={f} />
      </>
    );
  }
  if (f < 187) {
    const t = f - 73,
      k = soft((t - 26) / 83);
    return (
      <>
        <Desktop
          name="intro"
          zoom={1 + 0.035 * k}
          x={720 + 21 * k}
          y={483 + 6 * k}
          tap={[1211, 384]}
          age={t - 103}
        />
        <Caption main={study?"双耳保住了。这样就算完成了吗？":"打开智能体重建，回看第四轮。"} sub="双耳瓶　 /　 实验记录" f={t} />
      </>
    );
  }
  if (f < 312) {
    const t = f - 187,
      k = soft((t - 4) / 87);
    return (
      <>
        <Desktop
          name="issue"
          zoom={1.336 + 0.043 * k}
          x={868 + 1 * k}
          y={514 - 5 * k}
          tap={[1211, 437]}
          age={t - 114}
        />
        <Caption main={study?"转到俯视，开头的问题出现了。":"我们从上往下看，才发现瓶口封住了。"} f={t} />
      </>
    );
  }
  if (f < 448) {
    const t = f - 312;
    const p = soft((t - 17) / 89);
    const i = Math.round(40 * p);
    const k = soft(t / 40);
    return (
      <>
        <Desktop
          name={"drag" + i}
          zoom={1.379 - 0.031 * k}
          x={869 - 1 * k}
          y={509 + 9 * k}
          tap={[407 + 565 * (0.03 + (0.94 * i) / 40), 523]}
          age={t < 22 ? t - 18 : t < 106 ? 5 : t - 101}
          drag
        />
        <Caption main="第五轮，沿瓶颈截面向内开腔。" sub="拖动对照　 /　 保留外壁，补出口沿和内壁" f={t} />
      </>
    );
  }
  if (f < 586) return <Run t={f - 448} />;
  if (f < 716) {
    const t = f - 586,
      k = soft(t / 98);
    return (
      <>
        <AbsoluteFill style={{ background: "#1b2e29" }}>
          <div style={{ ...at(0, 0, 1920, 1080), transform: "scale(.866)", transformOrigin: "center top" }}>
            <Desktop
              name={t < 93 ? "quad" : "top"}
              zoom={1.345 + 0.032 * k}
              x={868 + k}
              y={517 + 3 * k}
              tap={t < 93 ? [845, 681] : undefined}
              age={t - 81}
            />
          </div>
          {txt(0, 948, 1920, 49, "关掉花纹，从四个方向复核。", {
            textAlign: "center",
            color: paper,
            ...rise(t, 0, 10),
          })}
          {label(0, 1018, 1920, 29, "这件模型的内腔深度，约占器高的 35%", {
            textAlign: "center",
            color: gold,
            ...rise(t, 4, 10),
          })}
        </AbsoluteFill>
      </>
    );
  }
  const blue = f >= 846;
  const t = blue ? f - 846 : f - 716;
  const k = soft(t / 129);
  return (
    <Frame
      dark
      chapter={blue ? "成品观察　 /　 青花梅瓶" : "本机复跑　 /　 粉彩双耳瓶"}
      sub={blue ? "釉下青花　 ·　 观察肩部" : "同一张原照　 ·　 本地混元 2mini"}
    >
      <div
        style={{
          ...at(1080, 190, 673, 673),
          border: "1px solid #e6cf8544",
          borderRadius: "50%",
          boxShadow: "0 0 0 35px #f7d48606,0 0 0 97px #f7d48603",
        }}
      />
      <div style={{ ...at(0, 118, 1920, 962), overflow: "hidden" }}>
        {shot(blue ? "m" : "r", t, 1380, blue ? 456 + 45 * k : 456 + 31 * (1 - k), 952)}
      </div>
      {txt(
        100,
        298,
        992,
        86,
        blue ? (
          <>
            再看这只梅瓶，
            <br />
            花开在<span style={{ color: gold }}>哪里？</span>
          </>
        ) : (
          <>
            这一次，
            <br />
            看得见<span style={{ color: gold }}>内壁</span>了。
          </>
        ),
        rise(t),
      )}
      {line(108, 625, 110, gold, 3)}
      {txt(110, 695, 900, 49, blue ? "沿着丰肩，找一朵青花。" : "转回正面，再看双耳。", {
        color: "#cce2d6",
        ...rise(t, 27),
      })}
      {blue && (
        <svg viewBox="0 0 1920 1080" style={at(0, 0, 1920, 1080)}>
          <g opacity={soft((t - 77) / 27)}>
            <path
              d={"M680 732 H923 L" + (1250 + 6 * k) + " 572"}
              fill="none"
              stroke="#99702d"
              strokeWidth="4"
            />
            <circle cx={1256} cy={572} r={9} fill={gold} stroke={ink} strokeWidth={2} />
          </g>
        </svg>
      )}
    </Frame>
  );
}
