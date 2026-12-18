import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import { Bottle, Explain, Finale, Walk } from "../v6/Scenes";
import {
  Frame,
  Caption,
  at,
  txt,
  label,
  pic,
  soft,
  ease,
  green,
  verm,
  rise,
  gold,
} from "../v6/Art";
const center = { textAlign: "center" as const };

export function Compare() {
  const f = useCurrentFrame(),
    t = Math.round(4 + f * 0.89);
  const answer = soft((f - 129) / 24);
  return (
    <Frame chapter="宋明梅瓶　 /　 轮廓测验" sub="统一器高　 /　 比较高腹比">
      {txt(0, 156, 1920, 65, "把这只宋代梅瓶和明代梅瓶放在一起，哪只更修长？", {
        ...center,
        ...rise(f),
        opacity: (1 - answer) * ease(f / 15),
      })}
      {txt(0, 156, 1920, 69, "同样高，明代这只的瓶腹更窄。", {
        ...center,
        opacity: answer,
      })}
      {[0, 1].map((i) => (
        <React.Fragment key={i}>
          <Bottle i={i} t={t} answer />
          {txt(
            150 + i * 900,
            903,
            720,
            39,
            i ? "明　·　珐华莲花纹梅瓶" : "宋　·　磁州窑梅瓶",
            {
              ...center,
              color: i ? verm : green,
              opacity: ease(f / 17) * (1 - soft((f - 84) / 28)),
            },
          )}
        </React.Fragment>
      ))}
      {label(0, 939, 1920, 37, "高腹比越大，器身越修长。", {
        ...center,
        color: verm,
        ...rise(f, 181, 19),
      })}
    </Frame>
  );
}
export function Details() {
  const f = useCurrentFrame();
  if (f < 228) return <Explain study frame={f} />;
  if (f < 434) {
    const deco = f >= 326,
      t = f - (deco ? 326 : 228);
    return (
      <>
        <Walk
          name={deco ? "deco" : "mouth"}
          zoom={1.22 + 0.105 * soft(t / 101)}
          center={[865, 335]}
          tap={deco ? [1114, 151] : [982, 151]}
          age={t - 6}
        />
        <Caption
          main={
            deco
              ? "再点纹饰。瓶肩上，画的是哪一种花？"
              : "回到宋代这只梅瓶，点一下器口，看外卷的唇边。"
          }
          sub="AI 部位讲解　 /　 图像观察与馆藏引文分列"
          f={t}
        />
      </>
    );
  }
  return <Explain study frame={427 + f - 434} />;
}
const ids = [
  94820, 111799, 119577, 125996, 284746, 119681, 134979, 153286, 311692, 149955,
  137198, 140187, 122443, 140168, 76524, 94798, 154732, 84460, 93946, 94847,
];
function Page({ f }: { f: number }) {
  const accent = ease((f - 51) / 56);
  return (
    <AbsoluteFill
      style={{
        transform: "scale(" + (1 + 0.048 * soft(f / 161)) + ")",
        transformOrigin: "60% 52%",
      }}
    >
      {pic("v10/generated/page534.jpg", 0, 0, 1920)}
      <svg width={1920} height={1080} style={at(0, 0)}>
        {[-1, 1].map((sign) => (
          <path
            key={sign}
            transform={"translate(1350 0) scale(" + sign + " 1)"}
            d="M34 292 C39 307 108 300 156 350 Q183 378 183 419"
            fill="none"
            stroke={verm}
            strokeLinecap="round"
            strokeWidth="5"
            pathLength="1"
            strokeDasharray="1"
            strokeDashoffset={1 - accent}
          />
        ))}
        <path
          d="M1513 361L1571 301H1674"
          stroke={verm}
          strokeWidth="3"
          fill="none"
          pathLength="1"
          strokeDasharray="1"
          strokeDashoffset={1 - ease((f - 85) / 26)}
        />
        <circle cx="1513" cy="361" r={7 * ease((f - 84) / 14)} fill={verm} />
      </svg>
      {txt(1556, 239, 139, 41, "丰肩", {
        ...center,
        color: verm,
        ...rise(f, 91),
      })}
    </AbsoluteFill>
  );
}
function Five({ t }: { t: number }) {
  return (
    <Frame dark>
      {ids.map((id, i) => {
        const col = Math.floor(i / 4),
          row = i % 4,
          k = ease((t - 8 * col - 4 * row) / 30);
        return (
          <div
            key={id}
            style={{
              ...at(159 + col * 330, 123 + row * 221, 288, 208),
              opacity: k,
              transform: "translateY(" + (1 - k) * 63 + "px)",
              overflow: "hidden",
              border: "1px solid #ccaf71a1",
              borderRadius: 9,
              background: "#151918",
            }}
          >
            {pic("photos/cma-" + id + ".jpg", 0, 0, 288, {
              height: 208,
              objectFit: "contain",
              transform: "scale(" + (1 + 0.048 * soft(t / 150)) + ")",
            })}
          </div>
        );
      })}
      {Array.from("唐宋元明清").map((v, i) => (
        <React.Fragment key={v}>
          {txt(159 + i * 330, 27, 288, 54, v, {
            color: gold,
            ...center,
            ...rise(t, i * 8),
          })}
        </React.Fragment>
      ))}
      <AbsoluteFill
        style={{
          background:
            "linear-gradient(transparent,#091d1fdb 42%,#071b1deb 62%,#06141880)",
          opacity: soft((t - 38) / 34),
        }}
      />
      {txt(0, 407, 1920, 81, "从读懂一只梅瓶，到认识五朝古瓷。", {
        ...center,
        ...rise(t, 56, 24),
      })}
      {label(0, 573, 1920, 36, "20 件三维馆藏　　/　　239 条器形记录", {
        color: gold,
        ...center,
        ...rise(t, 73),
      })}
    </Frame>
  );
}
export function Ending() {
  const f = useCurrentFrame();
  if (f >= 326) return <Finale study frame={649 + f - 326} />;
  return (
    <AbsoluteFill>
      {f < 190 && <Page f={f} />}
      {f >= 160 && (
        <AbsoluteFill style={{ opacity: soft((f - 160) / 29) }}>
          <Five t={f - 160} />
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
}
