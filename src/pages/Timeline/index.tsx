import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Timeline } from "../../components/Timeline";
import { PorcelainViewer } from "../../components/PorcelainViewer";
import { CompareViewer } from "../../components/CompareViewer";
import { fetchTimeline } from "../../api/timeline";
import { request } from "../../api/client";
import { useCatalog, useAuth, track } from "../../stores/Platform";
import { usePorcelainModel } from "../../stores/PorcelainModelManager";
import Sources from "../../components/Sources";
import type {
  DynastyId,
  DynastyInfo,
  PersonalizedMatch,
} from "../../types/porcelain";
export default function TimelinePage() {
  const { items, error: catalogError } = useCatalog(),
    { current, clearCurrent } = usePorcelainModel(),
    { user } = useAuth();
  const [dynasties, setDynasties] = useState<DynastyInfo[]>([]),
    [activeId, setActiveId] = useState<DynastyId>("tang"),
    [selected, setSelected] = useState(""),
    [category, setCategory] = useState(""),
    [matches, setMatches] = useState<PersonalizedMatch[]>([]),
    [error, setError] = useState("");
  const uploaded = current?.source === "uploaded" && current.porcelain;
  useEffect(() => {
    fetchTimeline()
      .then(setDynasties)
      .catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    if (!uploaded || !current.recognition) return;
    const controller = new AbortController();
    setMatches([]);
    request<{ matches: PersonalizedMatch[] }>("/evolution/match", {
      method: "POST",
      body: JSON.stringify({ ...current.recognition, modelUrl: current.modelUrl ?? undefined }),
      signal: controller.signal,
    })
      .then((r) => setMatches(r.matches))
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [current?.id, current?.modelUrl, current?.recognition, uploaded]);
  const choices = items.filter(
    (x) => x.dynasty === activeId && (!category || x.category === category),
  );
  const match = matches.find((x) => x.dynasty === activeId);
  const item = uploaded
    ? items.find((x) => x.id === match?.porcelainId)
    : (choices.find((x) => x.id === selected) ?? choices[0]);
  const index = dynasties.findIndex((d) => d.id === activeId);
  /* 连续拖动：朝代之间按比例插值轮廓（按高度重采样 40 点后逐点线性插值），釉色同步渐变 */
  const [pos, setPos] = useState(0);

  const morph = useMemo(() => {
    const n = dynasties.length;
    if (!n) return null;
    const pick = (i: number) => items.find((x) => x.dynasty === dynasties[i]?.id && (!category || x.category === category));
    const i0 = Math.min(n - 1, Math.floor(pos)), i1 = Math.min(n - 1, i0 + 1), t = i0 === i1 ? 0 : pos - i0;
    const a = pick(i0), b = pick(i1);
    if (!a || !b) return null;
    const N = 40;
    const by = (s: typeof a.shape) => { const o = [...s].sort((p, q) => p[1] - q[1]); return (y: number) => { for (let k = 0; k < o.length - 1; k++) if (y >= o[k][1] && y <= o[k + 1][1]) { const u = (y - o[k][1]) / ((o[k + 1][1] - o[k][1]) || 1); return o[k][0] + (o[k + 1][0] - o[k][0]) * u; } return y < o[0][1] ? o[0][0] : o[o.length - 1][0]; }; };
    const fa = by(a.shape), fb = by(b.shape);
    const shape = Array.from({ length: N }, (_, k) => { const y = (31 * k) / (N - 1); return [fa(y) + (fb(y) - fa(y)) * t, y] as [number, number]; });
    const hex = (c: string) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
    const ca = hex(a.glaze.color), cb = hex(b.glaze.color);
    const col = "#" + ca.map((v, i) => Math.round(v + (cb[i] - v) * t).toString(16).padStart(2, "0")).join("");
    return { shape, glaze: { ...(t < 0.5 ? a.glaze : b.glaze), color: col }, i0, i1, t };
  }, [pos, dynasties, items, category]);
  const previous = items.find(
    (x) =>
      x.dynasty === dynasties[index - 1]?.id && x.category === item?.category,
  );
  useEffect(() => {
    if (item && user) track(item.id).catch(() => {});
  }, [item?.id, user?.id]);
  return (
    <div className="page-shell">
      <h1 className="font-display text-3xl">瓷器历史演化</h1>
      <p className="mt-2 text-sm text-ink-soft">
        拖动时间轴，观察不同朝代馆藏器物的形态、纹饰与工艺。
      </p>
      {uploaded && (
        <div className="panel mt-6 flex flex-wrap items-center justify-between gap-3 p-4 sm:p-5">
          <p>
            我的瓷器 · {current.recognition?.category} ·{" "}
            {current.recognition?.features.join("、")}
          </p>
          <button className="btn-ghost" onClick={clearCurrent}>
            浏览全部馆藏
          </button>
        </div>
      )}
      <div className="mt-6 sm:mt-8">
        <Timeline
          dynasties={dynasties}
          activeId={activeId}
          onChange={(id) => { setActiveId(id); setPos(Math.max(0, dynasties.findIndex(d => d.id === id))); setSelected(""); }}
        />
        {dynasties.length > 1 && (
          <div className="panel mt-6 p-4 sm:p-5">
            <input
              aria-label="拖动历史时间轴"
              type="range"
              min={0}
              max={dynasties.length - 1}
              step={0.01}
              value={Math.max(0, Math.min(dynasties.length - 1, pos))}
              onChange={(e) => {
                const v = Number(e.target.value);
                setPos(v);
                setActiveId(dynasties[Math.round(v)].id);
                setSelected("");
              }}
              className="w-full accent-gold"
            />
            <div className="mt-2 flex justify-between text-xs text-ink-soft">
              {dynasties.map((d, i) => (
                <button key={d.id} onClick={() => { setPos(i); setActiveId(d.id); setSelected(""); }}
                  className={"tracking-widest transition-colors " + (Math.round(pos) === i ? "font-display text-lg text-gold" : "hover:text-ink")}>
                  {d.name}
                </button>
              ))}
            </div>
          </div>
        )}
      </div>
      {!uploaded && morph && (
        <div className="hero-frame relative mt-6 h-[380px] overflow-hidden sm:h-[460px]">
          <PorcelainViewer showcase shape={morph.shape} glaze={morph.glaze} autoRotate showControls />
          <div className="pointer-events-none absolute left-6 top-6 text-[#efe6d2]">
            <div className="text-[11px] tracking-[0.3em] text-[#efe6d2]/60">形态演变 · 轮廓插值 {Math.round(morph.t * 100)}%</div>
            <div className="mt-1 flex items-baseline gap-4">
              <span className="font-display text-5xl" style={{ opacity: 1 - morph.t * 0.7 }}>{dynasties[morph.i0]?.name}</span>
              {morph.i1 !== morph.i0 && <span className="font-display text-5xl text-gold-soft/80" style={{ opacity: 0.12 + morph.t * 0.88 }}>{dynasties[morph.i1]?.name}</span>}
            </div>
            <div className="mt-2 text-sm tracking-wider text-[#efe6d2]/70">{dynasties[morph.i0]?.years} → {dynasties[morph.i1]?.years}</div>
          </div>
        </div>
      )}
      {!uploaded && (
        <div className="my-6 flex flex-wrap gap-3">
          <select
            aria-label="历史器型筛选"
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setSelected("");
            }}
            className="field sm:w-auto"
          >
            <option value="">全部器型</option>
            {[...new Set(items.map((x) => x.category))].map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
          <select
            aria-label="选择历史器物"
            value={item?.id ?? ""}
            onChange={(e) => setSelected(e.target.value)}
            className="field sm:w-auto"
          >
            {choices.map((x) => (
              <option key={x.id} value={x.id}>
                {x.name}
              </option>
            ))}
          </select>
        </div>
      )}
      {(error || catalogError) && (
        <p role="alert" className="my-5">
          {error || catalogError}
        </p>
      )}
      {item ? (
        <>
          <div className="mt-8 grid gap-6 lg:grid-cols-2">
            {uploaded ? (
              <CompareViewer
                left={{
                  ...current.porcelain!,
                  modelUrl: current.modelUrl ?? undefined,
                }}
                right={item}
              />
            ) : (
              <div className="hero-frame h-[340px] overflow-hidden sm:h-[440px]">
                <PorcelainViewer showcase
                  shape={item.shape}
                  glaze={item.glaze}
                  modelUrl={item.modelUrl}
                  photoTexture={!!item.textureProjection}
                  showControls
                />
              </div>
            )}
            <div className="panel space-y-4 p-4 sm:space-y-5 sm:p-6">
              <span className="eyebrow">
                {item.dynastyName} · {item.period}
              </span>
              <h2 className="font-display text-2xl">{item.name}</h2>
              <img
                src={item.imageUrl}
                alt={item.name}
                className="h-40 w-full object-contain"
              />
              {[
                ["器型", item.formFeatures],
                ["纹饰", item.decorationFeatures],
                ["工艺", item.craftFeatures],
              ].map(([label, features]) => (
                <p className="text-sm leading-7" key={String(label)}>
                  <strong>{String(label)}：</strong>
                  {(features as string[]).join("；") || "馆藏资料未记载"}
                </p>
              ))}
              <p className="text-sm leading-7">{item.description}</p>
              <Sources sources={item.sources} />
              <Link className="text-blue" to={"/library/" + item.id}>
                查看馆藏详情 →
              </Link>
            </div>
          </div>
          {previous && (
            <div className="panel mt-6 space-y-3 p-4 sm:p-6">
              <h3 className="font-display text-xl">相邻时期 · 同器型观察</h3>
              <p className="text-sm">
                {previous.dynastyName}代「{previous.name}」：{previous.summary}
              </p>
              <p className="text-sm">
                {item.dynastyName}代「{item.name}」：{item.summary}
              </p>
            </div>
          )}
        </>
      ) : (
        <>
          {uploaded && current.porcelain && (
            <div className="hero-frame mt-8 h-[340px] overflow-hidden sm:h-[440px]">
              <PorcelainViewer showcase shape={current.porcelain.shape} glaze={current.porcelain.glaze}
                modelUrl={current.modelUrl ?? undefined} photoTexture={!!current.porcelain.textureProjection} showControls />
            </div>
          )}
          <p className="panel mt-8 p-12 text-center">
            {match?.emptyReason ?? "该时期暂无符合条件的器物。"}
          </p>
        </>
      )}
    </div>
  );
}
