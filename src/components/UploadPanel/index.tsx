import { useEffect, useRef, useState } from "react";
import type { DragEvent, ChangeEvent } from "react";
import { Capacitor } from "@capacitor/core";
import {
  Camera,
  CameraDirection,
  CameraErrorCode,
  MediaTypeSelection,
} from "@capacitor/camera";
import type { MediaResult } from "@capacitor/camera";
import { CaptureAdvice, CaptureOverlay } from "./CaptureGuide";
import { analyzeCapture } from "./captureAnalysis";
import type { CaptureAnalysis } from "./captureAnalysis";
import type { CaptureEvidence, MouthChoice } from "../../types/porcelain";

interface UploadPanelProps {
  onReconstruct: (file: File, mouth: MouthChoice, capture?: CaptureEvidence) => void;
  loading?: boolean;
  initialFile?: File;
  agentOptions?: React.ReactNode;
  multiviewShape?: boolean;
  requiresExtraView?: boolean;
}

export function UploadPanel({
  onReconstruct,
  loading,
  initialFile,
  agentOptions,
  multiviewShape,
  requiresExtraView,
}: UploadPanelProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const cameraRef = useRef<HTMLInputElement>(null);
  const sideInputRef = useRef<HTMLInputElement>(null);
  const sideCameraRef = useRef<HTMLInputElement>(null);
  const inspection = useRef({ front: 0, side: 0 });
  const [file, setFile] = useState<File | null>(null);
  const [mouth, setMouth] = useState<MouthChoice>("auto");
  const [preview, setPreview] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [checking, setChecking] = useState(false);
  const [picking, setPicking] = useState(false);
  const [pickError, setPickError] = useState("");
  const [analysis, setAnalysis] = useState<CaptureAnalysis | null>(null);
  const [sideAnalysis, setSideAnalysis] = useState<CaptureAnalysis | null>(null);
  const [sideImage, setSideImage] = useState<File | null>(null);
  const [additionalViews, setAdditionalViews] = useState<NonNullable<CaptureEvidence["additionalViews"]>>({});
  const [sidePreview, setSidePreview] = useState<string | null>(null);
  const [sideChecking, setSideChecking] = useState(false);
  const [showOverlay, setShowOverlay] = useState(true);
  const roughRatio = analysis?.bodyRatio && sideAnalysis?.bodyRatio
    ? Math.min(1.15, Math.max(.22, sideAnalysis.bodyRatio / analysis.bodyRatio)) : undefined;
  const checks = analysis?.checks ?? [];
  const sideMissing = requiresExtraView && !sideImage && !additionalViews.left && !additionalViews.back;

  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  useEffect(() => () => { if (sidePreview) URL.revokeObjectURL(sidePreview); }, [sidePreview]);

  const acceptFile = (f: File | undefined, target: "front" | "side" = "front") => {
    if (loading || !f || !f.type.startsWith("image/")) return;
    const request = ++inspection.current[target];
    const isSide = target === "side";
    const setResult = isSide ? setSideAnalysis : setAnalysis;
    const setPending = isSide ? setSideChecking : setChecking;
    setPickError("");
    if (isSide) {
      setSideImage(f);
      setSidePreview(URL.createObjectURL(f));
    } else {
      setFile(f);
      setPreview(URL.createObjectURL(f));
    }
    setResult(null);
    setPending(true);
    void analyzeCapture(f).then(result => {
      if (inspection.current[target] === request) setResult(result);
    }).catch(() => {
      if (inspection.current[target] === request) setPickError("无法自动检查照片，可换一张清晰的照片。");
    }).finally(() => {
      if (inspection.current[target] === request) setPending(false);
    });
  };

  useEffect(() => {
    if (initialFile) acceptFile(initialFile);
  }, [initialFile]);

  const clearSide = () => {
    inspection.current.side++;
    setSideImage(null); setSidePreview(null); setSideAnalysis(null); setSideChecking(false);
  };

  async function mediaResultToFile(result: MediaResult, prefix: string) {
    const source =
      result.webPath ??
      (result.uri ? Capacitor.convertFileSrc(result.uri) : undefined);
    if (!source) throw new Error("没有读取到照片，请重试。");
    const response = await fetch(source);
    if (!response.ok) throw new Error("照片读取失败，请重试。");
    const blob = await response.blob();
    const format = result.metadata?.format?.replace("jpeg", "jpg") || "jpg";
    return new File([blob], `${prefix}-${Date.now()}.${format}`, {
      type: blob.type || `image/${format === "jpg" ? "jpeg" : format}`,
    });
  }

  function isCancelled(error: unknown) {
    const code = (error as { code?: string })?.code;
    return (
      code === CameraErrorCode.TakePhotoCancelled ||
      code === CameraErrorCode.ChooseMediaCancelled
    );
  }

  async function takePhoto(target: "front" | "side" = "front") {
    if (!Capacitor.isNativePlatform()) {
      (target === "front" ? cameraRef : sideCameraRef).current?.click();
      return;
    }
    setPicking(true);
    setPickError("");
    try {
      const photo = await Camera.takePhoto({
        cameraDirection: CameraDirection.Rear,
        quality: 92,
        targetWidth: 2048,
        targetHeight: 2048,
        correctOrientation: true,
        saveToGallery: false,
        editable: "no",
        includeMetadata: true,
      });
      acceptFile(await mediaResultToFile(photo, "camera"), target);
    } catch (error) {
      if (!isCancelled(error))
        setPickError(
          (error as Error).message || "无法打开相机，请检查相机权限。",
        );
    } finally {
      setPicking(false);
    }
  }

  async function choosePhoto(target: "front" | "side" = "front") {
    if (!Capacitor.isNativePlatform()) {
      (target === "front" ? inputRef : sideInputRef).current?.click();
      return;
    }
    setPicking(true);
    setPickError("");
    try {
      const gallery = await Camera.chooseFromGallery({
        mediaType: MediaTypeSelection.Photo,
        allowMultipleSelection: false,
        quality: 92,
        targetWidth: 2048,
        targetHeight: 2048,
        correctOrientation: true,
        includeMetadata: true,
      });
      const selected = gallery.results[0];
      if (selected) acceptFile(await mediaResultToFile(selected, "gallery"), target);
    } catch (error) {
      if (!isCancelled(error))
        setPickError(
          (error as Error).message || "无法读取相册，请检查照片权限。",
        );
    } finally {
      setPicking(false);
    }
  }

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    acceptFile(e.dataTransfer.files?.[0]);
  };

  const onPick = (e: ChangeEvent<HTMLInputElement>, target: "front" | "side" = "front") => {
    acceptFile(e.target.files?.[0], target);
    e.target.value = "";
  };

  return (
    <div className="panel flex flex-col gap-4 p-4 sm:gap-5 sm:p-6">
      <div>
        <span className="eyebrow">拍摄 / 选择瓷器图片</span>
        <p className="mt-2 text-sm leading-relaxed text-ink-soft">
          正面拍摄，完整保留器口与器足；避免强反光和杂乱背景。
        </p>
      </div>

      {agentOptions}

      <div
        role="button"
        tabIndex={0}
        aria-label="选择正面照片"
        onClick={() => !loading && void choosePhoto()}
        onKeyDown={event => {
          if (!loading && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); void choosePhoto(); }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={
          "flex min-h-[180px] cursor-pointer flex-col items-center justify-center gap-3 rounded-lg border border-dashed p-3 text-center transition-colors sm:min-h-[240px] sm:p-4 " +
          (dragging
            ? "border-gold bg-gold/5"
            : "border-ink/25 hover:border-gold/60")
        }
      >
        {preview ? (
          <div className="relative inline-block max-w-full">
            <img src={preview} alt="预览" className="block max-h-44 max-w-full sm:max-h-56" />
            {showOverlay && analysis && <CaptureOverlay analysis={analysis} />}
          </div>
        ) : (
          <>
            <span className="text-3xl text-gold">＋</span>
            <span className="text-sm text-ink-soft">
              拖入图片，或使用下方按钮
            </span>
          </>
        )}
      </div>

      <input
        ref={inputRef}
        type="file"
        accept="image/*"
        hidden
        onChange={event => onPick(event)}
      />
      <input
        ref={cameraRef}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={event => onPick(event)}
      />

      <div className="grid grid-cols-2 gap-3">
        <button
          type="button"
          className="btn-gold"
          disabled={picking || loading}
          onClick={() => void takePhoto()}
        >
          {picking ? "请稍候…" : "手机拍照"}
        </button>
        <button
          type="button"
          className="btn-ghost"
          disabled={picking || loading}
          onClick={() => void choosePhoto()}
        >
          从相册选择
        </button>
      </div>

      {pickError && (
        <p role="alert" className="text-xs leading-5 text-red-700">
          {pickError}
        </p>
      )}

      {(checking || checks.length > 0) && (
        <div
          className="space-y-2 border-t border-ink/10 pt-4"
          aria-live="polite"
        >
          <p className="text-xs text-ink-soft">
            {checking ? "正在检查照片…" : "拍摄质量检查"}
          </p>
          {!checking &&
            checks.map((check) => (
              <div
                key={check.label}
                className="flex items-center justify-between gap-3 text-xs"
              >
                <span>
                  {check.passed ? "✓" : "!"} {check.label}
                </span>
                <span
                  className={
                    check.passed ? "text-emerald-700" : "text-amber-700"
                  }
                >
                  {check.detail}
                </span>
              </div>
            ))}
        </div>
      )}

      {analysis && (
        <>
          <label className="flex items-center gap-2 text-xs text-ink-soft">
            <input type="checkbox" checked={showOverlay} onChange={event => setShowOverlay(event.target.checked)} className="accent-gold" />
            显示拍摄诊断标注
          </label>
          <CaptureAdvice analysis={analysis} agentic disabled={loading || picking} onReplace={() => void choosePhoto()} />
          {(analysis.risks.includes("side-shadow") || analysis.risks.includes("plain-glaze")) && (
            <p className="rounded border border-gold/25 bg-gold/5 p-2 text-xs leading-5 text-ink-soft">
              {analysis.risks.includes("plain-glaze") ? "疑似单色低纹理釉面。" : ""}
              {analysis.risks.includes("side-shadow") ? "照片有明显明暗落差，建议用柔和光线并让镜头与器腹齐平。" : ""}

            </p>
          )}
        </>
      )}

      {file && (
        <details className="rounded-lg border border-gold/30 bg-gold/5 p-3 text-xs" open={multiviewShape || undefined}>
          <summary className="cursor-pointer font-medium">
            {multiviewShape ? "补充多视角实拍" : "补充多视角实拍（可选）"}
          </summary>
          <p className="mt-2 leading-5 text-ink-soft">
            {requiresExtraView && "请补一张右侧、左侧或背面照片用于多视角出模。"}
            侧面拍摄时与器腹齐平。俯拍时请拍清完整口沿。
          </p>
          <input type="file" accept="image/*" ref={sideInputRef} hidden onChange={event => onPick(event, "side")} />
          <input type="file" accept="image/*" capture="environment" ref={sideCameraRef} hidden onChange={event => onPick(event, "side")} />
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="button" className="btn-ghost !min-h-8 !px-2 !py-1 text-xs" disabled={loading || picking} onClick={() => void takePhoto("side")}>拍右侧</button>
            <button type="button" className="btn-ghost !min-h-8 !px-2 !py-1 text-xs" disabled={loading || picking}
              onClick={() => void choosePhoto("side")}>选择右侧 90° 实拍</button>
            {sideImage && <button type="button" className="text-gold underline" disabled={loading} onClick={clearSide}>清空右侧图</button>}
          </div>
          {sidePreview && <div className="relative mt-3 inline-block max-w-full">
            <img src={sidePreview} alt="侧面预览" className="block max-h-36 max-w-full rounded" />
            {showOverlay && sideAnalysis && <CaptureOverlay analysis={sideAnalysis} />}
          </div>}
          {sideImage && <div className="mt-2 space-y-2 leading-5 text-ink-soft" aria-live="polite">
            {sideChecking ? <p>正在检查侧面照片…</p> : sideAnalysis && <p>侧面体检 · {sideAnalysis.checks.find(check => check.label === "器型完整")?.detail}</p>}
            {roughRatio !== undefined && <p>照片预估腹部厚宽比 {roughRatio.toFixed(2)}，提交后复核。</p>}
          </div>}
          <div className="mt-3 grid gap-2 border-t border-gold/25 pt-3 sm:grid-cols-3">
            {([["left", "左侧 90° 实拍"], ["back", "背面 180° 实拍"], ["top", "俯视实拍"]] as const).map(([angle, label]) => (
              <div key={angle}>
                <label className="block">{label}
                  <input type="file" accept="image/*" disabled={loading}
                    className="mt-1 block w-full"
                    onChange={event => {
                      const photo = event.target.files?.[0];
                      if (photo) setAdditionalViews(previous => ({ ...previous, [angle]: photo }));
                      event.currentTarget.value = "";
                    }} />
                </label>
                {additionalViews[angle] && <div className="mt-1 flex flex-wrap items-center gap-2">
                  <span className="break-all">{additionalViews[angle]?.name}</span>
                  <button type="button" disabled={loading} className="text-gold underline"
                    onClick={() => setAdditionalViews(previous => ({ ...previous, [angle]: undefined }))}>清空{label}</button>
                </div>}
              </div>
            ))}
          </div>
        </details>
      )}

      {file && (
        <label className="flex items-center gap-2 text-xs text-ink-soft">
          器口
          <select
            className="min-w-0 flex-1 rounded border border-ink/20 bg-transparent px-2 py-2 text-ink"
            value={mouth}
            disabled={loading}
            onChange={(event) => setMouth(event.target.value as MouthChoice)}
          >
            <option value="auto">自动判断</option>
            <option value="open">敞口</option>
            <option value="covered">有盖／封闭</option>
          </select>
        </label>
      )}
      <button
        type="button"
        className="btn-gold disabled:cursor-not-allowed disabled:opacity-50"
        disabled={!file || loading || checking || sideChecking || sideMissing}
        onClick={() =>
          file &&
          onReconstruct(
            file,
            mouth,
            {
              risks: analysis?.risks ?? [],
              rightImage: sideImage ?? undefined,
              additionalViews,
              depthHint: roughRatio,
            },
          )
        }
      >
        {loading ? "正在复原…" : multiviewShape ? "开始多视角重建" : "开始三维复原"}
      </button>
    </div>
  );
}

export default UploadPanel;
