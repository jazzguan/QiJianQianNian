import React from "react";
import { useCurrentFrame } from "remotion";
import { Workshop as Original } from "../v8/Models";
import { Desktop, Workshop as Replay } from "../v7/Workshop";
import {
  Caption,
  Frame,
  at,
  gold,
  label,
  line,
  pic,
  rise,
  soft,
  txt,
} from "../v6/Art";
import record from "../../public/v7/record.json";

function FromPhoto({ t }: { t: number }) {
  const mask = soft((t - 29) / 36),
    model = soft((t - 88) / 36);
  const rawWidth = 632,
    factor = rawWidth / 1417;
  const x = 1096,
    y = 135;
  // Place the archived foreground at its original capture coordinates.
  const left = x + 282.06 * factor,
    top = y + 247.82 * factor;
  return (
    <Frame
      dark
      chapter="智能体重建　 /　 双耳瓶"
      sub="本机任务拆解　 /　 步骤示意"
    >
      {txt(
        111,
        210,
        930,
        75,
        <>
          从一张照片，
          <br />
          生成<span style={{ color: gold }}>双耳瓶的器身。</span>
        </>,
        rise(t, 0, 14),
      )}
      {[
        ["正面原照", "保留双耳和完整的器身"],
        ["提取前景", "BiRefNet 分离器物与背景"],
        ["生成白模", "Hunyuan3D-2mini 生成三维网格"],
      ].map(([title, note], i) => (
        <div
          key={i}
          style={{
            ...at(116, 488 + i * 142, 910, 116),
            ...rise(t, [0, 31, 85][i], 16),
          }}
        >
          {line(0, -12, 865, "#d7c59452", 1)}
          {label(0, 21, 85, 31, "0" + (i + 1), { color: gold })}
          {txt(83, 10, 239, 48, title)}
          {label(332, 27, 581, 31, note, {
            letterSpacing: 0,
            color: "#dfdcc8",
          })}
        </div>
      ))}
      {label(
        117,
        958,
        1000,
        29,
        "任务实测约 " +
          Math.round(record.elapsedMs / 1000) +
          " 秒　 ·　 省略计算等待",
        { color: "#afc9be", ...rise(t, 11) },
      )}
      <div
        style={{
          ...at(x, y, rawWidth, 2000 * factor),
          borderRadius: 12,
          overflow: "hidden",
          opacity: 1 - mask,
        }}
      >
        {pic("v11/generated/input.jpg", 0, 0, rawWidth)}
      </div>
      {pic("v6/a.png", left, top, 674 * 1.312657 * factor, {
        opacity: mask * (1 - model),
      })}
      {pic("v7/front.png", x + 7, top - 21, 619, { opacity: model })}
    </Frame>
  );
}

export function Agent() {
  const f = useCurrentFrame();
  // Keep the route selection and the three-vessel closing shot on the V10 beats.
  if (f < 244 || f >= 790) return <Original />;
  if (f < 401) return <FromPhoto t={f - 244} />;
  if (f < 478) {
    const t = f - 401,
      k = soft(t / 76);
    return (
      <>
        <Desktop
          name="issue"
          zoom={1.336 + 0.043 * k}
          x={868 + k}
          y={514 - 5 * k}
          tap={[1211, 437]}
          age={t - 69}
        />
        <Caption
          main="从上往下看，瓶口竟然封住了。"
          sub="历史实验　 /　 第四轮俯视复核"
          f={t}
        />
      </>
    );
  }
  if (f < 578)
    return <Replay study frame={312 + Math.floor(((f - 478) * 136) / 100)} />;
  if (f < 664) {
    const t = f - 578;
    return (
      <>
        <Desktop
          name="actual"
          zoom={1.01 + 0.085 * soft(t / 85)}
          x={739}
          y={478}
        />
        <Caption
          main="改过开腔算法，再用同一张照片重建。"
          sub={
            "本机任务回放　 /　 原照贴图　 ·　 " +
            record.faces.toLocaleString("en-US") +
            " 面"
          }
          f={t}
        />
      </>
    );
  }
  return <Replay study frame={586 + Math.floor(((f - 664) * 130) / 126)} />;
}
