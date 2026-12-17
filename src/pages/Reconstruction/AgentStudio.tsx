import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { PorcelainViewer } from "../../components/PorcelainViewer";
import { createProfile, searchByOutline, type ProfileResult } from "../../api/profiles";
import { useLatestProfile } from "../Profiles/shared";
import Reconstruction from "./index";
import { AgentReplay } from "./AgentReplay";
import {
  type Pt,
  type Params,
  DEFAULT_PARAMS,
  parseText,
  profileFromParams,
  profileFromSketch,
  measure,
  fitMeasured,
} from "./profile";
import { ObjectView } from "./ObjectView";
import samplePhoto from "../../../video/remotion/public/photos/hero-meiping-clean.jpg";
import localGlb from "../../../video/remotion/public/v6/agent.glb?url";
import localReport from "../../../video/remotion/public/v6/agent-report.json";
import sampleModel from "../../../video/remotion/public/models/hero-meiping.glb?url";
import "./studio.css";

const modes = ["照片复原", "自然语言", "语音描述", "轮廓草图", "实测尺寸", "智能体重建"] as const;
type Mode = (typeof modes)[number];
const sampleText = "青白釉玉壶春瓶，小口长颈，垂腹";
const views = ["纹饰", "白模", "线框", "证据"] as const;
const notes = [
  "拖动器物，观察转到侧面的纹样。",
  "隐去釉色，看看最宽处在什么位置。",
  "三角网格沿器身曲面排列。",
  "绿色为照片覆盖，蓝色为对称补全，橙色为推测区域。",
];
const num = (v?: number | null) => (v == null ? "—" : v.toFixed(2));
function Voice({ onText }: { onText: (s: string) => void }) {
  const [msg, setMsg] = useState("试着说出器型、釉色和肩腹特征。");
  const [busy, setBusy] = useState(false);
  const rec = useRef<any>(null);
  useEffect(
    () => () => {
      rec.current?.abort();
    },
    [],
  );
  function listen() {
    if (busy) {
      rec.current?.stop();
      return;
    }
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      setMsg("此浏览器不支持识别，可试用示例。");
      return;
    }
    try {
      const r = new SR();
      rec.current = r;
      r.lang = "zh-CN";
      let done = false;
      r.onresult = (e: any) => {
        done = true;
        onText(e.results[0][0].transcript);
        setMsg("浏览器转写完成");
      };
      r.onend = () => {
        setBusy(false);
        if (!done) setMsg("未收到转写，可重试或使用示例。");
      };
      r.onerror = () => {
        setBusy(false);
        setMsg("暂时无法识别，可试用示例。");
      };
      r.start();
      setBusy(true);
    } catch {
      setMsg("麦克风不可用，可试用示例。");
    }
  }
  return (
    <div className="space-y-3">
      <button className="btn-gold w-full" onClick={listen}>
        {busy ? "停止录音" : "开始录音"}
      </button>
      <button
        className="btn-ghost w-full"
        disabled={busy}
        onClick={() => {
          onText("青花梅瓶，小口短颈，丰肩敛腹");
          setMsg("示例转写 · 青花梅瓶");
        }}
      >
        试用示例转写
      </button>
      <p aria-live="polite">{msg}</p>
    </div>
  );
}
export default function AgentStudio() {
  const [mode, change] = useState<Mode>(() =>
    new URLSearchParams(window.location.search).get("mode") === "agent" ? "智能体重建" : "照片复原",
  );
  const [live, setLive] = useState(false);
  const [opened, setOpened] = useState(false);
  const [local, showLocal] = useState(false);
  const [view, setView] = useState<number>(0);
  const [angle, setAngle] = useState(0);
  const [auto, setAuto] = useState(false);
  const [prompt, setPrompt] = useState("青花梅瓶，小口短颈，丰肩敛腹");
  const [raw, setRaw] = useState<{ x: number; y: number }[] | null>(null);
  const [sketch, setSketch] = useState(DEFAULT_PARAMS);
  const [dims, setDims] = useState([6.2, 24.5, 38]);
  const [file, choose] = useState<File>();
  const [side, addSide] = useState<File>();
  const [url, setUrl] = useState(samplePhoto);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<ProfileResult>();
  const { setLatest } = useLatestProfile();
  useEffect(() => {
    if (!file) {
      setUrl(samplePhoto);
      return;
    }
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  function reset() {
    showLocal(false);
    setView(0);
    setAngle(0);
    setAuto(false);
    setError("");
  }
  function clear() {
    choose(undefined);
    addSide(undefined);
    setResult(undefined);
    reset();
  }
  async function build() {
    setBusy(true);
    reset();
    setResult(undefined);
    try {
      const body = new FormData();
      body.append(
        "front",
        file ?? new File([await (await fetch(samplePhoto)).blob()], "青花梅瓶.jpg", { type: "image/jpeg" }),
      );
      if (side) body.append("side", side);
      const out = await createProfile(body);
      if (!out.modelUrl) throw new Error("没有返回模型，请换一张完整正面照。");
      setResult(out);
      setLatest(out);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const parsed = useMemo(() => parseText(prompt), [prompt]);
  const shape = useMemo(() => {
    if (mode === "轮廓草图")
      return raw ? profileFromSketch(raw, { w: 200, h: 290 }).profile : profileFromParams(sketch);
    if (mode === "实测尺寸")
      return fitMeasured(profileFromParams(DEFAULT_PARAMS), dims[0], dims[1], dims[2]).profile;
    return profileFromParams(parsed.params);
  }, [mode, raw, sketch, parsed, dims]);
  const displayShape = useMemo(
    () => (shape[0][1] > shape[shape.length - 1][1] ? [...shape].reverse() : shape),
    [shape],
  );
  const size = measure(shape, mode === "实测尺寸" ? dims[2] : parsed.height);
  const photo = mode === modes[0];
  const navigate = useNavigate();
  const [searchError, setSearchError] = useState("");
  async function findShape() {
    setBusy(true);
    setSearchError("");
    try {
      // Keep the drawn intersections with the axis out of the rim and foot radii.
      const points =
        mode === "轮廓草图" && raw
          ? raw
              .filter((_, i) => i % Math.ceil(raw.length / 510) === 0 || i === raw.length - 1)
              .map(({ x, y }) => [x - 100, 290 - y])
          : displayShape.map(([r, y]) => [r, y]);
      const search = await searchByOutline(points);
      const match = search.matches[0];
      if (match)
        navigate("/shape-space?item=" + encodeURIComponent(match.id), { state: { studioSearch: search } });
      else setSearchError("暂无相似器物，请调整轮廓后重试。");
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "检索失败，请重试。");
    } finally {
      setBusy(false);
    }
  }
  const m = local ? undefined : result?.profile.measurements;
  const model = busy
    ? undefined
    : local
      ? localGlb
      : view === 3
        ? result?.evidenceUrl
        : (result?.modelUrl ?? (!file && !side ? sampleModel : undefined));
  const glaze = useMemo(
    () => ({
      color: /青花/.test(prompt) ? "#f8f6ea" : parsed.glaze,
      roughness: 0.27,
      metalness: 0.04,
      clearcoat: 0.55,
      decoration: /青花/.test(prompt) ? ("bluewhite" as const) : ("plain" as const),
    }),
    [parsed, prompt],
  );
  return (
    <div className="studio-shell">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="eyebrow">器见千年　/　形制工坊</div>
          <h1 className="font-display mt-1">三维重建工作台</h1>
        </div>
        <div className="studio-tabs flex flex-wrap">
          {modes.map((x) => (
            <button
              key={x}
              disabled={busy}
              aria-pressed={x === mode}
              onClick={() => {
                reset();
                change(x);
              }}
            >
              {x}
            </button>
          ))}
        </div>
      </div>
      {mode === "智能体重建" && !live && (
        <AgentReplay
          startTask={() => {
            setOpened(true);
            setLive(true);
          }}
        />
      )}
      {opened && (
        <section hidden={mode !== "智能体重建" || !live}>
          <button className="btn-ghost mt-5" onClick={() => setLive(false)}>
            ← 查看双耳瓶实验回放
          </button>
          <Reconstruction embedded />
        </section>
      )}
      {mode !== "智能体重建" && (
        <div className="studio-grid">
          <aside className="studio-side">
            <h2>
              <small>壹</small>
              {photo ? "原始照片" : mode}
            </h2>
            {photo ? (
              <>
                <img className="studio-photo" alt="正面输入" src={url} />
                <div className="text-center text-sm truncate">{file?.name ?? "青花梅瓶 · 示例照片"}</div>
                <label className="btn-ghost flex cursor-pointer focus-within:ring-2">
                  更换正面照
                  <input
                    disabled={busy}
                    className="sr-only"
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) {
                        clear();
                        choose(f);
                      }
                      e.target.value = "";
                    }}
                  />
                </label>
                <label className="text-center text-sm cursor-pointer truncate">
                  {side ? side.name : "＋ 补充侧面照（可选）"}
                  <input
                    className="sr-only"
                    disabled={busy}
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    onChange={(e) => {
                      if (e.target.files?.[0]) {
                        addSide(e.target.files[0]);
                        setResult(undefined);
                        reset();
                      }
                      e.target.value = "";
                    }}
                  />
                </label>
                <button disabled={busy} className="btn-gold" onClick={build}>
                  {busy ? "正在提取剖面…" : "从照片重建"}
                </button>
                {(file || side || result) && (
                  <button disabled={busy} onClick={clear}>
                    返回示例
                  </button>
                )}
                {error && (
                  <p role="alert" className="text-red-800">
                    {error}
                  </p>
                )}
              </>
            ) : (
              <>
                {(mode === "自然语言" || mode === "语音描述") && (
                  <>
                    {mode === "语音描述" && <Voice onText={setPrompt} />}
                    <textarea
                      aria-label="器型描述"
                      className="field h-32 leading-8"
                      value={prompt}
                      onChange={(e) => setPrompt(e.target.value)}
                    />
                    <div className="flex flex-wrap gap-2">
                      {[parsed.type, ...parsed.hits].map((v, i) => (
                        <span className="studio-key" key={i}>
                          {v}
                        </span>
                      ))}
                    </div>
                    {mode === "自然语言" && (
                      <>
                        {[sampleText, "青花梅瓶，小口短颈，丰肩敛腹"].map((t) => (
                          <button
                            key={t}
                            className="text-left border-t border-gold/30 pt-4"
                            onClick={() => setPrompt(t)}
                          >
                            {t}
                          </button>
                        ))}
                      </>
                    )}
                  </>
                )}
                {mode === "轮廓草图" && (
                  <>
                    <SketchProfile params={sketch} raw={raw} onRaw={setRaw} />
                    {!raw && (
                      <>
                        {(["mouth", "shoulderY"] as const).map((k, i) => (
                          <label key={k}>
                            {i ? "肩位" : "口径"}
                            <input
                              type="range"
                              className="w-full accent-gold"
                              min=".12"
                              max=".64"
                              step=".01"
                              value={sketch[k]}
                              onChange={(e) => setSketch({ ...sketch, [k]: +e.target.value })}
                            />
                          </label>
                        ))}
                      </>
                    )}
                  </>
                )}
                {mode === "实测尺寸" &&
                  dims.map((v, i) => (
                    <label key={i}>
                      {["口径", "腹径", "通高"][i]} / cm
                      <input
                        type="number"
                        className="field"
                        min={1}
                        step=".1"
                        defaultValue={v}
                        onChange={(e) => {
                          const next = e.currentTarget.valueAsNumber;
                          if (next >= 1 && Number.isFinite(next))
                            setDims(dims.map((x, j) => (j === i ? next : x)));
                        }}
                        onBlur={(e) => {
                          e.currentTarget.value = String(v);
                        }}
                      />
                    </label>
                  ))}
              </>
            )}
          </aside>
          <section className="studio-stage">
            <div className="studio-title">
              {photo
                ? local
                  ? "混元 3D · 本机实测"
                  : result
                    ? side
                      ? "双视角剖面复原"
                      : "单图剖面复原"
                    : file || side
                      ? "待重建"
                      : "青花梅瓶　/　成品示例"
                : "轮廓旋转成体　/　实时预览"}
            </div>
            <div className="absolute inset-0">
              {photo ? (
                model ? (
                  <ObjectView url={model} mode={view} angle={angle} auto={auto} />
                ) : (
                  <div className="grid h-full place-items-center text-ivory">
                    {busy ? "正在建模…" : "点击「从照片重建」"}
                  </div>
                )
              ) : (
                <PorcelainViewer shape={displayShape} glaze={glaze} autoRotate showcase />
              )}
            </div>
            {photo && model && (
              <div className="studio-controls">
                {["正面", "侧面", "俯视"].map((label, i) => (
                  <button
                    key={i}
                    onClick={() => {
                      setAuto(false);
                      setAngle((old) => i + 3 * (1 + Math.floor(old / 3)));
                    }}
                  >
                    {label}
                  </button>
                ))}
                <button onClick={() => setAuto(!auto)}>{auto ? "暂停" : "旋转"}</button>
              </div>
            )}
          </section>
          <aside className="studio-side">
            <h2>
              <small>贰</small>
              {photo ? "换个角度" : "器形量测"}
            </h2>
            {photo ? (
              <>
                <div className="studio-tabs grid grid-cols-2 gap-1">
                  {views.map(
                    (v, i) =>
                      (i < 3 || (!local && result?.evidenceUrl)) && (
                        <button
                          key={v}
                          disabled={!model}
                          aria-pressed={view === i}
                          onClick={() => setView(i)}
                        >
                          {v}
                        </button>
                      ),
                  )}
                </div>
                <p>{notes[view]}</p>
                {!file && !side && (
                  <button
                    disabled={busy}
                    className="btn-ghost"
                    onClick={() => {
                      reset();
                      showLocal(!local);
                    }}
                  >
                    {local ? (result ? "查看剖面复原" : "返回成品示例") : "对照本机混元结果"}
                  </button>
                )}
                {local && (
                  <>
                    <div className="studio-stats">
                      <span>面数</span>
                      <b>{localReport.report.faces.toLocaleString()}</b>
                      <span>正面 IoU</span>
                      <b>{localReport.quality.items.silhouette.detail.iou}</b>
                    </div>
                    <a href={localGlb} download="青花梅瓶-本机混元.glb">
                      下载实测模型 ↓
                    </a>
                  </>
                )}
                {m && (
                  <>
                    <div className="studio-stats">
                      <span>高腹比</span>
                      <b>{num(m.heightBellyRatio.value)}</b>
                      <span>口腹比</span>
                      <b>{num(m.mouthBellyRatio.value)}</b>
                    </div>
                    <a className="btn-ghost" href={result?.modelUrl} download="器见千年.glb">
                      下载三维模型
                    </a>
                  </>
                )}
                <p className="text-sm">侧背与内腔含推测。复杂附件可用智能体重建。</p>
              </>
            ) : (
              <>
                <svg viewBox="0 0 240 204" className="w-full max-h-52">
                  <line x1="120" y1="4" x2="120" y2="201" stroke="#c5ab7f" strokeDasharray="4 4" />
                  {[-1, 1].map((k) => (
                    <polyline
                      key={k}
                      points={shape.map(([x, y]) => [120 + k * x * 5.8, 192 - y * 5.8].join(",")).join(" ")}
                      stroke="#326f66"
                      strokeWidth="2"
                      fill="#568d8018"
                    />
                  ))}
                </svg>
                <div className="studio-stats">
                  {[size.mouth, size.belly, size.height].map((v, i) => (
                    <div key={i} className="contents">
                      <span>{["口径", "腹径", "通高"][i]}</span>
                      <b>{v.toFixed(1)} cm</b>
                    </div>
                  ))}
                </div>
                <p>按设定通高换算，用于观察比例。</p>
              </>
            )}
            <div className="mt-auto border-t border-gold/30 pt-4">
              {!photo ? (
                <>
                  <button className="btn-gold w-full" onClick={findShape} disabled={busy}>
                    {busy ? "正在比对…" : "以形搜形"}
                  </button>
                  {searchError && <p role="alert">{searchError}</p>}
                </>
              ) : (
                <Link to="/shape-space" className="text-[#27685c]">
                  {photo && result ? "查看相似器型" : "探索器型图谱"}　→
                </Link>
              )}
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
/** 参数 → 预览用 SVG 路径 */
function presetPath(p: Params) {
  return profileFromParams(p, 60)
    .map(([x, y], i) => `${i ? "L" : "M"} ${100 + x * 9} ${282 - y * 8.9}`)
    .join(" ");
}

/** 轮廓草图：可直接手绘（指针轨迹 → 弧长重采样 36 点 → 平滑 → 旋转成体），也可用滑杆调参数 */
function SketchProfile({
  params,
  raw,
  onRaw,
}: {
  params: Params;
  raw: { x: number; y: number }[] | null;
  onRaw: (p: { x: number; y: number }[] | null) => void;
}) {
  const drawing = useRef(false);
  const [live, setLive] = useState<{ x: number; y: number }[]>([]);
  const svg = useRef<SVGSVGElement>(null);
  const pt = (e: React.PointerEvent) => {
    const b = svg.current!.getScreenCTM()!.inverse();
    const point = new DOMPoint(e.clientX, e.clientY).matrixTransform(b);
    return { x: Math.min(200, Math.max(100, point.x)), y: point.y };
  };
  const down = (e: React.PointerEvent) => {
    e.preventDefault();
    onRaw(null);
    drawing.current = true;
    setLive([pt(e)]);
  };
  const move = (e: React.PointerEvent) => {
    if (!drawing.current) return;
    const p = pt(e);
    if (p.x >= 100)
      setLive((l) =>
        l.length && Math.hypot(l[l.length - 1].x - p.x, l[l.length - 1].y - p.y) < 2 ? l : [...l, p],
      );
  };
  const up = () => {
    if (!drawing.current) return;
    drawing.current = false;
    if (live.length > 8) {
      onRaw(live);
    } else setLive([]);
  };
  const shown = raw ?? (live.length > 1 ? live : null);
  const samples = useMemo(() => (shown ? profileFromSketch(shown, { w: 200, h: 290 }).profile : []), [shown]);
  const preset = presetPath(params);
  return (
    <div>
      <svg
        ref={svg}
        viewBox="0 0 200 290"
        className="mt-2 h-64 w-full cursor-crosshair select-none touch-none rounded-xl bg-paper/70"
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerLeave={up}
        onPointerCancel={up}
      >
        <line x1="100" y1="8" x2="100" y2="282" stroke="rgba(30,42,58,0.22)" strokeDasharray="3 4" />
        {!shown && (
          <path
            d={preset}
            fill="rgba(169,139,79,0.14)"
            stroke="#a98b4f"
            strokeWidth={1.4}
            strokeDasharray="4 3"
          />
        )}
        {shown ? (
          <>
            <path
              d={samples.map(([x, y], i) => `${i ? "L" : "M"} ${100 + x * 9} ${282 - y * 8.9}`).join(" ")}
              fill="rgba(169,139,79,0.2)"
              stroke="#a98b4f"
              strokeWidth={1.6}
            />
            {samples.map(([x, y], i) => (
              <circle key={i} cx={100 + x * 9} cy={282 - y * 8.9} r={2} fill="#a98b4f" />
            ))}
            <path
              d={samples.map(([x, y], i) => `${i ? "L" : "M"} ${100 - x * 9} ${282 - y * 8.9}`).join(" ")}
              fill="none"
              stroke="rgba(30,42,58,0.3)"
              strokeWidth={1}
              strokeDasharray="4 3"
            />
          </>
        ) : (
          <path
            d={preset}
            fill="none"
            stroke="rgba(30,42,58,0.3)"
            strokeWidth={1}
            strokeDasharray="4 3"
            transform="translate(200 0) scale(-1 1)"
          />
        )}
        <text x="8" y="16" fontSize="9" fill="#46536b" letterSpacing="1">
          {shown ? `已采样 ${samples.length} 点 · 弧长等距` : "在右侧按住拖动，手绘半侧轮廓"}
        </text>
      </svg>
      {raw && (
        <button
          onClick={() => {
            onRaw(null);
            setLive([]);
          }}
          className="mt-1 rounded-full border border-ink/15 px-3 py-0.5 text-[11px] text-ink-soft hover:border-gold/60 hover:text-gold"
        >
          清除手绘 · 改用参数
        </button>
      )}
    </div>
  );
}
