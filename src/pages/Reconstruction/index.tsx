import { Fragment, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { PorcelainViewer } from "../../components/PorcelainViewer";
import { UploadPanel } from "../../components/UploadPanel";
import { getProfile } from "../../api/profiles";
import {
  asCurrent,
  PorcelainReconstructionService as service,
} from "../../services/PorcelainReconstructionService";
import { usePorcelainModel } from "../../stores/PorcelainModelManager";
import { useAuth } from "../../stores/Platform";
import { backendEndpoint, request } from "../../api/client";
import type { AgentEngine, CaptureEvidence, ModelInfo, MouthChoice, ReconstructTask, ReconstructionHealth, ReconstructionOutputQuality, ReferenceAngle } from "../../types/porcelain";
import { AgentTrace, AgentVersions } from "./AgentWorkbench";

const ENGINE_OPTIONS: { name: AgentEngine; label: string }[] = [
  { name: "auto", label: "自动选择（按器型和可用视角）" },
  { name: "hunyuan_cloud", label: "腾讯云混元 3D Pro" },
  { name: "tripo_cloud", label: "Tripo3D 云端" },
  { name: "hunyuan", label: "本地混元 2mini" },
  { name: "hunyuan_mv_turbo", label: "本地混元 2mv Turbo · 多视角白模" },
];

interface SavedReconstruction {
  taskId: string;
  created: number;
  status: string;
  name: string;
  currentVersion?: string | null;
  saved: boolean;
}

const CAPABILITIES = [
  ["visionDirector", "VLM 视觉导演"],
  ["imageGeneration", "多视角生图"],
  ["hunyuan_cloud", "腾讯云混元 3D Pro"],
  ["tripo_cloud", "Tripo 3D"],
  ["hunyuan", "本地混元 2mini"],
  ["hunyuan_mv_turbo", "本地混元 2mv Turbo"],
] as const;

export default function Reconstruction({ embedded = false }: { embedded?: boolean }) {
  const { user } = useAuth(),
    { current, setCurrent, clearCurrent } = usePorcelainModel();
  const [task, setTask] = useState<ReconstructTask | null>(null),
    [result, setResult] = useState<ModelInfo | null>(null),
    [error, setError] = useState(""),
    [saved, setSaved] = useState(false),
    [confirmDelete, setConfirmDelete] = useState(false),
    [agentEngine, setAgentEngine] = useState<AgentEngine>("auto"),
    [outputQuality, setOutputQuality] = useState<ReconstructionOutputQuality>("standard"),
    [health, setHealth] = useState<ReconstructionHealth | null>(null),
    [enableMultiview, setEnableMultiview] = useState(false),
    [enableTurboAiViews, setEnableTurboAiViews] = useState(false),
    [flatPrior, setFlatPrior] = useState(false),
    [reviewViews, setReviewViews] = useState(false),
    [catalogPhoto, setCatalogPhoto] = useState<File>(),
    [submitting, setSubmitting] = useState(false),
    [historyState, setHistoryState] = useState<{ userId: string; items: SavedReconstruction[]; error?: string } | null>(null);
  const historyData = historyState?.userId === user?.id ? historyState : null;
  const history = historyData?.items ?? [];
  const active = useRef(true);
  const watchRevision = useRef(0);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
      watchRevision.current += 1;
    };
  }, []);
  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function pollModelStatus() {
      try {
        const response = await fetch(backendEndpoint("/health"));
        if (!response.ok) throw new Error();
        const next: ReconstructionHealth = await response.json();
        if (!stopped) {
          setHealth(next);
          if (next.hunyuanModel?.status === "loading") timer = setTimeout(pollModelStatus, 2000);
        }
      } catch {
        if (!stopped) timer = setTimeout(pollModelStatus, 3000);
      }
    }
    void pollModelStatus();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
    };
  }, []);
  const [params] = useSearchParams();
  const artifact = params.get("artifact");
  useEffect(() => {
    if (!user || !artifact) return;
    const abort = new AbortController();
    setCatalogPhoto(undefined);
    void getProfile(artifact).then(async ({ item }) => {
      if (!item?.imageUrl) throw new Error("馆藏照片暂不可用。");
      const response = await fetch(item.imageUrl, { signal: abort.signal });
      if (!response.ok) throw new Error("馆藏照片读取失败。");
      const image = await response.blob();
      if (!abort.signal.aborted) setCatalogPhoto(new File([image], item.id + ".jpg", { type: image.type }));
    }).catch((error: Error) => { if (!abort.signal.aborted) setError(error.message); });
    return () => abort.abort();
  }, [artifact, user?.id]);
  const loading = task?.status === "processing";
  const awaitingReview = task?.status === "awaiting_review";
  const imageEditing = health?.capabilities?.imageGeneration === true;
  const turbo = agentEngine === "hunyuan_mv_turbo";
  const aiViews = imageEditing && (turbo ? enableTurboAiViews : enableMultiview);
  const standardOnly = turbo || agentEngine === "tripo_cloud";
  const viewBusy = task?.viewOperation?.status === "processing";

  const refining = task?.refinement?.status === "processing" || result?.refinement?.status === "processing"
    && task?.refinement == null;
  const currentId = current?.source === "uploaded" ? current.id : undefined;
  const pendingKey = "qjqn-pending:" + user?.id;
  // 只在"纯加载"阶段用不定进度条；图像分割、结构推理这些阶段照实给百分比。
  const preparingModel =
    !!loading &&
    /导入|读取本地权重|读取权重|构建网络|构建管线|预热|加载模型到/i.test(
      task?.stage ?? "",
    );
  async function watch(id: string) {
    const revision = ++watchRevision.current;
    const watching = () => active.current && revision === watchRevision.current;
    try {
      while (watching()) {
        const status = await service.getTask(id);
        if (!watching()) return;
        setTask(status);
        if (status.viewOperation?.status === "error") setError(status.viewOperation.error ?? "重画失败");
        if (status.status === "awaiting_review" && status.viewOperation?.status !== "processing") break;
        if (status.status === "success" && status.refinement?.status !== "processing" && status.viewOperation?.status !== "processing") {
          const model = await service.getModel(id);
          if (!watching()) return;
          setResult(model);
          setCurrent(asCurrent(model));
          localStorage.removeItem(pendingKey);
          break;
        }
        if (!["processing", "success", "awaiting_review"].includes(status.status)) {
          setError(status.error ?? "任务已取消");
          localStorage.removeItem(pendingKey);
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
    } catch (e) {
      if (watching()) {
        setError((e as Error).message);
        setTask(null);
      }
    }
  }
  useEffect(() => {
    if (!user) return;
    const id = localStorage.getItem(pendingKey);
    if (id) {
      setTask({ taskId: id, status: "processing" });
      void watch(id);
    }
  }, [user?.id]);
  useEffect(() => {
    if (!user || !currentId || result || localStorage.getItem(pendingKey)) return;
    let ignore = false;
    void service.getModel(currentId, current?.version).then((model) => {
      if (ignore) return;
      setResult(model);
      if (model.refinement?.status === "processing") void watch(currentId);
    }).catch(() => undefined);
    return () => { ignore = true; };
  }, [user?.id, currentId, current?.version, result, pendingKey]);
  useEffect(() => {
    if (!user || loading || refining) return;
    const userId = user.id;
    let ignore = false;
    void request<{ items: SavedReconstruction[] }>("/models?summary=true")
      .then(({ items }) => {
        if (!ignore) setHistoryState({ userId, items: items.filter((item) => item.status === "success") });
      }).catch((error: Error) => {
        if (!ignore) setHistoryState({ userId, items: [], error: error.message });
      });
    return () => { ignore = true; };
  }, [user?.id, loading, refining, result?.currentVersion]);
  // 从全局恢复的模型也要显示「已保存」，不然切回页面按钮又变回「保存模型」。
  useEffect(() => {
    const id = current?.porcelain?.id;
    if (!id) return;
    let ignore = false;
    request<{ items: { taskId?: string; id?: string; saved?: boolean }[] }>(
      "/models?summary=true",
    )
      .then((data) => {
        const hit = (data.items ?? []).find(
          (item) => (item.taskId ?? item.id) === id,
        );
        if (!ignore) setSaved(Boolean(hit?.saved));
      })
      .catch(() => undefined);
    return () => { ignore = true; };
  }, [current?.porcelain?.id]);
  async function upload(file: File, mouth: MouthChoice, capture?: CaptureEvidence) {
    setError("");
    await startTask(() => service.reconstructAgentic(
      file, agentEngine, aiViews, !turbo && flatPrior ? "flat" : "auto",
      aiViews && reviewViews, capture, mouth,
      standardOnly ? "standard" : outputQuality,
    ));
  }
  async function updateViews(action: (taskId: string) => Promise<ReconstructTask>) {
    const taskId = task?.taskId ?? result?.porcelain.id;
    if (!taskId || viewBusy || submitting) return;
    setSubmitting(true);
    setError("");
    try {
      const next = await action(taskId);
      setTask((previous) => ({ ...previous, ...next }));
      await watch(taskId);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  }
  async function cancelTask(taskId: string) {
    try {
      await request("/task/" + taskId, { method: "DELETE" });
      await watch(taskId);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function startTask(create: () => Promise<ReconstructTask>) {
    setError("");
    setResult(null);
    setSaved(false);
    setSubmitting(true);
    try {
      const created = await create();
      setTask(created);
      localStorage.setItem(pendingKey, created.taskId);
      await watch(created.taskId);
    } catch (e) {
      setError((e as Error).message);
      setTask(null);
    } finally {
      setSubmitting(false);
    }
  }
  async function refine(instruction: string, base: string) {
    if (!result || loading || refining || submitting) return;
    setError("");
    setSubmitting(true);
    try {
      const id = result.porcelain.id;
      const accepted = await service.refine(id, instruction, "auto", base, false);
      setTask((previous) => ({ ...previous, ...accepted }));
      localStorage.setItem(pendingKey, id);
      await watch(id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  }
  async function openHistory(item: SavedReconstruction) {
    setError("");
    setSubmitting(true);
    try {
      const model = await service.getModel(item.taskId);
      setTask(null);
      setResult(model);
      setSaved(item.saved);
      setCurrent(asCurrent(model));
      if (model.refinement?.status === "processing") await watch(item.taskId);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  }
  async function selectVersion(version: string) {
    if (!result || submitting || loading || refining) return;
    if (version === (result.selectedVersion ?? result.currentVersion)) return;
    setSubmitting(true);
    setError("");
    try {
      const model = await service.getModel(result.porcelain.id, version);
      setTask(null);
      setResult(model);
      setCurrent(asCurrent(model));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  }
  async function remove() {
    const targetId = result?.porcelain.id ?? current?.porcelain?.id;
    if (!targetId) return;
    try {
      await service.deleteModel(targetId);
      setResult(null);
      setTask(null);
      clearCurrent();
      setSaved(false);
      setHistoryState((state) => state && { ...state, items: state.items.filter((item) => item.taskId !== targetId) });
      setConfirmDelete(false);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  const shown =
    result ??
    (current?.porcelain
      ? {
          porcelain: current.porcelain,
          modelUrl: current.modelUrl,
          previewUrl: current.previewUrl,
          engine: current.engine,
          report: current.report,
          note: "",
        }
      : null);
  // 切到别的页面再回来时 result 会丢，但全局的 current 还在，介绍要从它这里补。
  const recognition = result?.recognition ?? current?.recognition ?? null;
  const agentData = task?.mode === "agentic"
    ? { ...(result?.porcelain.id === task.taskId ? result : undefined), ...task }
    : !loading && result?.mode === "agentic" ? result : null;
  const agentId = task?.mode === "agentic" ? task.taskId : result?.porcelain.id;
  const preferFullMesh = result?.mode === "multiview" || shown?.engine === "hunyuan";
  const viewerModelUrl = preferFullMesh
    ? shown?.modelUrl ?? shown?.previewUrl
    : shown?.previewUrl ?? shown?.modelUrl;
  const mouthProjection = shown?.porcelain.textureProjection;
  const mouthLabel = mouthProjection?.mouthSource && {
    open: "敞口",
    covered: "有盖／封闭",
    unknown: "待确认，可选择器口状态后重新复原",
  }[mouthProjection.mouth ?? "unknown"];
  return (
    <div className={embedded ? "mt-2" : "page-shell"}>
      {!embedded && (
        <>
          <h1 className="font-display text-3xl">瓷器三维复原</h1>
          <p className="mt-2 text-sm text-ink-soft">
            上传器物照片，查看从前景净化到模型质检的过程，并在初版上继续精修。
            重建完可以{" "}
            <Link to="/fingerprint" className="text-gold underline">以形搜形</Link>
            ，在馆藏里找形制最接近的器物。
          </p>
          <p className="mt-1 text-xs text-ink-soft">
            能绕器物拍一圈的话，用{" "}
            <Link to="/multiview" className="text-gold underline">环绕建档</Link>{" "}
            拿真实几何（多点摄影测量，慢一些）。
          </p>
        </>
      )}
      <ul className="mt-5 flex flex-wrap gap-2" aria-label="三维重建服务能力">
        {CAPABILITIES.map(([key, label]) => {
          const configured = health?.capabilities?.[key];
          const state = key === "hunyuan" && configured ? health?.hunyuanModel : undefined;
          const ready = configured && state?.status !== "error" && state?.status !== "loading";
          const detail = key === "visionDirector" ? health?.vlmModel : key === "imageGeneration" ? health?.imageModel : state?.stage;
          return (
            <li key={key} title={configured ? detail ?? undefined : undefined}
              className="flex items-center gap-2 rounded-full border border-ink/15 px-3 py-1.5 text-xs">
              <span aria-hidden="true" className={"h-2 w-2 rounded-full " + (ready ? "bg-emerald-600" : configured ? "bg-amber-500" : "bg-ink/25")} />
              {label}
              <span className="text-ink-soft">{configured == null ? "检测中" : !configured ? "未配置" :
                state?.status === "loading" ? "加载中" : state?.status === "error" ? "加载失败" : "已配置"}</span>
            </li>
          );
        })}
      </ul>
      {!user ? (
        <div className="panel mt-8 p-5">
          <Link className="btn-gold w-full" to={"/auth?next=" + encodeURIComponent("/reconstruction" + (artifact ? "?" + params.toString() : ""))}>
            登录后上传并保存模型
          </Link>
        </div>
      ) : (
        <div className="mt-6 grid gap-5 sm:mt-8 sm:gap-8 lg:grid-cols-[340px_1fr]">
          <div className="space-y-4">
          <UploadPanel
            loading={!!loading || awaitingReview || refining || submitting}
            onReconstruct={upload}
            initialFile={catalogPhoto}
            multiviewShape={turbo}
            requiresExtraView={turbo && !aiViews}
            agentOptions={
              <div className="space-y-2 rounded-lg border border-gold/25 bg-gold/5 p-3 text-xs text-ink-soft">
                <label className="flex items-center justify-between gap-2">
                  生成引擎
                  <select value={agentEngine} disabled={loading || refining || submitting}
                    onChange={(event) => setAgentEngine(event.target.value as AgentEngine)}
                    className="min-w-0 rounded border border-ink/20 bg-paper px-2 py-1.5 text-ink">
                    {ENGINE_OPTIONS.map(({ name, label }) => <option key={name} value={name}
                      disabled={name !== "auto" && !health?.capabilities?.[name]}>{label}</option>)}
                  </select>
                </label>
                <label className="flex items-center justify-between gap-2">
                  输出精度
                  <select value={standardOnly ? "standard" : outputQuality}
                    disabled={standardOnly || loading || awaitingReview || refining || submitting}
                    onChange={(event) => setOutputQuality(event.target.value as ReconstructionOutputQuality)}
                    className="min-w-0 rounded border border-ink/20 bg-paper px-2 py-1.5 text-ink">
                    <option value="standard">标准</option>
                    <option value="high">高精度 · 2K / 目标 100 万面</option>
                  </select>
                </label>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={aiViews} disabled={!imageEditing || loading || awaitingReview || refining || submitting}
                    onChange={(event) => (turbo ? setEnableTurboAiViews : setEnableMultiview)(event.target.checked)} className="accent-gold" />
                  {agentEngine === "auto" ? "允许按需补图 · 单张实拍可自动对照筛选" : "允许 AI 补全缺失视角"}
                </label>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={aiViews && reviewViews}
                    disabled={!aiViews || loading || awaitingReview || refining || submitting}
                    onChange={(event) => setReviewViews(event.target.checked)} className="accent-gold" />
                  先预览多视角参考图再生成 3D
                </label>
                <p>{!aiViews ? "仅使用上传的参考图。添加同件器物的正侧面实拍，可校验器身厚度。"
                  : agentEngine === 'auto' && !reviewViews
                    ? "单图标准档可在本地比较两份白模，补图无改善就保留单图。多张实拍模式下，AI 补图可能参与建形和贴图。"
                    : "AI 补图可能参与建形和贴图，缺少实拍的部分仍属推断。"}</p>
                {agentEngine === 'auto' && <p>带把手、双耳或垂环时，建议补拍侧面。标准档可自动选择多视角 Turbo。俯视实拍用于核对器口。</p>}
                {turbo ? <p>正面与侧背参考图共同生成白模。启用视觉导演后，白模通过结构检查再贴图。</p> : <label className="flex items-center gap-2">
                  <input type="checkbox" className="accent-gold" checked={flatPrior}
                    disabled={loading || awaitingReview || refining || submitting} onChange={(event) => setFlatPrior(event.target.checked)} />
                  扁平器型（如抱月瓶）
                </label>}
              </div>
            }
          />
          <details className="panel p-4">
            <summary className="cursor-pointer font-medium">导入外部 3D 模型优化</summary>
            <form className="mt-3 space-y-3 text-sm" onSubmit={(event) => {
              event.preventDefault();
              if (loading || awaitingReview || refining || submitting) return;
              const body = new FormData(event.currentTarget);
              const model = body.get("model");
              if (model instanceof File && model.size > 160 * 1024 ** 2) {
                setError("GLB 文件不能超过 160 MiB。");
                return;
              }
              void startTask(() => service.importModel(body));
            }}>
              <label className="block">GLB 模型
                <input className="mt-1 block w-full text-xs" type="file" name="model" accept=".glb,model/gltf-binary" required disabled={loading || refining || submitting} />
              </label>
              <label className="block">配对原图（可选）
                <input className="mt-1 block w-full text-xs" type="file" name="photo" accept="image/*" disabled={loading || refining || submitting} />
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" className="accent-gold" name="shapePrior" value="flat" disabled={loading || refining || submitting} />扁平器型（如抱月瓶）
              </label>
              <button type="submit" className="btn-gold w-full disabled:opacity-45" disabled={loading || refining || submitting}>导入并质检</button>
            </form>
          </details>
          </div>
          <div className="panel relative h-[360px] overflow-hidden sm:h-[480px]">
            {loading ? (
              <div className="flex h-full flex-col items-center justify-center gap-4 p-4 sm:gap-5 sm:p-8">
                <span className="h-10 w-10 animate-spin rounded-full border-2 border-gold/30 border-t-gold" />
                <p role="status">{task?.stage ?? "等待处理"}</p>
                {task?.resolvedEngine === "hunyuan" && /结构推理/.test(task?.stage ?? "") && (
                  <p className="text-xs text-ink-soft">
                    扩散去噪中，通常 30–60 秒；这一步进度条不会动。
                  </p>
                )}
                <progress
                  aria-label="重建进度"
                  max={100}
                  value={preparingModel ? undefined : (task?.progress ?? 0)}
                  className="w-full accent-gold"
                />
                <span>
                  {preparingModel
                    ? "模型加载中，通常十几秒，首次会更久"
                    : `${task?.progress ?? 0}%`}
                </span>
                <button
                  className="btn-ghost"
                  onClick={() =>
                    request("/task/" + task?.taskId, {
                      method: "DELETE",
                    }).catch((e) => setError(e.message))
                  }
                >
                  取消任务
                </button>
              </div>
            ) : awaitingReview ? (
              <div className="flex h-full flex-col items-center justify-center gap-4 p-6 text-center">
                <h2 className="font-display text-xl">核对多视角参考图</h2>
                <p className="text-sm text-ink-soft">可在下方重画单张 AI 参考图。确认后开始三维生成。</p>
                <button type="button" className="btn-gold" disabled={submitting || viewBusy}
                  onClick={() => void updateViews((id) => service.confirmViews(id))}>确认参考图并生成 3D</button>
                <button type="button" className="btn-ghost" disabled={submitting}
                  onClick={() => task && void cancelTask(task.taskId)}>取消任务</button>
              </div>
            ) : shown ? (
              <>
                <PorcelainViewer
                  photoTexture={!!shown.porcelain.textureProjection}
                  frontAccurate={!!shown.porcelain.textureProjection?.geometry}
                  modelUrl={viewerModelUrl ?? undefined}
                  shape={shown.porcelain.shape}
                  glaze={shown.porcelain.glaze}
                  parts={shown.porcelain.parts}
                  showControls
                />
              </>
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-ink-soft">
                上传照片后，三维模型将在此显示。
              </div>
            )}
          </div>
        </div>
      )}
      {user && (
        <details className="panel mt-5 p-4 text-sm" open={history.length > 0}>
          <summary className="cursor-pointer">三维重建记录{history.length > 0 && `（${history.length}）`}</summary>
          {!historyData && <p className="mt-3 text-ink-soft" role="status">正在读取重建记录…</p>}
          {historyData?.error && <p className="mt-3 text-red-700" role="alert">{historyData.error}</p>}
          {historyData && !historyData.error && history.length === 0 && <p className="mt-3 text-ink-soft">当前账号还没有已完成的重建记录。</p>}
          <ul className="mt-3 grid max-h-64 gap-2 overflow-y-auto sm:grid-cols-2 lg:grid-cols-3">
            {history.map((item) => (
              <li key={item.taskId}>
                <button type="button" disabled={!!loading || awaitingReview || refining || submitting} aria-pressed={item.taskId === currentId}
                  onClick={() => void openHistory(item)}
                  className="flex w-full cursor-pointer justify-between gap-2 rounded border border-ink/10 px-3 py-2 text-left hover:border-gold/50 focus-visible:outline-2 focus-visible:outline-gold disabled:cursor-default disabled:opacity-45 aria-pressed:border-gold aria-pressed:bg-gold/10">
                  <span>{item.name}{item.currentVersion && ` · ${item.currentVersion}`}</span>
                  <time className="text-xs text-ink-soft">{new Date(item.created * 1000).toLocaleDateString("zh-CN")}</time>
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
      {agentData && agentId && (
        <Fragment key={agentId}>
          <AgentTrace data={agentData} canRegenerate={imageEditing && !!agentData.purifiedImageUrl && (awaitingReview || !!result)}
            busy={submitting || !!viewBusy || !!refining}
            onRegenerate={(angle: ReferenceAngle, guidance: string) => void updateViews((id) => service.regenerateView(id, angle, guidance))} />
          <AgentVersions data={agentData} ready={!loading && !!result}
            selectedVersion={result?.selectedVersion ?? result?.currentVersion}
            switching={submitting || !!refining} onSelectVersion={(version) => void selectVersion(version)}
            visionReady={health?.capabilities?.visionDirector === true}
            onRefine={(instruction, base) => void refine(instruction, base)}
            onCancel={() => { void request("/task/" + agentId, { method: "DELETE" }).catch((e) => setError(e.message)); }} />
        </Fragment>
      )}
      {error && (
        <p role="alert" className="panel mt-5 p-5 text-red-700">
          {error}
        </p>
      )}
      {mouthLabel && shown && !loading && (
        <p className="mt-3 text-sm text-ink-soft">
          器口 · {mouthLabel}
          {mouthProjection?.mouthSource === "user" && "（按所选状态生成）"}
          {mouthProjection?.mouthSource === "photo" && "（根据照片判断）"}
        </p>
      )}
      {shown && !awaitingReview && !loading && (
        <div className="panel mt-6 space-y-4 p-4 sm:p-6">
          <h2 className="font-display text-xl">{shown.porcelain.name}</h2>
          {result?.recognitionWarning ? (
            <p role="status" className="text-sm text-ink-soft">
              云端器型识别未完成。三维模型已生成，可以查看、保存或下载。
            </p>
          ) : (
            <>
              <p>识别器型：{recognition?.category || "未知"}</p>
              {recognition?.period && recognition.period !== "待定" ? (
                <p>
                  推测年代：{recognition.period}
                  {recognition.periodBasis && (
                    <span className="ml-2 text-xs text-ink-soft">
                      依据：{recognition.periodBasis}
                    </span>
                  )}
                </p>
              ) : (
                <p className="text-sm text-ink-soft">
                  推测年代：待定（照片里的器形与釉色不足以判断）
                </p>
              )}
            </>
          )}
          {shown.porcelain.textureProjection?.geometry && (
            <p className="text-sm text-ink-soft">
              正面轮廓和纹饰以照片为依据。想补全侧面、背面和底足细节，可添加同一器物的环绕照片。
            </p>
          )}
          {recognition?.features?.length ? (
            <p className="text-sm text-ink-soft">
              {recognition.features.join(" · ")}
            </p>
          ) : null}
          {shown.porcelain.measured && (
            <div className="rounded border border-gold/30 bg-gold/5 p-3 text-sm">
              <p className="text-gold">
                尺寸测量（通高 {shown.porcelain.measured.heightCm} cm
                {shown.porcelain.measured.heightSource === "estimated"
                  ? "，按器型推测"
                  : " 标定"}
                ）
              </p>
              <p className="mt-1">
                口径 {shown.porcelain.measured.mouthCm} cm · 最大腹径{" "}
                {shown.porcelain.measured.bellyCm} cm · 足径{" "}
                {shown.porcelain.measured.footCm} cm
              </p>
              <p className="mt-1 text-xs text-ink-soft">
                {shown.porcelain.measured.heightSource === "estimated"
                  ? "通高是按器型常见尺寸估的，口径和腹径会跟着等比变化；拿尺量一次通高重新生成，就是实测值。"
                  : "由照片轮廓直接换算，比例未经过模型改写，可用于与馆藏实测尺寸比对。"}
              </p>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3 sm:flex sm:flex-wrap">
            <button
              className="btn-gold"
              disabled={saved}
              onClick={async () => {
                try {
                  await request("/models/" + shown.porcelain.id + "/save", {
                    method: "POST",
                  });
                  setSaved(true);
                } catch (e) {
                  setError((e as Error).message);
                }
              }}
            >
              {saved ? "已保存" : "保存模型"}
            </button>
            <a
              href={shown.modelUrl ?? ""}
              download={shown.porcelain.id + ".glb"}
              className="btn-ghost"
            >
              {result?.shapeInputAngles?.length ? "下载白模 GLB" : "下载完整GLB"}
            </a>
            <Link to="/timeline" className="btn-ghost">
              寻找历史器型
            </Link>
            <Link to="/fingerprint?mine=1" className="btn-ghost">
              以形搜形
            </Link>
            <Link to={`/multiview?from=${shown.porcelain.id}`} className="btn-ghost">
              补拍环绕照片
            </Link>
            <Link to="/ai-explain" className="btn-ghost">
              馆藏 AI 讲解
            </Link>
            {confirmDelete ? (
              <>
                <button
                  type="button"
                  className="btn-ghost border-red-600 text-red-700"
                  onClick={() => void remove()}
                >
                  确认删除
                </button>
                <button
                  type="button"
                  className="btn-ghost"
                  onClick={() => setConfirmDelete(false)}
                >
                  取消
                </button>
              </>
            ) : (
              <button
                type="button"
                className="btn-ghost border-red-600 text-red-700"
                onClick={() => setConfirmDelete(true)}
              >
                删除
              </button>
            )}
          </div>
          {shown.report && (
            <div className="grid gap-4 border-t border-ink/10 pt-4 text-sm sm:grid-cols-4">
              <p>顶点 {shown.report.vertices.toLocaleString()}</p>
              <p>面数 {shown.report.faces.toLocaleString()}</p>
              {!!shown.report.textureDimensions?.length && (
                <p>色彩贴图 {shown.report.textureDimensions.map(([width, height]) => `${width} × ${height}`).join("、")}</p>
              )}
              <p>水密：{shown.report.watertight ? "是" : "否"}</p>
              <p>耗时 {(shown.report.elapsedMs / 1000).toFixed(1)} 秒</p>
              <p className="sm:col-span-4 text-ink-soft">
                表面可观测性估计：可见{" "}
                {Math.round(shown.report.observedRatio * 100)}% · 推断{" "}
                {Math.round(shown.report.inferredRatio * 100)}%
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
