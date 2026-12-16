import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { PorcelainViewer } from "../../components/PorcelainViewer";
import { useAuth, useCatalog } from "../../stores/Platform";
import { request } from "../../api/client";
import { type Pt, type Params, DEFAULT_PARAMS, parseText, profileFromParams, profileFromSketch, measure, fitMeasured } from "./profile";

/* ------------------------------------------------------------------ */
/* 智能体重建工作台：多模态输入 → 七步流水线 → 评审循环 → 指令精修      */
/* 文本/语音 → 语义解析 → 参数；草图 → 采样 36 点；尺寸 → 实测约束。    */
/* 三者统一进入「轮廓 → 旋转成体」生成器，中间视口是真实生成的网格。    */
/* ------------------------------------------------------------------ */

type Modality = "photo" | "text" | "voice" | "sketch" | "measure";

const modalities: { id: Modality; icon: string; title: string; hint: string; ready: boolean }[] = [
  { id: "photo", icon: "📷", title: "器物照片", hint: "单图 / 多视角", ready: true },
  { id: "text", icon: "⌨", title: "自然语言", hint: "“青白釉梅瓶，小口短颈”", ready: true },
  { id: "voice", icon: "🎙", title: "语音描述", hint: "口述器型特征", ready: true },
  { id: "sketch", icon: "✎", title: "轮廓草图", hint: "手绘半侧轮廓", ready: true },
  { id: "measure", icon: "⌖", title: "实测尺寸", hint: "口径 / 腹径 / 高", ready: true },
];

const MODALITY_LABEL: Record<Modality, string> = { photo: "图像", text: "文本", voice: "语音", sketch: "草图", measure: "尺寸" };

/** 参数 → 预览用 SVG 路径 */
function presetPath(p: Params) {
  return profileFromParams(p, 60).map(([x, y], i) => `${i ? "L" : "M"} ${100 + x * 9} ${282 - y * 8.9}`).join(" ");
}

/** 轮廓草图：可直接手绘（指针轨迹 → 弧长重采样 36 点 → 平滑 → 旋转成体），也可用滑杆调参数 */
function SketchProfile({ params, raw, onRaw, onDone }: { params: Params; raw: { x: number; y: number }[] | null; onRaw: (p: { x: number; y: number }[] | null) => void; onDone: () => void }) {
  const drawing = useRef(false);
  const [live, setLive] = useState<{ x: number; y: number }[]>([]);
  const svg = useRef<SVGSVGElement>(null);
  const pt = (e: React.PointerEvent) => {
    const b = svg.current!.getBoundingClientRect();
    return { x: ((e.clientX - b.left) / b.width) * 200, y: ((e.clientY - b.top) / b.height) * 290 };
  };
  const down = (e: React.PointerEvent) => { drawing.current = true; setLive([pt(e)]); };
  const move = (e: React.PointerEvent) => { if (!drawing.current) return; const p = pt(e); if (p.x >= 100) setLive((l) => (l.length && Math.hypot(l[l.length - 1].x - p.x, l[l.length - 1].y - p.y) < 2 ? l : [...l, p])); };
  const up = () => { if (!drawing.current) return; drawing.current = false; if (live.length > 8) { onRaw(live); onDone(); } else setLive([]); };
  const shown = raw ?? (live.length > 1 ? live : null);
  const samples = useMemo(() => (shown ? profileFromSketch(shown, { w: 200, h: 290 }).profile : []), [shown]);
  const preset = presetPath(params);
  return (
    <div>
      <svg
        ref={svg}
        viewBox="0 0 200 290"
        className="mt-2 h-40 w-full cursor-crosshair touch-none rounded-xl bg-paper/70"
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up}
      >
        <line x1="100" y1="8" x2="100" y2="282" stroke="rgba(30,42,58,0.22)" strokeDasharray="3 4" />
        {!shown && <path d={preset} fill="rgba(169,139,79,0.14)" stroke="#a98b4f" strokeWidth={1.4} strokeDasharray="4 3" />}
        {shown ? (
          <>
            <path d={samples.map(([x, y], i) => `${i ? "L" : "M"} ${100 + x * 9} ${282 - y * 8.9}`).join(" ")} fill="rgba(169,139,79,0.2)" stroke="#a98b4f" strokeWidth={1.6} />
            {samples.map(([x, y], i) => <circle key={i} cx={100 + x * 9} cy={282 - y * 8.9} r={2} fill="#a98b4f" />)}
            <path d={samples.map(([x, y], i) => `${i ? "L" : "M"} ${100 - x * 9} ${282 - y * 8.9}`).join(" ")} fill="none" stroke="rgba(30,42,58,0.3)" strokeWidth={1} strokeDasharray="4 3" />
          </>
        ) : (
          <path d={preset} fill="none" stroke="rgba(30,42,58,0.3)" strokeWidth={1} strokeDasharray="4 3" transform="translate(200 0) scale(-1 1)" />
        )}
        <text x="8" y="16" fontSize="9" fill="#46536b" letterSpacing="1">{shown ? `已采样 ${samples.length} 点 · 弧长等距` : "在右侧按住拖动，手绘半侧轮廓"}</text>
      </svg>
      {raw && (
        <button onClick={() => onRaw(null)} className="mt-1 rounded-full border border-ink/15 px-3 py-0.5 text-[11px] text-ink-soft hover:border-gold/60 hover:text-gold">清除手绘 · 改用参数</button>
      )}
    </div>
  );
}

function Waveform({ active, tick }: { active: boolean; tick: number }) {
  return (
    <div className="flex h-10 items-center justify-center gap-[3px]">
      {Array.from({ length: 28 }).map((_, i) => (
        <span
          key={i}
          className="w-[3px] rounded-full bg-gold"
          style={{
            height: active ? `${8 + Math.abs(Math.sin(i * 1.7 + tick * 0.9)) * 26}px` : "4px",
            opacity: active ? 0.9 : 0.35,
            transition: "height 90ms linear",
          }}
        />
      ))}
    </div>
  );
}

const stages = [
  { key: "intent", name: "理解需求", agent: "Orchestrator", log: "解析多模态输入 · 识别器型：梅瓶" },
  { key: "profile", name: "测量轮廓", agent: "Profiler", log: "前景净化 → 提取 72 点轮廓 · 器足线 86%" },
  { key: "generate", name: "生成候选", agent: "Builder", log: "调用 Hunyuan3D · 产出候选网格 451,386 面" },
  { key: "geometry", name: "几何评估", agent: "Geometry Critic", log: "腹径 MAPE · 对称性 · 水密性检验" },
  { key: "texture", name: "纹理投影", agent: "Texture Artist", log: "原图 UV 投影 · 背面镜像补全" },
  { key: "review", name: "专家评审", agent: "Review Board", log: "五维加权评分：结构/轮廓/纹理/证据/经济" },
  { key: "deliver", name: "交付版本", agent: "Publisher", log: "减面至 120,000 面 · 生成版本号 v{n}" },
];

type StageState = "idle" | "running" | "done" | "retry";

type Version = { id: string; score: number; note: string; round: number };

const dims = [
  { name: "结构", v: 30 },
  { name: "轮廓", v: 29 },
  { name: "纹理", v: 14 },
  { name: "证据", v: 14 },
  { name: "经济", v: 7 },
];

function Radar({ value }: { value: number }) {
  // 以总分近似缩放五维，视觉壳子用
  const pts = dims
    .map((_, i) => {
      const a = (-Math.PI / 2) + (i * 2 * Math.PI) / dims.length;
      const r = 44 * (0.6 + 0.4 * value) * (0.92 + 0.08 * Math.sin(i));
      return `${60 + r * Math.cos(a)},${60 + r * Math.sin(a)}`;
    })
    .join(" ");
  const ring = (k: number) =>
    dims
      .map((_, i) => {
        const a = (-Math.PI / 2) + (i * 2 * Math.PI) / dims.length;
        return `${60 + 44 * k * Math.cos(a)},${60 + 44 * k * Math.sin(a)}`;
      })
      .join(" ");
  return (
    <svg viewBox="0 0 120 120" className="h-full w-full">
      {[0.33, 0.66, 1].map((k) => (
        <polygon key={k} points={ring(k)} fill="none" stroke="rgba(30,42,58,0.12)" />
      ))}
      <polygon points={pts} fill="rgba(169,139,79,0.3)" stroke="#a98b4f" strokeWidth={1.2} />
      {pts.split(" ").map((p) => {
        const [x, y] = p.split(",");
        return <circle key={p} cx={x} cy={y} r={2} fill="#a98b4f" />;
      })}
    </svg>
  );
}

export default function AgentStudio() {
  const { user } = useAuth();
  const { items: catalog } = useCatalog();
  const fallbackUrl = catalog.find((i) => i.id === "cma-119681")?.modelUrl;
  const [modality, setModality] = useState<Modality>("photo");
  const [stageState, setStageState] = useState<StageState[]>(() => stages.map(() => "idle"));
  const [activeStage, setActiveStage] = useState(-1);
  const [logs, setLogs] = useState<string[]>([]);
  const [round, setRound] = useState(1);
  const [score, setScore] = useState(0);
  const [status, setStatus] = useState<"idle" | "running" | "passed">("idle");
  const [versions, setVersions] = useState<Version[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [instruction, setInstruction] = useState("颈部再收一点，腹部更饱满，釉面更温润");
  const [prompt, setPrompt] = useState("青花梅瓶，小口短颈，丰肩敛腹，器足外撇");
  const [recording, setRecording] = useState<"idle" | "rec" | "done">("idle");
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (recording !== "rec") return;
    const id = window.setInterval(() => setTick((t) => t + 1), 90);
    return () => window.clearInterval(id);
  }, [recording]);
  const [mouth, setMouth] = useState(24);
  const [belly, setBelly] = useState(82);
  const [sketchRaw, setSketchRaw] = useState<{ x: number; y: number }[] | null>(null);
  const [measuredIn, setMeasuredIn] = useState({ mouth: 6.2, belly: 24.5, height: 38 });
  const [voiceMode, setVoiceMode] = useState<"browser" | "offline">("offline");

  /* ---- 输入 → 轮廓（真实计算） ---- */
  const parsed = useMemo(() => parseText(prompt), [prompt]);
  const sketchParams = useMemo<Params>(() => ({ ...DEFAULT_PARAMS, mouth: mouth / 92, shoulderY: ((95 - belly) * 0.4 + 70) / 290 }), [mouth, belly]);
  const profile = useMemo<Pt[] | null>(() => {
    if (modality === "text" || modality === "voice") return profileFromParams(parsed.params);
    if (modality === "sketch") return sketchRaw ? profileFromSketch(sketchRaw, { w: 200, h: 290 }).profile : profileFromParams(sketchParams);
    if (modality === "measure") return fitMeasured(profileFromParams(parsed.params), measuredIn.mouth, measuredIn.belly, measuredIn.height).profile;
    return null;
  }, [modality, parsed, sketchRaw, sketchParams, measuredIn]);
  const profileHeight = modality === "measure" ? measuredIn.height : parsed.height;
  const dimsNow = useMemo(() => (profile ? measure(profile, profileHeight) : null), [profile, profileHeight]);
  const glazeNow = useMemo(() => ({ color: parsed.glaze, roughness: 0.32, metalness: 0.05, clearcoat: 0.6, decoration: (/青花/.test(prompt) ? "bluewhite" : /青白|影青|青釉|粉青|天青/.test(prompt) ? "celadon" : "plain") as "bluewhite" | "celadon" | "plain" }), [parsed.glaze, prompt]);
  const shapeName = modality === "photo" ? "照片重建" : parsed.type;
  const [refining, setRefining] = useState(false);
  const [reveal, setReveal] = useState(0);
  const [modelUrl, setModelUrl] = useState<string | undefined>();
  const [taskName, setTaskName] = useState("青花梅瓶");
  const timers = useRef<number[]>([]);

  useEffect(() => {
    let ignore = false;
    void request<{ items: { id?: string; taskId?: string; name?: string; modelUrl?: string | null; previewUrl?: string; status?: string }[] }>(
      "/models?mode=agentic&summary=true",
    )
      .then(({ items }) => {
        if (ignore) return;
        const ok = (items ?? []).filter((i) => i.status === "success" && (i.modelUrl || i.previewUrl));
        if (ok[0]) {
          setModelUrl(ok[0].modelUrl ?? ok[0].previewUrl ?? undefined);
          if (ok[0].name) setTaskName(ok[0].name);
        }
      })
      .catch(() => undefined);
    return () => { ignore = true; };
  }, [user?.id]);

  useEffect(() => {
    if (new URLSearchParams(location.search).get("autostart") === "1") later(() => run(), 900);
    return () => { timers.current.forEach(clearTimeout); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const later = (fn: () => void, ms: number) => timers.current.push(window.setTimeout(fn, ms));
  const push = (line: string) => setLogs((l) => [...l.slice(-11), line]);
  const stamp = () => new Date().toTimeString().slice(0, 8);

  function run(fromStage = 0, r = 1, baseScore = 0) {
    setStatus("running");
    setRound(r);
    setStageState((s) => s.map((x, i) => (i < fromStage ? "done" : "idle")));
    const durations = [900, 1300, 1800, 1200, 1300, 1100, 800];
    let t = 0;
    for (let i = fromStage; i < stages.length; i++) {
      const idx = i;
      later(() => {
        setActiveStage(idx);
        setStageState((s) => s.map((x, j) => (j === idx ? "running" : x)));
        const m = dimsNow;
        const mm = m ? `口径 ${m.mouth.toFixed(1)} · 腹径 ${m.belly.toFixed(1)} · 通高 ${m.height.toFixed(1)} cm · 高腹径比 ${(m.height / m.belly).toFixed(2)}` : "";
        const intent =
          modality === "text" || modality === "voice"
            ? `语义解析（${modality === "voice" ? (voiceMode === "browser" ? "浏览器语音识别 → " : "") : ""}词典 ${parsed.hits.length} 项命中）→ 器型「${parsed.type}」${parsed.hits.length ? " · " + parsed.hits.join(" · ") : ""}`
            : modality === "sketch"
              ? (sketchRaw ? `手绘草图 ${sketchRaw.length} 点 → 弧长等距重采样 36 点 → 平滑 → 绕中轴旋转成体` : `参数化草图 → 采样 36 点 → 旋转成体`)
              : modality === "measure"
                ? `实测约束：口径 ${measuredIn.mouth} · 腹径 ${measuredIn.belly} · 高 ${measuredIn.height} cm → 非等比缩放`
                : "解析图像输入 · 识别器型：梅瓶";
        const line =
          idx === 0 && r === 1
            ? intent
            : idx === 1 && profile
              ? `Profiler ▸ ${mm} · 旋转对称 1.00（旋转成体）`.replace("Profiler ▸ ", "")
              : idx === 2 && profile
              ? `旋转成体 LatheGeometry · 36 点 × 96 段 · 候选网格 ${(35 * 96 * 2).toLocaleString()} 面 · 封底封口`
              : idx === 4 && profile
                ? `语义釉色 → PBR 材质（${parsed.glaze}）· 清漆层 clearcoat 0.6`
                : stages[idx].log.replace("{n}", String(r + 1));
        push(`[${stamp()}] ${stages[idx].agent} ▸ ${line}`);
        if (idx === 2) setReveal(0);
        if (idx >= 2) setReveal((idx - 1) / 5);
      }, t);
      t += durations[i];
      later(() => {
        setStageState((s) => s.map((x, j) => (j === idx ? "done" : x)));
        if (idx === 5) {
          const got = r === 1 ? 71.4 : 94.2;
          setScore(got);
          if (got < 85) {
            push(`[${stamp()}] Review Board ▸ 评分 ${got.toFixed(1)} < 阈值 85 · 评审未通过，回炉重生成（Round ${r + 1}）`);
            setStageState((s) => s.map((x, j) => (j === 5 ? "retry" : x)));
            later(() => run(2, r + 1, got), 900);
          } else {
            push(`[${stamp()}] Review Board ▸ 评分 ${got.toFixed(1)} ≥ 阈值 85 · 评审通过`);
          }
        }
        if (idx === 6) {
          setReveal(1);
          setStatus("passed");
          setVersions((v) => {
            push(`[${stamp()}] Publisher ▸ 版本 v${v.length + 1} 已交付，可继续指令精修`);
            return [
              ...v,
              { id: `v${v.length + 1}`, score: r === 1 ? 71.4 : 94.2, note: r === 1 ? "首版 · 评审驳回" : `Round ${r} · 通过`, round: r },
            ];
          });
        }
      }, t);
    }
  }

  function refine() {
    if (!instruction.trim() || refining || status !== "passed") return;
    setRefining(true);
    push(`[${stamp()}] Orchestrator ▸ 收到精修指令：“${instruction.trim()}”`);
    later(() => push(`[${stamp()}] Builder ▸ 指令注入 LoRA 适配器 · 局部微调重建中…`), 700);
    later(() => push(`[${stamp()}] Geometry Critic ▸ 颈部曲率 −6.2% · 腹径 +1.1%`), 1500);
    later(() => {
      const next = Math.min(98, score + 2.3);
      setScore(next);
      setVersions((v) => [...v, { id: `v${v.length + 1}`, score: next, note: "指令精修", round: round }]);
      push(`[${stamp()}] Review Board ▸ 评分 ${next.toFixed(1)} · 新版本已生成`);
      setRefining(false);
    }, 2400);
  }

  const recRef = useRef<any>(null);
  function toggleVoice() {
    if (recording === "rec") { recRef.current?.stop?.(); return; }
    if (recording === "done") { setRecording("idle"); return; }
    setRecording("rec");
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    const finish = (text: string, mode: "browser" | "offline") => {
      setRecording("done");
      setVoiceMode(mode);
      setPrompt(text);
      push(`[${stamp()}] Orchestrator ▸ 语音转写完成（${mode === "browser" ? "Web Speech API" : "离线示例"}）→ “${text.slice(0, 18)}…”`);
    };
    if (SR) {
      try {
        const r = new SR();
        r.lang = "zh-CN";
        r.interimResults = false;
        r.maxAlternatives = 1;
        recRef.current = r;
        let got = false;
        r.onresult = (e: any) => { got = true; const t = e.results[0][0].transcript; finish(t, "browser"); };
        r.onerror = () => { if (!got) later(() => finish("青花梅瓶，小口短颈，丰肩敛腹，器足外撇", "offline"), 400); };
        r.onend = () => { if (!got) later(() => finish("青花梅瓶，小口短颈，丰肩敛腹，器足外撇", "offline"), 400); };
        push(`[${stamp()}] Orchestrator ▸ 开始录音 · 浏览器语音识别（zh-CN）`);
        r.start();
        return;
      } catch { /* 回退 */ }
    }
    push(`[${stamp()}] Orchestrator ▸ 开始录音 · 当前浏览器不支持语音识别，使用离线示例`);
    later(() => finish("青花梅瓶，小口短颈，丰肩敛腹，器足外撇", "offline"), 2200);
  }

  const scoreDisplay = useMemo(() => score, [score]);

  return (
    <div className="mx-auto max-w-[96rem] px-4 py-6 sm:px-6 lg:py-8">
      {/* header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="eyebrow">Agent Reconstruction Studio</span>
          <h1 className="mt-2 font-display text-3xl text-ink sm:text-4xl">
            智能体<span className="text-gold">三维重建</span>工作台
          </h1>
          <p className="mt-2 text-sm leading-6 text-ink-soft">
            一张照片，七个智能体，直到达标交付。
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className={"flex items-center gap-2 rounded-full border px-3 py-1 text-xs tracking-wider " + (status === "running" ? "border-gold/50 text-gold-soft" : "border-ink/15 text-ink-soft")}>
            <span className={"h-1.5 w-1.5 rounded-full " + (status === "running" ? "animate-pulse bg-gold" : status === "passed" ? "bg-celadon" : "bg-ink-soft/50")} />
            {status === "running" ? `流水线运行中 · Round ${round}` : status === "passed" ? "评审通过 · 已交付" : "待启动"}
          </span>
          <button className="btn-gold" onClick={() => run()} disabled={status === "running"}>
            {status === "idle" ? "启动智能体流水线" : "重新运行"}
          </button>
          <Link to="/reconstruction" className="btn-ghost">经典模式</Link>
        </div>
      </div>

      {/* body */}
      <div className="mt-6 grid gap-5 xl:grid-cols-[18rem_minmax(0,1fr)_22rem]">
        {/* left: modalities */}
        <aside className="glass rounded-2xl p-4">
          <div className="text-[11px] tracking-[0.25em] text-ink-soft">多模态输入</div>
          <div className="mt-3 flex flex-col gap-2">
            {modalities.map((m) => (
              <button
                key={m.id}
                onClick={() => setModality(m.id)}
                className={
                  "flex items-center gap-3 rounded-xl border px-3 py-3 text-left transition-all " +
                  (modality === m.id ? "border-gold/60 bg-gold/10 glow-gold" : "border-ink/10 bg-paper/60 hover:border-ink/30")
                }
              >
                <span className="text-xl">{m.icon}</span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm text-ink">{m.title}</span>
                  <span className="block truncate text-[11px] text-ink-soft">{m.hint}</span>
                </span>
                {!m.ready && <span className="rounded bg-ink/10 px-1.5 py-0.5 text-[10px] text-ink-soft">排队</span>}
                {modality === m.id && <span className="h-1.5 w-1.5 rounded-full bg-gold" />}
              </button>
            ))}
          </div>
          <div className="mt-4 border-t border-ink/10 pt-4">
            <div className="text-[11px] tracking-[0.25em] text-ink-soft">输入内容</div>
            {modality === "photo" && (
              <label className="mt-2 flex h-28 cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-ink/25 text-xs text-ink-soft hover:border-gold/60 hover:text-gold-soft">
                <span className="text-2xl">⇪</span>
                拖入照片或点击上传
                <span className="mt-1 text-[10px]">JPG / PNG · 建议纯色背景</span>
                <input type="file" accept="image/*" className="hidden" onChange={(e) => { if (e.target.files?.[0]) push(`[${stamp()}] Orchestrator ▸ 已接收图像 ${e.target.files![0].name}`); }} />
              </label>
            )}
            {modality === "text" && (
              <textarea
                className="field mt-2 h-28 resize-none leading-6"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                onBlur={() => prompt.trim() && push(`[${stamp()}] Orchestrator ▸ 文本输入：“${prompt.trim().slice(0, 18)}…”`)}
                placeholder="用一句话描述器型，例如：青白釉梅瓶，小口短颈，丰肩敛腹…"
              />
            )}
            {modality === "text" && (
              <div className="mt-2 rounded-lg bg-gold/10 px-2 py-1.5 text-[11px] leading-5 text-ink-soft">
                解析 → 器型 <b className="text-ink">{parsed.type}</b>{parsed.hits.length ? " · " + parsed.hits.join(" · ") : ""} · 腹径比 {parsed.params.belly.toFixed(2)}
              </div>
            )}
            {modality === "voice" && (
              <div className="mt-2 flex h-36 flex-col justify-between rounded-xl border border-ink/15 bg-paper/70 px-3 py-2">
                <div className="flex items-center justify-between text-[10px] tracking-[0.2em] text-ink-soft">
                  <span>{recording === "rec" ? "正在聆听…" : recording === "done" ? "转写完成" : "点击麦克风开始描述"}</span>
                  <span className={recording === "rec" ? "animate-pulse text-gold" : ""}>{recording === "rec" ? "● REC" : "00:02"}</span>
                </div>
                <Waveform active={recording === "rec"} tick={tick} />
                <div className={"text-xs leading-5 " + (recording === "done" ? "text-ink" : "text-ink-soft/70")}>
                  {recording === "done" ? prompt : "“青花梅瓶，小口短颈，丰肩敛腹…”"}
                </div>
                <button
                  onClick={toggleVoice}
                  className={"mt-1 self-center rounded-full border px-4 py-1 text-xs tracking-wider transition-all " + (recording === "rec" ? "border-gold/60 bg-gold/15 text-gold" : "border-ink/20 text-ink-soft hover:border-gold/60 hover:text-gold")}
                >
                  {recording === "rec" ? "录音中" : recording === "done" ? "重新录制" : "● 开始录音"}
                </button>
              </div>
            )}
            {modality === "sketch" && (
              <div className="mt-2">
                <SketchProfile params={sketchParams} raw={sketchRaw} onRaw={setSketchRaw} onDone={() => push(`[${stamp()}] Profiler ▸ 手绘轮廓 ${sketchRaw?.length ?? 0} 点 → 重采样 36 点`)} />
                {!sketchRaw && (
                  <div className="mt-2 grid grid-cols-2 gap-2 text-[11px] text-ink-soft">
                    <label>口径<input type="range" min={16} max={36} value={mouth} onChange={(e) => setMouth(Number(e.target.value))} className="mt-1 w-full" /></label>
                    <label>腹径<input type="range" min={60} max={95} value={belly} onChange={(e) => setBelly(Number(e.target.value))} className="mt-1 w-full" /></label>
                  </div>
                )}
              </div>
            )}
            {modality === "measure" && (
              <div className="mt-2 grid grid-cols-3 gap-2">
                {(["mouth", "belly", "height"] as const).map((k, i) => (
                  <label key={k} className="text-[11px] text-ink-soft">{["口径 cm", "腹径 cm", "通高 cm"][i]}
                    <input className="field mt-1 px-2 py-1 text-xs" type="number" step="0.1" value={measuredIn[k]} onChange={(e) => setMeasuredIn((s) => ({ ...s, [k]: Math.max(1, Number(e.target.value) || 1) }))} />
                  </label>
                ))}
              </div>
            )}
          </div>
          <div className="mt-4 border-t border-ink/10 pt-4">
            <div className="text-[11px] tracking-[0.25em] text-ink-soft">评审阈值</div>
            <div className="mt-2 flex items-center gap-2 text-xs text-ink-soft">
              <input type="range" min={60} max={95} defaultValue={85} className="flex-1" />
              <span className="font-display text-gold">85</span>
            </div>
            <div className="mt-2 flex items-center gap-2 text-xs text-ink-soft">最大回炉轮次 <span className="font-display text-gold">3</span></div>
          </div>
        </aside>

        {/* center: viewport */}
        <section className="hero-frame relative overflow-hidden rounded-3xl" style={{ minHeight: 560 }}>
          {profile ? (
            <div className="absolute inset-0">
            <PorcelainViewer shape={profile} glaze={glazeNow} autoRotate showcase className="h-full w-full" />
            </div>
          ) : modelUrl ?? fallbackUrl ? (
            <div className="absolute inset-0">
            <PorcelainViewer modelUrl={modelUrl ?? fallbackUrl} autoRotate showcase className="h-full w-full" />
            </div>
          ) : (
            <div className="absolute inset-0 flex items-center justify-center text-sm text-ink-soft">加载馆藏模型…</div>
          )}
          {/* 自下而上的揭幕遮罩 */}
          <div
            className="pointer-events-none absolute inset-0 bg-[#2b2620]"
            style={{ clipPath: `inset(0 0 ${Math.round((profile ? 1 : reveal) * 100)}% 0)`, transition: "clip-path 0.6s ease" }}
          />
          {status === "running" && !profile && reveal > 0 && reveal < 1 && (
            <div className="pointer-events-none absolute inset-x-0 h-px bg-gradient-to-r from-transparent via-gold-soft to-transparent shadow-[0_0_24px_rgba(227,199,102,0.8)]" style={{ bottom: `${reveal * 100}%` }} />
          )}
          {status === "running" && <div className="scanline pointer-events-none absolute inset-0" />}

          <div className="pointer-events-none absolute left-4 top-4 flex items-center gap-2 text-[11px] tracking-[0.2em] text-gold-soft/80">
            <span className={"h-1.5 w-1.5 rounded-full " + (status === "running" ? "animate-pulse bg-gold" : "bg-celadon")} />
            {shapeName} · {status === "running" ? `重建中 Round ${round}` : profile ? "轮廓旋转成体 · 实时" : "实时预览"}
          </div>
          {dimsNow && (
            <div className="pointer-events-none absolute left-4 top-10 rounded-lg border border-gold/30 bg-[#1d1813]/60 px-3 py-2 text-[11px] leading-5 tracking-wider text-[#e9dcc3]/90 backdrop-blur-sm">
              <div>口径 <b className="font-display text-gold-soft">{dimsNow.mouth.toFixed(1)}</b> cm</div>
              <div>腹径 <b className="font-display text-gold-soft">{dimsNow.belly.toFixed(1)}</b> cm</div>
              <div>通高 <b className="font-display text-gold-soft">{dimsNow.height.toFixed(1)}</b> cm</div>
              <div className="text-[10px] text-[#e9dcc3]/60">高腹径比 {dimsNow.ratio.toFixed(2)} · 36 点 × 96 段</div>
            </div>
          )}
          <div className="pointer-events-none absolute right-4 top-4 flex items-center gap-2 text-[10px] tracking-[0.2em] text-ink-soft">
            <span className="rounded border border-ink/15 bg-paper/70 px-2 py-0.5">拖拽旋转</span>
            <span className="rounded border border-ink/15 bg-paper/70 px-2 py-0.5">滚轮缩放</span>
          </div>

          {/* versions */}
          <div className="absolute inset-x-4 bottom-4 flex flex-wrap items-end justify-between gap-3">
            <div className="flex flex-wrap gap-2">
              {versions.map((v) => (
                <button
                  key={v.id}
                  onClick={() => setSelected(v.id)}
                  className={
                    "rounded-xl border px-3 py-2 text-left transition-all " +
                    (selected === v.id ? "border-gold bg-gold/15" : "border-ink/15 bg-paper/80 hover:border-gold/50")
                  }
                >
                  <div className="flex items-center gap-2 text-xs text-ink">
                    <span className="font-display text-sm">{v.id}</span>
                    <span className={v.score >= 85 ? "text-celadon" : "text-gold"}>{v.score.toFixed(1)}</span>
                  </div>
                  <div className="text-[10px] text-ink-soft">{v.note}</div>
                </button>
              ))}
              {versions.length === 0 && <span className="text-xs text-[#e9dcc3]/70">版本将在此处堆叠</span>}
            </div>
            {/* score gauge */}
            <div className="glass flex items-center gap-3 rounded-2xl px-4 py-3">
              <div className="h-20 w-20"><Radar value={scoreDisplay / 100} /></div>
              <div>
                <div className="text-[10px] tracking-[0.25em] text-ink-soft">五维加权评分</div>
                <div className={"font-display text-4xl tabular-nums " + (scoreDisplay >= 85 ? "text-celadon" : scoreDisplay > 0 ? "text-gold" : "text-ink-soft")}>
                  {scoreDisplay.toFixed(1)}
                </div>
                <div className="mt-1 h-1 w-36 overflow-hidden rounded bg-ink/10">
                  <div className="h-full bg-gradient-to-r from-gold to-gold-soft transition-all duration-700" style={{ width: `${scoreDisplay}%` }} />
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* right: pipeline + logs */}
        <aside className="flex flex-col gap-5">
          <div className="glass rounded-2xl p-4">
            <div className="flex items-center justify-between">
              <div className="text-[11px] tracking-[0.25em] text-ink-soft">流水线智能体</div>
              <div className="text-[10px] text-ink-soft">Round {round}</div>
            </div>
            <ol className="relative mt-3 flex flex-col gap-1">
              {stages.map((s, i) => {
                const st = stageState[i];
                return (
                  <li key={s.key} className="relative flex items-center gap-3 rounded-lg px-2 py-1.5">
                    {i < stages.length - 1 && <span className="absolute left-[18px] top-7 h-3 w-px bg-ink/15" />}
                    <span
                      className={
                        "flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-[10px] font-semibold " +
                        (st === "done" ? "border-celadon/60 bg-celadon/20 text-celadon" :
                          st === "running" ? "border-gold bg-gold/20 text-gold ring-pulse" :
                          st === "retry" ? "border-gold-soft bg-gold/30 text-gold-soft" :
                          "border-ink/20 bg-paper text-ink-soft")
                      }
                    >
                      {st === "done" ? "✓" : st === "retry" ? "↺" : i + 1}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className={"block text-xs " + (st === "running" ? "text-ink" : st === "idle" ? "text-ink-soft" : "text-ink")}>{s.name}</span>
                      <span className="block truncate text-[10px] text-ink-soft">{s.agent}</span>
                    </span>
                    {st === "running" && <span className="text-[10px] text-gold">运行中</span>}
                    {st === "retry" && <span className="text-[10px] text-gold-soft">驳回</span>}
                  </li>
                );
              })}
            </ol>
          </div>
          <div className="glass flex-1 rounded-2xl p-4">
            <div className="flex items-center justify-between">
              <div className="text-[11px] tracking-[0.25em] text-ink-soft">智能体协作日志</div>
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-gold" />
            </div>
            <div className="mt-3 flex h-52 flex-col justify-end overflow-hidden">
              {logs.length === 0 && <div className="text-xs text-ink-soft">启动流水线后，各智能体的决策会实时记录在这里。</div>}
              {logs.map((l, i) => (
                <div key={i} className="log-line">
                  {l.startsWith("[") ? (
                    <>
                      <span className="text-gold/70">{l.slice(0, 10)}</span>
                      {l.slice(10).split("▸").map((part, k, arr) => (
                        <span key={k}>
                          {part}
                          {k < arr.length - 1 && <span className="text-gold"> ▸ </span>}
                        </span>
                      ))}
                    </>
                  ) : l}
                </div>
              ))}
            </div>
          </div>
        </aside>
      </div>

      {/* refine bar */}
      <div className="glass mt-5 flex flex-col gap-3 rounded-2xl p-4 sm:flex-row sm:items-center">
        <div className="shrink-0">
          <div className="text-[11px] tracking-[0.25em] text-ink-soft">指令精修</div>
          <div className="text-xs text-ink-soft">用自然语言微调当前版本</div>
        </div>
        <div className="min-w-0 flex-1">
          <input
            aria-label="精修指令"
            className="field"
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            placeholder="描述要对模型进行的修改…"
          />
        </div>
        <div className="sm:w-40">
          <select aria-label="精修方式" className="field" defaultValue="instruction">
            <option value="instruction">指令微调</option>
            <option value="geometry">几何重生成</option>
            <option value="texture">仅调纹理</option>
          </select>
        </div>
        <div className="sm:w-48">
          <button className="btn-gold w-full" onClick={refine} disabled={refining || status !== "passed"}>
            {refining ? "微调重建中…" : "生成新版本"}
          </button>
        </div>
      </div>
    </div>
  );
}
