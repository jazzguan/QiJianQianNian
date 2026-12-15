import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { PorcelainViewer } from "../../components/PorcelainViewer";
import { UploadPanel } from "../../components/UploadPanel";
import type { ReconstructMode } from "../../components/UploadPanel";
import {
  asCurrent,
  PorcelainReconstructionService as service,
} from "../../services/PorcelainReconstructionService";
import { usePorcelainModel } from "../../stores/PorcelainModelManager";
import { useAuth } from "../../stores/Platform";
import { backendEndpoint, request } from "../../api/client";
import type { ModelInfo, MouthChoice, ReconstructTask } from "../../types/porcelain";

const GLB_MAX_BYTES = 64 * 1024 * 1024;

interface ModelPreloadStatus {
  status: "idle" | "loading" | "ready" | "error";
  stage: string;
  progress: number;
  error?: string | null;
  device: string;
}

export default function Reconstruction() {
  const { user } = useAuth(),
    { current, setCurrent, clearCurrent } = usePorcelainModel();
  const [task, setTask] = useState<ReconstructTask | null>(null),
    [result, setResult] = useState<ModelInfo | null>(null),
    [error, setError] = useState(""),
    [heatmap, setHeatmap] = useState(false),
    [confirmDelete, setConfirmDelete] = useState(false),
    [presetItems, setPresetItems] = useState<{ taskId: string; name: string }[]>([]),
    [glbAction, setGlbAction] = useState<"import" | "restore" | null>(null),
    [starting, setStarting] = useState(false),
    [updatingModel, setUpdatingModel] = useState(false),
    [mode, setMode] = useState<ReconstructMode>("auto"),
    [hunyuanAvailable, setHunyuanAvailable] = useState(true),
    [preload, setPreload] = useState<ModelPreloadStatus | null>(null);
  const active = useRef(true);
  const glbInput = useRef<HTMLInputElement>(null);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function pollModelStatus() {
      try {
        const response = await fetch(backendEndpoint("/health"));
        const health = await response.json();
        const state = health.triposrModel as ModelPreloadStatus | undefined;
        const engines = health.singleImageEngines as
          | { name: string; available: boolean }[]
          | undefined;
        const hunyuan = engines?.find((item) => item.name === "hunyuan");
        if (!stopped && hunyuan) setHunyuanAvailable(hunyuan.available);
        if (!stopped && state) {
          setPreload(state);
          // idle 表示引擎还没加载或已被释放，上传后会按需加载，不必再轮询。
          if (
            state.status !== "ready" &&
            state.status !== "error" &&
            state.status !== "idle"
          )
            timer = setTimeout(pollModelStatus, 2000);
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
  const loading = task?.status === "processing";
  const busy = !!loading || starting || !!glbAction || updatingModel;
  // 只在"纯加载"阶段用不定进度条；图像分割、结构推理这些阶段照实给百分比。
  const preparingModel =
    !!loading &&
    /导入|读取本地权重|读取权重|构建网络|构建管线|预热|加载模型到/i.test(
      task?.stage ?? "",
    );
  async function watch(id: string) {
    const pending = "qjqn-pending:" + user?.id;
    try {
      while (active.current) {
        const status = await service.getTask(id);
        if (!active.current) return;
        setTask(status);
        if (status.status === "success") {
          const model = await service.getModel(id);
          if (!active.current) return;
          setResult(model);
          setCurrent(asCurrent(model));
          localStorage.removeItem(pending);
          break;
        }
        if (status.status !== "processing") {
          setError(status.error ?? "任务已取消");
          localStorage.removeItem(pending);
          break;
        }
        await new Promise((resolve) => setTimeout(resolve, 1500));
      }
    } catch (e) {
      if (active.current) {
        setError((e as Error).message);
        setTask(null);
      }
    }
  }
  useEffect(() => {
    let alive = true;
    setPresetItems([]);
    if (user)
      service.getGlbPresets()
        .then(({ items }) => { if (alive) setPresetItems(items); })
        .catch((e: Error) => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [user?.id]);
  useEffect(() => {
    if (!user) return;
    const id = localStorage.getItem("qjqn-pending:" + user.id);
    if (id) {
      setTask({ taskId: id, status: "processing" });
      void watch(id);
    }
  }, [user?.id]);
  async function upload(file: File, mouth: MouthChoice) {
    if (busy) return;
    setError("");
    setResult(null);
    setHeatmap(false);
    setConfirmDelete(false);
    setStarting(true);
    try {
      const created = await service.reconstruct(file, mode, mouth);
      localStorage.setItem("qjqn-pending:" + user?.id, created.taskId);
      if (!active.current) return;
      setTask(created);
      setStarting(false);
      await watch(created.taskId);
    } catch (e) {
      if (active.current) {
        setError((e as Error).message);
        setTask(null);
      }
    } finally {
      if (active.current) setStarting(false);
    }
  }

  async function openGlb(fileOrId: File | string) {
    if (busy) return;
    const importing = typeof fileOrId !== "string";
    if (importing && (!/\.glb$/i.test(fileOrId.name) || fileOrId.size > GLB_MAX_BYTES)) {
      setError("请选择不超过 64 MiB 的 .glb 文件。");
      return;
    }
    setError("");
    setGlbAction(importing ? "import" : "restore");
    try {
      const model = importing ? await service.importGlb(fileOrId) : await service.getModel(fileOrId);
      if (!active.current) return;
      setTask(null);
      setHeatmap(false);
      setConfirmDelete(false);
      setResult(model);
      setCurrent(asCurrent(model));
    } catch (e) {
      if (active.current) setError((e as Error).message);
    } finally {
      if (active.current) setGlbAction(null);
    }
  }

  async function save(model: ModelInfo) {
    setError("");
    setUpdatingModel(true);
    const taskId = model.porcelain.id;
    try {
      await request("/models/" + taskId + "/save", { method: "POST" });
      if (!active.current) return;
      const savedModel = { ...model, saved: true };
      setResult(savedModel);
      setCurrent(asCurrent(savedModel));
      if (model.mode === "glb")
        setPresetItems((items) => [{ taskId, name: model.porcelain.name }, ...items.filter((item) => item.taskId !== taskId)]);
    } catch (e) {
      if (active.current) setError((e as Error).message);
    } finally {
      if (active.current) setUpdatingModel(false);
    }
  }

  async function remove(model: ModelInfo) {
    setError("");
    setUpdatingModel(true);
    try {
      const id = model.porcelain.id;
      await service.deleteModel(id);
      if (!active.current) return;
      setPresetItems((items) => items.filter((item) => item.taskId !== id));
      setResult(null);
      setTask(null);
      clearCurrent();
      setConfirmDelete(false);
    } catch (e) {
      if (active.current) setError((e as Error).message);
    } finally {
      if (active.current) setUpdatingModel(false);
    }
  }
  const shown: ModelInfo | null =
    result ??
    (current?.porcelain
      ? {
          porcelain: current.porcelain,
          modelUrl: current.modelUrl,
          previewUrl: current.previewUrl,
          mode: current.mode,
          saved: current.saved,
          engine: current.engine,
          heatmapUrl: current.heatmapUrl,
          report: current.report,
          note: "",
        }
      : null);
  const shownResult = result ?? (shown?.mode === "glb" ? shown : null);
  const imported = shown?.mode === "glb";
  const viewerModelUrl = shown?.modelUrl ?? shown?.previewUrl;
  const mouthProjection = shown?.porcelain.textureProjection;
  const mouthLabel = mouthProjection?.mouthSource && {
    open: "敞口",
    covered: "有盖／封闭",
    unknown: "待确认，可选择器口状态后重新复原",
  }[mouthProjection.mouth ?? "unknown"];
  return (
    <div className="page-shell">
      <h1 className="font-display text-3xl">瓷器三维复原</h1>
      <p className="mt-2 text-sm text-ink-soft">
        上传器物照片。快速模式结合原图校正正面轮廓与纹饰，精细模式适合查看更丰富的三维细节。
        想同时比较多个引擎，去{" "}
        <Link to="/engine-compare" className="text-gold underline">多引擎同图对比</Link>。
      </p>
      <p className="mt-1 text-xs text-ink-soft">
        能绕器物拍一圈的话，用{" "}
        <Link to="/multiview" className="text-gold underline">环绕建档</Link>{" "}
        拿真实几何（多点摄影测量，慢一些）。
      </p>
      {preload && (
        <div
          className={
            "mt-5 flex flex-wrap items-center justify-between gap-2 border px-4 py-3 text-sm " +
            (preload.status === "error"
              ? "border-red-300 bg-red-50 text-red-800"
              : preload.status === "ready"
                ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                : "border-gold/30 bg-gold/5 text-ink-soft")
          }
        >
          <span>
            三维引擎：{preload.status === "idle" ? "待命，上传后自动加载" : preload.stage}
          </span>
          <span>
            {preload.status === "ready"
              ? `${preload.device.toUpperCase()} · 可立即重建`
              : preload.status === "error"
                ? (preload.error ?? "加载失败")
                : "网页可正常浏览，模型正在后台准备"}
          </span>
        </div>
      )}
      {!user ? (
        <div className="panel mt-8 p-5">
          <Link className="btn-gold w-full" to="/auth?next=/reconstruction">
            登录后上传照片、导入或保存模型
          </Link>
        </div>
      ) : (
        <div className="mt-6 grid gap-5 sm:mt-8 sm:gap-8 lg:grid-cols-[340px_1fr]">
          <div className="space-y-4">
            <div className="panel space-y-3 p-4 sm:p-6">
              <h2 className="font-display text-lg">GLB 模型</h2>
              <input
                ref={glbInput}
                type="file"
                accept=".glb,model/gltf-binary"
                hidden
                disabled={busy}
                onChange={(event) => {
                  const file = event.currentTarget.files?.[0];
                  event.currentTarget.value = "";
                  if (file) void openGlb(file);
                }}
              />
              <button
                type="button"
                className="btn-ghost w-full"
                disabled={busy}
                onClick={() => glbInput.current?.click()}
              >
                导入 GLB
              </button>
              {presetItems.length > 0 && (
                <label className="block space-y-1 text-xs text-ink-soft">
                  <span>已保存的预设</span>
                  <select
                    className="field w-full"
                    disabled={busy}
                    value={presetItems.some((item) => item.taskId === shown?.porcelain.id) ? shown?.porcelain.id : ""}
                    onChange={(event) => {
                      if (event.target.value) void openGlb(event.target.value);
                    }}
                  >
                    <option value="" disabled>选择预设</option>
                    {presetItems.map((item) => (
                      <option key={item.taskId} value={item.taskId}>{item.name}</option>
                    ))}
                  </select>
                </label>
              )}
              {glbAction && <p role="status" className="text-sm text-ink-soft">
                {glbAction === "import" ? "正在导入 GLB…" : "正在打开预设…"}
              </p>}
            </div>
            <UploadPanel
              loading={!!loading || starting}
              disabled={!!glbAction || updatingModel}
              onReconstruct={upload}
              mode={mode}
              onModeChange={setMode}
              hunyuanAvailable={hunyuanAvailable}
            />
          </div>
          <div className="panel relative h-[360px] overflow-hidden sm:h-[480px]">
            {loading ? (
              <div className="flex h-full flex-col items-center justify-center gap-4 p-4 sm:gap-5 sm:p-8">
                <span className="h-10 w-10 animate-spin rounded-full border-2 border-gold/30 border-t-gold" />
                <p role="status">{task?.stage ?? "等待处理"}</p>
                {mode === "hunyuan" && /结构推理/.test(task?.stage ?? "") && (
                  <p className="text-xs text-ink-soft">
                    正在进行结构推理和高密度采样，耗时随器型和显卡性能变化。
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
            ) : shown ? (
              <>
                <PorcelainViewer
                  key={shown.porcelain.id}
                  textureProjection={shown.porcelain.textureProjection}
                  frontAccurate={!!shown.porcelain.textureProjection?.geometry}
                  modelUrl={viewerModelUrl ?? undefined}
                  modelFit={shown.porcelain.modelFit}
                  heatmapUrl={shown.heatmapUrl ?? undefined}
                  showHeatmap={heatmap && !!shown.heatmapUrl}
                  shape={shown.porcelain.shape}
                  glaze={shown.porcelain.glaze}
                  parts={shown.porcelain.parts}
                  showControls
                />
                {shown.heatmapUrl && <button
                  className="btn-ghost absolute right-2 top-2 !min-h-9 max-w-36 !px-2 !py-1.5 !text-[11px] sm:right-4 sm:top-4 sm:max-w-none sm:!px-3 sm:!text-xs"
                  onClick={() => setHeatmap(!heatmap)}
                >
                  {heatmap ? "显示纹理" : "显示可观测性热力图"}
                </button>}
              </>
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-ink-soft">
                上传照片或导入 GLB 后，三维模型将在此显示。
              </div>
            )}
          </div>
        </div>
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
      {user && shownResult && !loading && (
        <div className="panel mt-6 space-y-4 p-4 sm:p-6">
          <h2 className="font-display text-xl">{shownResult.porcelain.name}</h2>
          {shownResult.porcelain.textureProjection?.textureSize && (
            <p className="text-sm text-ink-soft">
              贴图 {shownResult.porcelain.textureProjection.textureSize.join(" × ")}
            </p>
          )}
          {shownResult.recognition?.category && <p>识别器型：{shownResult.recognition.category}</p>}
          {shownResult.porcelain.textureProjection?.geometry && (
            <p className="text-sm text-ink-soft">
              {mouthProjection?.coverage === "photo-visible-and-estimated"
                ? "照片可见区域使用原纹样，其余区域为纹理推断。可补拍环绕照片记录侧面和背面的真实细节。"
                : "正面轮廓和纹饰以照片为依据。想补全侧面、背面和底足细节，可添加同一器物的环绕照片。"}
            </p>
          )}
          {!!shownResult.recognition?.features.length && <p className="text-sm text-ink-soft">
            {shownResult.recognition.features.join(" · ")}
          </p>}
          <div className="grid grid-cols-2 gap-3 sm:flex sm:flex-wrap">
            <button
              className="btn-gold"
              disabled={busy || shownResult.saved}
              onClick={() => void save(shownResult)}
            >
              {shownResult.saved ? (imported ? "已保存为预设" : "已保存")
                : (imported ? "保存为预设" : "保存模型")}
            </button>
            {shownResult.modelUrl && <a
              href={shownResult.modelUrl}
              download={(imported ? shownResult.porcelain.name : shownResult.porcelain.id) + ".glb"}
              className="btn-ghost"
            >
              下载完整GLB
            </a>}
            {!imported && <Link to="/timeline" className="btn-ghost">
              寻找历史器型
            </Link>}
            {shownResult.porcelain.imageUrl && <Link to={`/multiview?from=${shownResult.porcelain.id}`} className="btn-ghost">
              补拍环绕照片
            </Link>}
            <Link to="/ai-explain" className="btn-ghost">
              馆藏 AI 讲解
            </Link>
            {confirmDelete ? (
              <>
                <button
                  type="button"
                  className="btn-ghost border-red-600 text-red-700"
                  disabled={busy}
                  onClick={() => void remove(shownResult)}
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
                disabled={busy}
                onClick={() => setConfirmDelete(true)}
              >
                删除
              </button>
            )}
          </div>
          {shownResult.report && (
            <div className="grid gap-4 border-t border-ink/10 pt-4 text-sm sm:grid-cols-4">
              <p>顶点 {shownResult.report.vertices.toLocaleString()}</p>
              <p>面数 {shownResult.report.faces.toLocaleString()}</p>
              <p>水密：{shownResult.report.watertight ? "是" : "否"}</p>
              <p>耗时 {(shownResult.report.elapsedMs / 1000).toFixed(1)} 秒</p>
              <p className="sm:col-span-4 text-ink-soft">
                表面可观测性估计：可见{" "}
                {Math.round(shownResult.report.observedRatio * 100)}% · 推断{" "}
                {Math.round(shownResult.report.inferredRatio * 100)}%
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
