import React from "react";
import { useCurrentFrame } from "remotion";
import { BookFilm } from "../v10/Film";
import { Book, Gallery, Roadmap } from "../v10/Intro";
import { Compare, Details, Ending } from "../v10/Lesson";
import { Create, Learn } from "../v8/Journey";
import { Photo } from "../v11/Film";
import { Caption, Pointer, pic, soft, ease } from "../v6/Art";
import { Agent } from "./Agent";

function Profile() {
  const f = useCurrentFrame(),
    t = f - 684;
  if (t < 0 || t >= 162) return <Photo />;
  const k = soft(t / 155),
    scale = 1.01 + 0.059 * k;
  const w = 1920 * scale,
    x = (1920 - w) / 2,
    y = 540 - ((460 - 13 * k) * scale * 4) / 3;
  const u = soft((t - 16) / 113);
  return (
    <>
      {pic("v6/generated/orb0.jpg", x, y, w)}
      {pic(
        "v12/generated/drag" + t + ".png",
        x + (680 * w) / 1915,
        y + (200 * w) / 1915,
        (556 * w) / 1915,
      )}
      {t < 149 && (
        <Pointer
          x={1080 - 96 * u + 66 * (1 - ease(t / 16))}
          y={524 + 31 * u}
          t={t < 25 ? t - 16 : Math.max(10, t - 105)}
        />
      )}
      <Caption
        main={
          t < 104
            ? "轻轻拖动，看看瓶肩上的青花。"
            : "可所有瓶子都能这样转出来吗？"
        }
        sub="青花梅瓶　 /　 单图剖面复原"
        f={t < 104 ? t : t - 104}
      />
    </>
  );
}
export const scenes = [
  Book,
  () => <Gallery spin />,
  Roadmap,
  Profile,
  Agent,
  Create,
  Learn,
  Compare,
  Details,
  Ending,
];
export function FilmV12() {
  return <BookFilm chapters={scenes} />;
}
