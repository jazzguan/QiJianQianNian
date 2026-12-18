import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { Walk } from "../v6/Scenes";
import { Desktop, Workshop } from "../v7/Workshop";
import { Screen } from "../v8/Journey";
import {
  Frame,
  Caption,
  Pointer,
  at,
  txt,
  label,
  pic,
  green,
  verm,
  soft,
  ease,
  line,
  rise,
} from "../v6/Art";
import report from "../../public/v7/record.json";
const center = { textAlign: "center" as const };
function Pair({ f, rose = false }: { f: number; rose?: boolean }) {
  const k = soft(f / 100);
  return (
    <Frame
      chapter={rose ? "智能体重建　 /　 粉彩双耳瓶" : "照片复原　 /　 青花梅瓶"}
      sub="同一张正面照　 /　 输入与输出"
    >
      {txt(
        0,
        145,
        1920,
        63,
        rose ? "再看双耳，瓶口也打开了。" : "同一件梅瓶，现在可以转着看。",
        { ...center, ...rise(f) },
      )}
      {line(959, 275, 2, "#b99d66", 604)}
      {pic(rose ? "v6/a.png" : "v8/generated/source.png", 223, 269, 610, {
        height: 600,
        objectFit: "contain",
        ...rise(f, 1),
      })}
      <div
        style={{
          ...at(rose ? 1036 : 1087, 263, rose ? 705 : 604, rose ? 616 : 597),
          overflow: "hidden",
          borderRadius: 26,
          ...rise(f, 5),
        }}
      >
        {rose
          ? pic(
              "v7/generated/r" +
                Math.min(129, 91 + Math.floor(f * 0.45)) +
                ".png",
              80,
              0,
              545,
            )
          : pic(
              "v6/generated/orb" + Math.round(22 * k) + ".jpg",
              -577,
              -308,
              1758,
            )}
      </div>
      {txt(89, 917, 884, 46, "输入照片", { ...center, color: green })}
      {txt(
        946,
        917,
        884,
        46,
        rose ? "本地混元生成与几何修整" : "剖面重建与原照贴图",
        { ...center, color: verm },
      )}
      {label(
        0,
        1002,
        1920,
        27,
        rose
          ? "单图重建　 /　 内腔深度与背面纹饰由模型推断"
          : "单图重建　 /　 不可见区域由算法补全",
        { ...center, color: "#725c48" },
      )}
    </Frame>
  );
}
export function Photo() {
  const f = useCurrentFrame();
  if (f < 72)
    return (
      <>
        <Screen
          name="studio"
          y={454}
          scale={1 + 0.045 * soft(f / 71)}
          tap={[217, 596]}
          t={f - 64}
        />
        <Caption
          main="先拍一张正面照，保留完整的口沿和圈足。"
          sub="实操一　 /　 照片复原"
          f={f}
        />
      </>
    );
  if (f < 159) {
    const t = f - 72,
      k = soft(t / 78);
    return (
      <AbsoluteFill>
        {pic(
          "v9/generated/selected.jpg",
          -20 - 65 * k,
          -75 - 144 * k,
          1960 + 290 * k,
        )}
        {t > 43 && (
          <Pointer
            x={
              -20 -
              65 * k +
              (1960 + 290 * k) * 0.147 +
              50 * (1 - ease((t - 44) / 30))
            }
            y={-75 - 144 * k + (1960 + 290 * k) * 0.487}
            t={t - 75}
          />
        )}
        <Caption
          main="选中青花梅瓶，点击「从照片重建」。"
          sub="正面照 1 张　 /　 已省略计算等待"
          f={t}
        />
      </AbsoluteFill>
    );
  }
  if (f < 285) {
    const t = f - 159,
      k = soft(t / 120);
    return (
      <>
        <Walk
          name={t < 42 ? "wire" : t < 83 ? "white" : "rebuilt"}
          zoom={1.09 + 0.18 * k}
          center={[775 + 74 * k, 478]}
          tap={t < 48 ? [1287, 300] : [1165, 300]}
          age={t - (t < 48 ? 40 : 81)}
        />
        <Caption
          main="沿轮廓建出网格，再把青花贴回瓶身。"
          sub="线框　 /　 白模　 /　 纹饰"
          f={t}
        />
      </>
    );
  }
  if (f < 420) {
    const t = f - 285,
      k = soft(t / 134),
      idx = Math.round((63 * t) / 134);
    const zoom = 1.06 + 0.49 * k;
    return (
      <>
        <Walk name={"orb" + idx} zoom={zoom} center={[720, 463 - 38 * k]} />
        <Pointer
          x={960 + ((86 - 232 * k) * zoom * 4) / 3}
          y={540 + ((0 + 122 * k) * zoom * 4) / 3}
          t={t < 15 ? t : Math.max(14, t - 93)}
        />
        <Caption
          main="拖动模型，从正面转到俯视。"
          sub="瓶口可见，内腔形状由外轮廓估计"
          f={t}
        />
      </>
    );
  }
  return <Pair f={f - 420} />;
}
function PickRose({ t }: { t: number }) {
  const selected = t >= 28;
  return (
    <Frame
      chapter="智能体重建　 /　 照片输入"
      sub="同一张原照　 /　 粉彩双耳瓶"
    >
      {txt(
        115,
        285,
        976,
        76,
        <>
          还记得开头那只
          <br />
          <span style={{ color: verm }}>双耳瓶吗？</span>
        </>,
        rise(t),
      )}
      {line(120, 568, 171 * ease(t / 19), "#aa8344", 3)}
      {label(120, 641, 920, 40, "选择原照，先检查拍摄质量。", {
        color: green,
        ...rise(t, 10),
      })}
      {label(120, 767, 920, 30, "本地混元 2mini　 /　 瓶口自动判断", {
        color: "#795f41",
        ...rise(t, 23),
      })}
      <div
        style={{
          ...at(1082, 167, 615, 836),
          overflow: "hidden",
          borderRadius: 18,
          boxShadow: "0 12px 49px #5a401725",
        }}
      >
        {pic(
          "v9/generated/" + (selected ? "rose" : "upload") + ".jpg",
          0,
          selected ? -145 * soft((t - 37) / 43) : 0,
          615,
        )}
        {!selected && <Pointer x={467} y={620} t={t - 23} />}
      </div>
    </Frame>
  );
}
export function Agent() {
  const f = useCurrentFrame();
  if (f < 55)
    return (
      <>
        <Desktop name="studio" y={449} tap={[1320, 133]} age={f - 48} />
        <Caption
          main="带双耳的瓶子，改用智能体重建。"
          sub="实操二　 /　 粉彩双耳瓶"
          f={f}
        />
      </>
    );
  if (f < 147) return <PickRose t={f - 55} />;
  if (f < 224) {
    const t = f - 147;
    return (
      <>
        <Desktop
          name="intro"
          y={485}
          zoom={1 + 0.04 * soft(t / 75)}
          tap={[218, 774]}
          age={t - 68}
        />
        <Caption
          main="打开实验记录，回看双耳瓶的重建过程。"
          sub="历史实验回放　 /　 第四轮与第五轮"
          f={t}
        />
      </>
    );
  }
  if (f < 286)
    return <Workshop study frame={187 + Math.floor(((f - 224) * 125) / 62)} />;
  if (f < 390)
    return <Workshop study frame={312 + Math.floor(((f - 286) * 136) / 104)} />;
  if (f < 468) {
    const t = f - 390;
    return (
      <>
        <Desktop name="actual" y={486} zoom={1 + 0.09 * soft(t / 73)} x={733} />
        <Caption
          main="用改进后的算法，在本机重新生成。"
          sub={
            "BiRefNet 提取前景　 /　 混元生成　 /　 几何检查　 ·　 实测 " +
            Math.round(report.elapsedMs / 1000) +
            " 秒，省略等待"
          }
          f={t}
        />
      </>
    );
  }
  if (f < 570)
    return <Workshop study frame={586 + Math.floor(((f - 468) * 130) / 102)} />;
  return <Pair f={f - 570} rose />;
}
