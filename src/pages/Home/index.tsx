import { Link } from "react-router-dom";
import { useEffect, useState } from "react";
import { PorcelainViewer } from "../../components/PorcelainViewer";
import { useCatalog, useAuth } from "../../stores/Platform";
import { request } from "../../api/client";
import type { Porcelain } from "../../types/porcelain";
import ArtifactCard from "../../components/ArtifactCard";

const DYNASTY: Record<string, string> = {
  tang: "唐",
  song: "宋",
  yuan: "元",
  ming: "明",
  qing: "清",
};

const features = [
  {
    no: "壹",
    title: "智能体重建",
    desc: "七个智能体协作，让瓷器从照片中立起来",
    to: "/studio",
  },
  {
    no: "贰",
    title: "历史演化",
    desc: "沿着时间轴，看见千年器型流变",
    to: "/timeline",
  },
  {
    no: "叁",
    title: "器型图谱",
    desc: "一张图看懂千年器形的谱系",
    to: "/shape-space",
  },
  {
    no: "肆",
    title: "AI讲解",
    desc: "点击器物，听懂它的故事",
    to: "/ai-explain",
  },
];

export default function Home() {
  const { items } = useCatalog();
  const { user } = useAuth();
  const [recommendation, setRecommendation] = useState<{
    items: Porcelain[];
    tasks: { id: string; prompt: string; artifactIds: string[] }[];
    reason: string;
  } | null>(null);
  useEffect(() => {
    request<typeof recommendation>("/recommendations")
      .then(setRecommendation)
      .catch(() => setRecommendation(null));
  }, [user?.id]);
  const featured = items.find((item) => item.id === "cma-119681");
  const hero = featured ?? items.find((item) => item.dynasty === "song") ?? items[0];
  return (
    <div className="relative overflow-hidden">
      {/* 宣纸底纹与暖光 */}
      <div
        className="pointer-events-none absolute inset-x-0 top-0 h-[820px]"
        style={{
          background:
            "radial-gradient(60% 50% at 78% 30%, rgba(198,169,107,0.16) 0%, transparent 70%), radial-gradient(45% 40% at 12% 18%, rgba(124,154,142,0.10) 0%, transparent 70%)",
        }}
      />
      <div
        className="pointer-events-none absolute left-[-2%] top-24 select-none font-display text-[26rem] leading-none text-ink/[0.035]"
        aria-hidden
      >
        瓷
      </div>

      {/* Hero：展厅 */}
      <section className="relative mx-auto grid max-w-6xl grid-cols-1 items-center gap-10 px-4 pb-16 pt-12 sm:px-6 sm:pt-16 lg:grid-cols-[1.1fr_1fr] lg:gap-20 lg:pb-28 lg:pt-24">
        <div>
          <span className="eyebrow rise">QIJIAN QIANNIAN · 瓷器智能学习与演化分析</span>
          <div className="rise mt-5 flex items-end gap-5 sm:gap-7" style={{ animationDelay: "0.1s" }}>
            <h1 className="whitespace-nowrap font-display text-7xl font-semibold leading-[1.04] tracking-wide text-ink sm:text-8xl lg:text-[6.75rem]">
              <span className="text-shimmer">器见千年</span>
            </h1>
            {/* 朱印 */}
            <span
              className="mb-3 flex h-14 w-14 shrink-0 flex-col items-center justify-center rounded-[4px] font-display text-[0.95rem] leading-[1.15] tracking-[0.2em] text-[#f7f3ea] shadow-[0_6px_18px_-8px_rgba(164,59,42,0.8)] sm:h-16 sm:w-16 sm:text-[1.05rem]"
              style={{ background: "linear-gradient(145deg, #b4473a, #96352a)" }}
            >
              <span>器见</span>
              <span>千年</span>
            </span>
          </div>
          <p className="rise mt-7 font-display text-2xl leading-snug text-ink sm:text-3xl" style={{ animationDelay: "0.25s" }}>
            一张照片，让瓷器重新立起来。
          </p>
          <p className="rise mt-5 max-w-md text-sm leading-loose text-ink-soft sm:text-base" style={{ animationDelay: "0.4s" }}>
            七步智能体流水线反复评估、驳回、回炉，直到一件可交互的三维文物达标交付。
          </p>
          <div className="rise mt-9 flex flex-wrap items-center gap-4" style={{ animationDelay: "0.55s" }}>
            <Link to="/studio" className="btn-gold">
              进入智能体重建
            </Link>
            <Link to="/library" className="btn-ghost">
              开始探索
            </Link>
          </div>
        </div>

        {/* 拱形展柜 */}
        <div className="rise mx-auto w-full max-w-[540px]" style={{ animationDelay: "0.2s" }}>
          <div className="relative h-[520px] overflow-hidden rounded-b-2xl rounded-t-[270px] hero-frame sm:h-[600px]">
            {hero && (
              <PorcelainViewer
                modelUrl={hero.modelUrl}
                photoTexture={!!hero.textureProjection}
                showcase={!!featured}
                shape={hero.shape}
                glaze={hero.glaze}
                autoRotate
                className="h-full w-full"
              />
            )}
            {/* 顶部射灯 */}
            <div
              className="pointer-events-none absolute inset-x-0 top-0 h-[55%]"
              style={{ background: "radial-gradient(60% 80% at 50% 0%, rgba(243,233,216,0.22) 0%, transparent 70%)" }}
            />
            {/* 内沿金线 */}
            <div className="pointer-events-none absolute inset-2 rounded-b-[12px] rounded-t-[258px] ring-1 ring-[#f3e9d8]/15" />
            <span className="absolute left-1/2 top-16 -translate-x-1/2 whitespace-nowrap text-[0.65rem] tracking-[0.4em] text-[#e9dcc3]/75">
              三维数字文物 · 可旋转
            </span>
          </div>
          {/* 展签 */}
          {featured && (
            <Link
              to={`/library/${featured.id}`}
              className="mt-5 flex items-center justify-between border-t border-ink/15 pt-4 hover:border-gold/60"
            >
              <span className="font-display text-lg text-ink">
                {featured.dynasty ? `${DYNASTY[featured.dynasty] ?? featured.dynasty} · ` : ""}
                {featured.name}
              </span>
              <span className="text-xs tracking-[0.25em] text-gold">查看详情 →</span>
            </Link>
          )}
        </div>
      </section>

      {/* 题字带 */}
      <section className="relative border-y border-ink/10 bg-ivory-deep/60">
        <div className="mx-auto flex max-w-6xl flex-col items-center gap-3 px-4 py-14 text-center sm:py-16">
          <span className="eyebrow">MISSION</span>
          <p className="font-display text-3xl leading-snug text-ink sm:text-4xl">
            让千年，被看见。
          </p>
          <p className="text-xs tracking-[0.3em] text-ink-soft">AI AGENTS × 3D RECONSTRUCTION × DIGITAL HERITAGE</p>
        </div>
      </section>

      {/* 馆藏探索 */}
      <section className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-20">
        <div className="flex items-end justify-between">
          <div>
            <span className="eyebrow">COLLECTION</span>
            <h2 className="mt-2 font-display text-3xl text-ink">{recommendation?.reason ?? "馆藏探索"}</h2>
          </div>
          <Link to="/library" className="shrink-0 pl-3 text-sm text-blue">
            浏览文物库 →
          </Link>
        </div>
        <div className="mt-7 grid grid-cols-2 gap-3 sm:gap-5 lg:grid-cols-4">
          {(recommendation?.items ?? items.slice(0, 4)).map((x) => (
            <ArtifactCard key={x.id} item={x} />
          ))}
        </div>
      </section>

      {/* 核心功能 */}
      <section className="border-t border-ink/10 bg-paper">
        <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6 sm:py-20">
          <span className="eyebrow">核心功能</span>
          <div className="mt-8 grid grid-cols-2 gap-x-10 gap-y-10 lg:grid-cols-4">
            {features.map((f) => (
              <Link key={f.no} to={f.to} className="group relative flex flex-col gap-2 border-t border-ink/15 pt-5 hover:border-gold/70">
                <span className="absolute right-0 top-5 font-display text-3xl text-gold/35 transition-colors group-hover:text-gold">
                  {f.no}
                </span>
                <h3 className="font-display text-xl text-ink">{f.title}</h3>
                <p className="text-xs leading-relaxed text-ink-soft">{f.desc}</p>
                <span className="mt-1 text-xs tracking-wider text-gold opacity-0 transition-opacity group-hover:opacity-100">进入 →</span>
              </Link>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
