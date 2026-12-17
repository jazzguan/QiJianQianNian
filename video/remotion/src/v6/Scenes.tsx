import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import {
  Frame,
  Arch,
  Screen,
  Caption,
  Pointer,
  ink,
  green,
  verm,
  gold,
  paper,
  serif,
  sans,
  at,
  ease,
  soft,
  clamp,
  rise,
  line,
  txt,
  label,
  seal,
  pic,
  turn,
} from "./Art";

export function Gallery({study=false}:{study?:boolean}) {
  const f = useCurrentFrame();
  if (f < 260) {
    const k = soft(f / 122),
      q = f - 130;
    return (
      <Frame chapter="双耳瓶" sub="成品观察　 /　 从口沿到圈足">
        <Arch x={1360} y={170} w={670} h={845} />
        <div style={{ ...at(1025, 170, 670, 845), overflow: "hidden", borderRadius: "335px 335px 8px 8px" }}>
          {turn("rose", f, 335, -60 + 52 * k, 1080 - 190 * k)}
        </div>
        {f < 130 ? (
          <div style={{ opacity: 1 - soft((f - 119) / 11) }}>
            {label(130, 314, 800, 34, study ? "课本上，一件瓷器" : "只为一个瓶口，", { color: green, ...rise(f) })}
            {txt(
              122,
              388,
              960,
              86,
              <>
                {study ? <>往往只让我们<br/><span style={{color:verm}}>看见一面。</span></> : <>为什么还要<br/><span style={{color:verm}}>一遍遍改？</span></>}
              </>,
              rise(f, 12),
            )}
            {line(134, 708, 130 * ease((f - 23) / 32), verm, 4)}
          </div>
        ) : (
          <>
            {txt(120, 304, 904, 74, <>{study ? "如果能把它" : "学看一件瓷器，"}</>, rise(q))}
            {txt(
              120,
              431,
              1010,
              92,
              <>
                {study ? <span style={{color:verm}}>拿在手里呢？</span> : <>得能<span style={{color:verm}}>换个角度。</span></>}
              </>,
              rise(q, 20),
            )}
            {label(126, 669, 860, 35, "看口沿，辨双耳，再看一眼圈足。", { color: green, ...rise(q, 61) })}
          </>
        )}
      </Frame>
    );
  }
  const t = f - 260;
  return (
    <Frame>
      {["song", "jade", "rose", "blue", "ming"].map((name, i) => {
        const focus = study ? soft((t-159)/36) : 0;
        const k = ease((t - [35, 19, 0, 26, 44][i]) / 28),
          h = [418, 507, 587, 507, 418][i],
          x = [266, 594, 960, 1326, 1654][i];
        return (
          <div key={name} style={{ opacity: k*(i===3?1:1-focus),transformOrigin:x+"px "+(946-h/2)+"px",transform: "translate("+ (i===3?-366*focus:0) +"px,"+((1-k)*180-(i===3?155*focus:0))+"px) scale("+(i===3?1+.63*focus:1)+")" }}>
            <Arch x={x} y={946 - h} w={h * 0.63} h={h} />
            {turn(
              name,
              [
                Math.round(t * 0.65),
                Math.min(t, 130),
                Math.min(260, 120 + t * 0.64),
                Math.min(391, 192 + t),
                Math.min(119, t * 0.6),
              ][i],
              x,
              933 - h,
              h,
            )}
          </div>
        );
      })}
      <div style={{opacity:study?1-soft((t-159)/24):1}}>{txt(0, 68, 1920, 150, "器见千年", { textAlign: "center", letterSpacing: 22, ...rise(t, 5, 23) })}
      <div style={{ opacity: ease((t - 48) / 12) }}>{seal(1348, 103, 81)}</div>
      {label(0, 288, 1920, 36, "在三维里，读懂中国古瓷。", {
        textAlign: "center",
        color: green,
        letterSpacing: 8,
        ...rise(t, 54),
      })}
      {line(89, 986, 1742 * ease((t - 16) / 52), "#987544")}</div>
    </Frame>
  );
}

export function Geometry() {
  const f = useCurrentFrame();
  if (f < 260) {
    const t = f - 121,
      s = soft((f - 100) / 39);
    return (
      <Frame chapter="一　 从照片到模型" sub="明代青花扁壶　 /　 The Met　1991.253.37">
        {txt(100, 221, 770, 75, <>只看正面，</>, rise(f))}
        {txt(
          100,
          345,
          780,
          82,
          <>
            它有<span style={{ color: verm }}>多厚？</span>
          </>,
          rise(f, 22),
        )}
        {line(105, 521, 92, verm, 4)}
        {label(
          105,
          574,
          610,
          43,
          <>
            一张照片，
            <br />
            藏着许多可能的侧面。
          </>,
          { lineHeight: 1.65, color: green, ...rise(f, 52) },
        )}
        {label(105, 810, 660, 36, "补一张侧照，约束厚度。", { color: verm, ...rise(t, 36) })}
        {[0, 1].map((v) => (
          <div
            key={v}
            style={{ ...at(v ? 1320 + 120 * (1 - s) : 1050 - 245 * s, 193, 500, 765), opacity: v ? s : 1 }}
          >
            {pic("v6/" + (v ? "side" : "front") + ".jpg", 0, 0, 500, {
              borderRadius: 16,
              boxShadow: "0 12px 24px #43261523",
            })}
            {label(0, 697, 500, 32, v ? "侧面实拍" : "正面实拍", { textAlign: "center", color: green })}
          </div>
        ))}
      </Frame>
    );
  }
  if (f < 390) {
    const t = f - 260;
    return (
      <Frame chapter="多视角重建" sub="Hunyuan3D-2mv　 /　 2.1 Paint">
        {txt(0, 170, 1920, 76, "两张实拍，重建一个扁壶。", { textAlign: "center", ...rise(t) })}
        {["正面", "侧面", "背面", "底部"].map((v, i) => (
          <div key={i} style={{ ...at(80 + i * 440, 339, 440, 520), ...rise(t, 4 + i * 12, 23) }}>
            {pic("v6/met" + i + ".png", 8, 0, 424, { mixBlendMode: "multiply" })}
            {label(0, 455, 440, 36, v, { textAlign: "center", color: i > 1 ? verm : green })}
          </div>
        ))}
        {label(0, 945, 1920, 34, "背面和底部由模型推断，仍需实拍验证。", {
          color: verm,
          textAlign: "center",
          ...rise(t, 61),
        })}
      </Frame>
    );
  }
  if (f < 781) {
    const t = f - 390;
    const current = t < 72 ? 0 : t < 138 ? 1 : t < 260 ? 2 : 3;
    const a = [0, 72, 138, 260][current];
    return (
      <Frame dark chapter="模型拆解" sub="青花梅瓶　 /　 同一份网格">
        <div
          style={{
            ...at(825, 79, 1000, 1000),
            borderRadius: "50%",
            border: "1px solid #bfab792f",
            boxShadow: "0 0 0 40px #bfab7907,0 0 0 120px #bfab7905",
          }}
        />
        {turn("blue", t, 1315, 123, 914)}
        {label(108, 232, 880, 32, ["01　 三角网格", "02　 白模", "03　 纹理映射", "04　 转动观察"][current], {
          color: gold,
          ...rise(t - a, 0, 8),
        })}
        {txt(
          100,
          325,
          900,
          88,
          [
            <>
              把表面拆成
              <br />
              <span style={{ color: gold }}>49,498 个面。</span>
            </>,
            <>
              关掉花纹，
              <br />
              只看<span style={{ color: gold }}>轮廓。</span>
            </>,
            <>
              把青花，
              <br />
              <span style={{ color: gold }}>贴回曲面。</span>
            </>,
            <>
              再转一圈，
              <br />
              <span style={{ color: gold }}>看肩和腹。</span>
            </>,
          ][current],
          rise(t - a, 2, 12),
        )}
        {line(108, 654, 110, gold, 3)}
        {label(
          110,
          712,
          748,
          36,
          [
            "放大后，每个面都是一个三角形。",
            "肩部向外鼓，越往下越收。",
            "纹饰如何绕过最宽的地方？",
            "纹样一直在变，器形却没变。",
          ][current],
          { ...rise(t - a, 13), lineHeight: 1.6 },
        )}
        {current === 0 && (
          <div
            style={{
              ...at(116, 803, 500, 210),
              overflow: "hidden",
              borderRadius: 14,
              border: "1px solid #e7c581",
            }}
          >
            {turn("blue", t, 250, -1260, 2800)}
          </div>
        )}
        {current === 3 && (
          <svg style={{ ...at(0, 0) }} width="1920" height="1080">
            {[396, 722].map((y, i) => (
              <g key={i} opacity={ease((t - 265 - i * 20) / 13)}>
                <path d={"M" + (i ? 1485 : 1559) + " " + y + " H1740"} stroke={gold} strokeWidth="2" />
                <text x="1758" y={y + 10} fill={gold} fontSize="36">
                  {i ? "腹" : "肩"}
                </text>
              </g>
            ))}
          </svg>
        )}
      </Frame>
    );
  }
  const t = f - 781;
  return (
    <Frame chapter="智能体重建" sub="从参考照片到多角度复核">
      {txt(
        105,
        184,
        1710,
        72,
        <>
          生成以后，还要<span style={{ color: verm }}>怎么检查？</span>
        </>,
        rise(t),
      )}
      {["读图与规划", "生成候选", "几何与视觉质检", "修复后复核"].map((v, i) => (
        <div key={v} style={{ ...at(105 + 439 * i, 360, 402, 510), ...rise(t, i * 21, 19) }}>
          {line(0, 0, 386, "#bea67e")}
          {label(0, 20, 386, 27, "0" + (i + 1), { color: verm })}
          {txt(0, 74, 410, 46, v)}
          {i === 0
            ? pic("v6/a.png", 98, 175, 194)
            : i === 1
              ? pic("v6/b.png", 98, 175, 194)
              : pic("v6/" + (i === 2 ? "pre" : "post") + ".png", 8, 206, 365)}
        </div>
      ))}
      {label(100, 935, 1650, 38, "双耳瓶复盘　 /　 转到俯视，检查瓶口有没有被填平。", {
        color: green,
        ...rise(t, 88),
      })}
    </Frame>
  );
}
// The captures use a 1440 × 900 CSS viewport. Move the virtual camera in those coordinates.
export function Walk({
  name,
  zoom = 1,
  center = [720, 430],
  tap,
  age = 0,
}: {
  name: string;
  zoom?: number;
  center?: number[];
  tap?: number[];
  age?: number;
}) {
  const scale = Math.max(1, zoom);
  const x = Math.max(720 / scale, Math.min(1440 - 720 / scale, center[0]));
  const y = Math.max(405 / scale, Math.min(900 - 405 / scale, center[1]));
  return (
    <>
      <Screen name={name} scale={scale} focus={[x, y]} />
      {tap && age >= -22 && age < 44 && (
        <Pointer
          x={960 + (((tap[0] - x) * 4) / 3) * scale + 86 * (1 - ease((age + 22) / 22))}
          y={540 + (((tap[1] - y) * 4) / 3) * scale + 64 * (1 - ease((age + 22) / 22))}
          t={age}
        />
      )}
    </>
  );
}
export function Workshop() {
  const f = useCurrentFrame();
  if (f < 130) {
    const k = soft((f - 36) / 88);
    return (
      <>
        <Walk
          name="home"
          zoom={1.04 + 0.39 * k}
          center={[720 - 200 * k, 421 + 13 * k]}
          tap={[252, 630]}
          age={f - 120}
        />
        <Caption main="如果手里只有一张照片呢？" f={f} />
      </>
    );
  }
  if (f < 260) {
    const t = f - 130,
      k = soft((t - 23) / 63);
    return (
      <>
        <Walk
          name="studio"
          zoom={1 + 0.31 * k}
          center={[720 - 169 * k, 463 + 59 * k]}
          tap={[200, 696]}
          age={t - 119}
        />
        <Caption main="试试这只青花梅瓶。" sub="工作台实录　 /　 照片剖面复原" f={t} />
      </>
    );
  }
  if (f < 390) {
    const t = f - 260,
      k = soft(t / 52);
    return (
      <>
        <Walk
          name={t < 56 ? "rebuilt" : t < 94 ? "white" : "wire"}
          zoom={1.02 + 0.26 * k}
          center={[749 + 111 * k, 480 + 25 * k]}
          tap={t < 75 ? [1285, 298] : [1167, 348]}
          age={t - (t < 75 ? 56 : 94)}
        />
        <Caption main={t < 56 ? "取出外轮廓，绕中轴旋转。" : "先看白模，再看三角网格。"} f={t < 56 ? t : t - 56} />
      </>
    );
  }
  if (f < 522) {
    const t = f - 390,
      v = clamp(t / 124);
    return (
      <>
        <Walk
          name={"orb" + Math.round(v * 63)}
          zoom={1.29 + 0.71 * soft(t / 122)}
          center={[720, 518 - 113 * soft(v)]}
        />
        <Caption main="拖动模型，俯看瓶口。" sub="按外形估计内腔" f={t} />
      </>
    );
  }
  if (f < 652) {
    const t = f - 522;
    return (
      <>
        <Walk
          name={t < 42 ? "evidence" : "eside"}
          zoom={1.16 + 0.09 * soft(t / 105)}
          center={[820, 522]}
          tap={[682, 751]}
          age={t - 42}
        />
        <Caption main="转到侧面，分清照片与推测。" sub="绿色来自正面实拍　 /　 蓝色由对称性补全" f={t} />
      </>
    );
  }
  const t = f - 652;
  return (
    <Frame dark chapter="同图复核" sub="本地混元 3D　 /　 智能体重建">
      {txt(
        107,
        247,
        930,
        80,
        <>
          同一张照片，
          <br />
          再让<span style={{ color: gold }}> AI </span>试一次。
        </>,
        rise(t),
      )}
      {line(113, 544, 110, gold, 3)}
      {label(
        116,
        605,
        820,
        40,
        <>
          Hunyuan3D-2mini 生成器身
          <br />
          原图回投纹样，检查网格。
        </>,
        { lineHeight: 1.7, ...rise(t, 23) },
      )}
      {label(116, 851, 976, 32, "本机实测　/　119,996 面　·　正面轮廓 IoU 0.9903", {
        color: gold,
        ...rise(t, 42),
      })}
      {label(116, 916, 940, 25, "单件模型与输入照片对照，未验证背面精度。", { color: "#bed0be", ...rise(t, 46) })}
      {turn("agent", t, 1378, 120, 928)}
    </Frame>
  );
}

export function Create() {
  const f = useCurrentFrame();
  if (f < 131) {
    const t = f,
      k = soft((t - 71) / 58),
      n = 1 + Math.floor(14 * clamp((f - 6) / 54));
    return (
      <>
        <Walk
          name={f < 68 ? "type" + n : "jadeText"}
          zoom={1.31 - 0.26 * k}
          center={[555 + 146 * k, 495 - 25 * k]}
        />
        <Caption
          main={f < 64 ? "没有照片，能不能造一只瓶？" : "“青白釉玉壶春瓶，小口长颈，垂腹。”"}
          f={f < 64 ? f : f - 64}
        />
      </>
    );
  }
  if (f < 227) {
    const t = f - 131;
    return (
      <>
        <Walk name="voice" zoom={1.07 + 0.18 * soft(t / 83)} center={[574, 490]} />
        <Caption main="换一句描述，长颈变短，肩部变宽。" sub="语音输入　 /　 示例转写" f={t} />
      </>
    );
  }
  if (f < 424) {
    const t = f - 227,
      k = soft((t - 121) / 55);
    return (
      <>
        <Walk
          name={t < 119 ? "pen" + Math.round(52 * clamp((t - 4) / 112)) : "sketch"}
          zoom={1.39 - 0.29 * k}
          center={[522 + 125 * k, 523 - 25 * k]}
        />
        <Caption
          main={t < 119 ? "只画半边，能看出是什么器形吗？" : "把这条线转一圈，器腹就鼓了起来。"}
          sub="轮廓采样　 /　 旋转成体"
          f={t < 119 ? t : t - 119}
        />
      </>
    );
  }
  const t = f - 424;
  return (
    <>
      <Walk name="size" zoom={1.04 + 0.17 * soft(t / 85)} center={[724 + 110 * soft(t / 85), 480]} />
      <Caption main="给出口径、腹径和通高，试着调整比例。" f={t} />
    </>
  );
}
import outlines from "./outlines.json";
const pair = ["宋　·　磁州窑梅瓶", "明　·　珐华莲花纹梅瓶"];
export function Bottle({ i, t, answer = false }: { i: number; t: number; answer?: boolean }) {
  const k = soft((t - 82) / 38);
  const shape = outlines[i];
  const [r, y] = shape.reduce((a, b) => (a[0] > b[0] ? a : b));
  const mix = answer ? soft((t - 87) / 52) : 0;
  const cx = 510 + i * 900 + (i ? -450 : 450) * mix,
    cy = 858 - 19 * y;
  const pts = [
    ...shape.map(([r, h]) => [cx + 19 * r, 858 - 19 * h]),
    ...shape
      .slice()
      .reverse()
      .map(([r, h]) => [cx - 19 * r, 858 - 19 * h]),
  ];
  const color = i ? verm : green;
  const ratio = 30 / (2 * r);
  const l = ease((t - 117 - i * 12) / 21);
  return (
    <>
      {turn(i ? "ming" : "song", Math.min(i ? 119 : 129, t), cx, 260, 645, {
        opacity: 1 - (answer ? 1 : 0.94) * k,
      })}
      <svg width="1920" height="1080" style={at(0, 0)}>
        <polygon
          points={pts.map((p) => p.join(",")).join(" ")}
          fill={color}
          fillOpacity={0.12 * k}
          opacity={k}
          stroke={color}
          strokeWidth="4"
          strokeLinejoin="round"
        />
        <g opacity={k} stroke={color}>
          <path d={"M" + cx + " 278v605"} strokeDasharray="7 6" strokeWidth={1.6} />
          <path d={"M" + (cx - 19 * r * l) + " " + cy + "h" + 38 * r * l} strokeWidth={4} />
          {[-1, 1].map((a) => (
            <circle key={a} cx={cx + 19 * r * a} cy={cy} r={7 * l} fill={color} />
          ))}
        </g>
      </svg>
      {!answer && txt(cx - 380, 889, 760, 40, pair[i], { textAlign: "center", color })}
      {answer ? (
        <div style={{ ...at(i ? 1210 : 147, 419, 555), textAlign: "center", ...rise(t, 133, 15) }}>
          {txt(0, 0, 555, 41, pair[i], { color })}
          {txt(0, 80, 555, 115, ratio.toFixed(2), { color })}
          {label(0, 257, 555, 33, "器高 ÷ 最大腹径", { color })}
        </div>
      ) : (
        label(cx - 300, 964, 600, 32, "从器底起　" + ((y / 30) * 100).toFixed(1) + "% 器高", {
          textAlign: "center",
          color,
          ...rise(t, 146 + i * 9),
        })
      )}
    </>
  );
}
export function Learn({frame,study=false}:{frame?:number;study?:boolean}) {
  const local = useCurrentFrame();
  const f=frame??local;
  if (f < 130) {
    const t = f - 64;
    return (
      <>
        <Walk
          name={t < 0 ? "library" : "detail"}
          zoom={t < 0 ? 1.03 + 0.16 * soft(f / 60) : 1.12 + 0.14 * soft(t / 65)}
          center={t < 0 ? [735, 428] : [720, 477]}
          tap={t < 0 ? [856, 482] : undefined}
          age={f - 58}
        />
        <Caption main={t < 0 ? "到文物库里，找一只宋代梅瓶。" : "左边看原照，右边转动模型。"} f={t < 0 ? f : t} />
      </>
    );
  }
  if (f < 260) {
    const t = f - 130,
      k = soft((t - 30) / 94);
    return (
      <>
        <Walk name="map" zoom={1.04 + 0.2 * k} center={[710 - 20 * k, 460 + 71 * k]} />
        <Caption main="在器型图谱里，形状相近的瓶子会靠得更近。" sub="239 条器形记录　 /　 14 维特征投影" f={t} />
      </>
    );
  }
  if (f < 520) {
    const t = f - 260;
    return (
      <Frame chapter="二　 学会比较" sub="统一器高　 /　 馆藏外轮廓">
        {txt(0, 151, 1920, 67, t < 139 ? "都是梅瓶，哪一只最宽处更高？" : "看这两条线。明代这只，最宽处更高。", {
          textAlign: "center",
          ...rise(t < 139 ? t : t - 139),
        })}
        {[0, 1].map((i) => (
          <Bottle key={i} i={i} t={t} />
        ))}
        {line(960, 310, 1, "#b5a389", 558)}
      </Frame>
    );
  }
  const t = f - 520;
  return (
    <Frame dark chapter="从一对梅瓶到五朝器物" sub="唐　宋　元　明　清">
      {txt(
        0,
        185,
        1920,
        78,
        <>
          如果把时间也<span style={{ color: gold }}>拉开</span>呢？
        </>,
        { textAlign: "center", ...rise(t) },
      )}
      {line(140, 830, 1640 * ease(t / 98), gold)}
      {[94820, 119681, 137198, 122443, 154732].map((id, i) => (
        <div key={id} style={{ ...at(120 + 346 * i, 343, 292, 600), ...rise(t, 7 + 14 * i, 19) }}>
          {pic("photos/cma-" + id + ".jpg", 0, 0, 292, {
            height: 418,
            objectFit: "cover",
            borderRadius: "146px 146px 4px 4px",
            border: "1px solid #efd293",
          })}
          <div style={{ ...at(137, 478, 18, 18), borderRadius: 10, background: gold }} />
          {txt(0, 531, 292, 49, "唐宋元明清"[i], { textAlign: "center", color: gold })}
        </div>
      ))}
    </Frame>
  );
}

export function Explain({frame,study=false}:{frame?:number;study?:boolean}) {
  const local = useCurrentFrame();
  const f=frame??local;
  if (f < 228) {
    const n = Math.min(112, Math.floor(f / 2)),
      i = Math.floor(n / 28),
      x = 200 + (1040 * (i + soft(n / 28 - i))) / 4;
    return (
      <>
        <Walk name={"time" + n} zoom={1.25} center={[720, 391]} />
        <div
          style={{
            ...at(960 + ((x - 720) * 5) / 3 - 19, 109, 38, 38),
            border: "4px solid #c07738",
            borderRadius: 24,
            boxShadow: "0 0 0 9px #c0773822",
          }}
        />
        <Caption main="拖动千年时间轴，观察肩、腹和口沿。" sub="相邻馆藏轮廓的插值演示" f={f} />
      </>
    );
  }
  if (f < 427) {
    const t = f - 228;
    const mode = t < 64 ? 0 : t < 125 ? 1 : 2;
    const age = t - [0, 64, 125][mode];
    return (
      <>
        <Walk
          name={["explain", "mouth", "deco"][mode]}
          zoom={mode === 0 ? 1.12 : 1.29 + 0.13 * soft(age / 70)}
          center={mode === 0 ? [730, 457] : [899, 329]}
          tap={mode === 1 ? [982, 151] : mode === 2 ? [1114, 151] : undefined}
          age={age}
        />
        <Caption
          main={(study ? ["面对宋代这只梅瓶，先问 AI。", "瓶口有什么特点？看这道外卷的唇边。", "再问一句，肩上画的是什么？"] : ["回到宋代这只梅瓶。你想先问哪里？", "点器口，看外卷的唇边。", "再点纹饰，找一找缠枝牡丹。"])[mode]}
          sub="AI 部位讲解　 /　 图像观察与馆藏引文分列"
          f={age}
        />
      </>
    );
  }
  const t = f - 427;
  return (
    <Frame dark chapter="看懂纹样" sub="宋　 /　 磁州窑梅瓶">
      <div style={{ ...at(934, 117, 950, 963), overflow: "hidden" }}>
        {turn("song", Math.min(129,t * 0.5), 470, -50 - 147 * soft(t / 93), 1520)}
      </div>
      {txt(
        110,
        300,
        830,
        85,
        <>
          肩上像伞的，
          <br />是<span style={{ color: gold }}>菊瓣纹。</span>
        </>,
        rise(t),
      )}
      {txt(112, 656, 840, 58, "瓶腹绕着缠枝牡丹。", { ...rise(t, 25), color: "#c8ddd2" })}
      {line(110, 606, 438 * ease(t / 36), gold)}
    </Frame>
  );
}

const ids = [
  94820, 111799, 119577, 125996, 284746, 119681, 134979, 153286, 311692, 149955, 137198, 140187, 122443, 140168,
  76524, 94798, 154732, 84460, 93946, 94847,
];
export function Finale({frame,study=false}:{frame?:number;study?:boolean}) {
  const local = useCurrentFrame();
  const f=frame??local;
  if (f < 229) {
    const t = f + 5;
    return (
      <Frame chapter="再看一眼" sub="同高比较　 /　 高腹比">
        {txt(0, 157, 1920, 69, f < 132 ? "拿掉纹样，哪一只更修长？" : "高腹比越大，器身越修长。", {
          textAlign: "center",
          ...rise(f < 132 ? t : f - 132),
        })}
        {[0, 1].map((i) => (
          <Bottle key={i} i={i} t={t} answer />
        ))}
        {f >= 132 &&
          label(0, 939, 1920, 38, "这两件梅瓶中，明代这件更修长。", {
            textAlign: "center",
            color: verm,
            ...rise(f, 152),
          })}
      </Frame>
    );
  }
  if (f < 424) {
    const t = f - 229;
    return (
      <Frame dark chapter="器见千年" sub="从照片到数字展厅">
        {txt(
          110,
          316,
          890,
          76,
          <>
            {study ? <>一个学期以前，<br/><span style={{color:gold}}>我们想让</span></> : <>还记得开头的<br/><span style={{color:gold}}>那只瓶子吗？</span></>}
          </>,
          rise(t),
        )}
        {label(
          116,
          625,
          820,
          42,
          <>
            {study ? "一张照片立起来。" : <>一开始，我们只想让<br/>一张照片立起来。</>}
          </>,
          { lineHeight: 1.7, ...rise(t, study ? 23 : 64) },
        )}
        {turn("rose", Math.min(260, 194 - t), 1372, 132, 963, {
          maskImage: "linear-gradient(black 86%,transparent 100%)",
        })}
      </Frame>
    );
  }
  if (f < 649) {
    const t = f - 424;
    return (
      <Frame dark>
        {ids.map((id, i) => {
          const col = Math.floor(i / 4),
            row = i % 4,
            k = ease((t - col * 12 - row * 4) / 26);
          return (
            <div
              key={id}
              style={{
                ...at(159 + col * 330, 123 + row * 221, 288, 208),
                opacity: k,
                transform: "translateY(" + (1 - k) * 134 + "px) scale(" + (k * 0.15 + 0.85) + ")",
                overflow: "hidden",
                border: "1px solid #ccaf71a1",
                borderRadius: 9,
                background: "#151918",
              }}
            >
              {pic("photos/cma-" + id + ".jpg", 0, 0, 288, {
                height: 208,
                objectFit: "contain",
                transform: "scale(" + (1 + 0.074 * soft(t / 181)) + ")",
              })}
            </div>
          );
        })}
        {Array.from("唐宋元明清").map((v, i) => (
          <div key={i}>
            {txt(159 + i * 330, 27, 288, 54, v, { color: gold, textAlign: "center", ...rise(t, i * 12) })}
          </div>
        ))}
        <AbsoluteFill
          style={{
            background: "linear-gradient(transparent,#091d1fd6 42%,#071b1deb 62%,#06141880)",
            opacity: soft((t - 84) / 34),
          }}
        />
        {txt(0, 402, 1920, 89, "后来，我们想让这段历史鲜活起来。", { textAlign: "center", ...rise(t, 97, 30) })}
        {label(0, 580, 1920, 37, "20 件三维馆藏　　/　　239 条器形记录", {
          color: gold,
          textAlign: "center",
          ...rise(t, 128),
        })}
      </Frame>
    );
  }
  const t = f - 649;
  return (
    <Frame>
      <div style={{ ...at(-187, -270, 2260, 1430), opacity: 0.06, transform: "rotate(-12deg)" }}>
        {turn("blue", 300 + t * 0.6, 1050, -120, 2100)}
      </div>
      {txt(0, 211, 1920, 165, "器见千年", { textAlign: "center", letterSpacing: 20, ...rise(t, 0, 17) })}
      <div style={{ opacity: ease(t / 16) }}>{seal(1365, 245, 88)}</div>
      {txt(0, 483, 1920, 58, "让每一次看见，都成为一次理解。", {
        textAlign: "center",
        color: green,
        ...rise(t, 10),
      })}
      {line(536, 678, 848 * ease(t / 29), "#a68854")}
      {label(0, 749, 1920, 42, "管锦泽　　张展华　　赵佳政　　张汇智", { textAlign: "center", ...rise(t, 12) })}
      {label(0, 848, 1920, 31, "山东大学　 /　 AI 应用与实践　 /　 2026", {
        color: "#77582f",
        textAlign: "center",
        ...rise(t, 16),
      })}
    </Frame>
  );
}
