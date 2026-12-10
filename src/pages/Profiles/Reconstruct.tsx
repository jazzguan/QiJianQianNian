import { useEffect, useRef, useState } from "react";
import type { DragEvent, FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { createProfile, getProfile } from "../../api/profiles";
import type { CatalogueItem, ProfileResult } from "../../api/profiles";
import PorcelainViewer from "../../components/PorcelainViewer";
import Multiview from "../Multiview";
import Reconstruction from "../Reconstruction";
import {
  DiagramLinks,
  LoadMessage,
  MeasurementList,
  ProfilePage,
  ProfilePlot,
  ResultLinks,
  useLatestProfile,
} from "./shared";

const evidenceLabels = {
  photo: "正面实拍",
  prior: "对称补全",
  unobserved: "推测区域",
} as const;

const quickSamples = [
  { id: "cma-140168", label: "明代云肩梅瓶" },
  { id: "cma-76524", label: "明代白釉暗花罐" },
  { id: "cma-94820", label: "唐代黑釉罐" },
];

const porcelainGlaze = {
  color: "#f5f2eb",
  roughness: 0.24,
  metalness: 0.02,
  clearcoat: 0.85,
  decoration: "plain" as const,
  bumpScale: 0.03,
};

function ModelPanel({ result }: { result: ProfileResult }) {
  const [showEvidence, setShowEvidence] = useState(false);
  const { profile, modelUrl, evidenceUrl } = result;
  const h = profile.measurements.height.value ?? 1;
  const modelScale = profile.unit === "mm" ? 30_000 / h : 30;
  const shape = profile.outerProfile.map((sample): [number, number] => [
    (sample.r / h) * 30,
    (sample.y / h) * 30,
  ]);
  return (
    <div className="profile-card profile-preview">
      <div className="profile-section-heading">
        <h2>三维模型预览</h2>
        <button
          type="button"
          className="profile-toggle"
          aria-pressed={showEvidence}
          onClick={() => setShowEvidence((value) => !value)}
        >
          {showEvidence ? "查看瓷釉纹饰" : "查看生成依据"}
        </button>
      </div>
      <PorcelainViewer
        modelUrl={modelUrl}
        modelScale={modelScale}
        photoTexture
        frontAccurate
        glaze={porcelainGlaze}
        heatmapUrl={evidenceUrl}
        showHeatmap={showEvidence}
        shape={shape}
        showControls
        className="profile-viewer"
      />
      {showEvidence && profile.evidenceCoverage && (
        <>
          <div className="profile-evidence-bar" aria-hidden="true">
            {Object.entries(profile.evidenceCoverage).map(([name, amount]) => (
              <i
                key={name}
                className={name}
                style={{ width: `${100 * amount}%` }}
              />
            ))}
          </div>
          <div className="profile-evidence-legend">
            {Object.entries(profile.evidenceCoverage).map(([name, amount]) => (
              <span key={name}>
                <i className={name} />
                {evidenceLabels[name as keyof typeof evidenceLabels]}{" "}
                {Math.round(amount * 100)}%
              </span>
            ))}
          </div>
          <p className="profile-help">
            绿色为照片直接可见区域，蓝色为按旋转对称补全的侧背面，橙色为单图无法直接观测的内腔或配件区域。
          </p>
        </>
      )}
    </div>
  );
}

export default function ShapeReconstruction() {
  const { latest, setLatest } = useLatestProfile();
  const [query] = useSearchParams();
  const reviewId = query.get("artifact");
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [pageResult, setResult] = useState<ProfileResult | null>(null);
  const result = pageResult ?? latest;
  const [mode, setMode] = useState<"profile" | "ai3d" | "orbital">("profile");
  const [front, setFront] = useState<File | null>(null);
  const [frontPreview, setFrontPreview] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [side, setSide] = useState<File | null>(null);
  const [scaleKind, setScaleKind] = useState("height");
  const [scale, setScale] = useState("");
  const [mouth, setMouth] = useState("auto");
  const [mark, setMark] = useState(false);
  const [rim, setRim] = useState(0);
  const [foot, setFoot] = useState(100);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [referenceItem, setReferenceItem] = useState<CatalogueItem>();

  useEffect(() => {
    if (!front) {
      setFrontPreview(null);
      return;
    }
    const url = URL.createObjectURL(front);
    setFrontPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [front]);

  async function runReconstruct(
    frontFile: File,
    options?: {
      sideFile?: File | null;
      scaleVal?: string;
      scaleType?: string;
      mouthChoice?: string;
      itemRef?: CatalogueItem;
    },
  ) {
    setBusy(true);
    setError("");
    try {
      const data = new FormData();
      data.set("front", frontFile);
      const sideFile = options?.sideFile !== undefined ? options.sideFile : side;
      const scaleVal = options?.scaleVal !== undefined ? options.scaleVal : scale;
      const scaleType = options?.scaleType ?? scaleKind;
      const mouthChoice = options?.mouthChoice ?? mouth;
      if (sideFile) data.set("side", sideFile);
      if (scaleVal) data.set("scale_mm", scaleVal);
      data.set("scale_kind", scaleType);
      data.set("mouth", mouthChoice);
      if (mark && !options?.itemRef) {
        data.set("rim", String(rim / 100));
        data.set("foot", String(foot / 100));
      }
      const next = await createProfile(data);
      const itemRef = options?.itemRef ?? referenceItem;
      if (itemRef) {
        next.item = itemRef;
        next.profile.artifactId = itemRef.id;
        next.profile.sourceImage = itemRef.imageUrl;
      }
      setResult(next);
      setLatest(next);
      if (!mark) {
        setRim(
          Math.round(
            (next.profile.perspectiveCorrection?.rimFraction ?? 0) * 100,
          ),
        );
        setFoot(
          Math.round(
            (next.profile.perspectiveCorrection?.footFraction ?? 1) * 100,
          ),
        );
      }
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!front || busy) return;
    await runReconstruct(front);
  }

  function pickFile(file: File | undefined) {
    if (!file || !file.type.startsWith("image/")) return;
    setFront(file);
    setReferenceItem(undefined);
    setMark(false);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    pickFile(event.dataTransfer.files?.[0]);
  }

  async function tryQuickSample(artifactId: string) {
    setBusy(true);
    setError("");
    try {
      const detail = await getProfile(artifactId);
      if (!detail.item?.imageUrl) throw new Error("暂未找到该馆藏照片");
      const response = await fetch(detail.item.imageUrl);
      if (!response.ok) throw new Error("馆藏照片加载失败");
      const blob = await response.blob();
      const file = new File([blob], `${detail.item.id}.jpg`, {
        type: blob.type || "image/jpeg",
      });
      const heightMm =
        detail.profile.unit === "mm" && detail.profile.measurements.height.value
          ? String(detail.profile.measurements.height.value)
          : "";
      setFront(file);
      setSide(null);
      setReferenceItem(detail.item);
      setScaleKind("height");
      setScale(heightMm);
      setMark(false);
      await runReconstruct(file, {
        sideFile: null,
        scaleVal: heightMm,
        scaleType: "height",
        mouthChoice: "auto",
        itemRef: detail.item,
      });
    } catch (cause) {
      setError((cause as Error).message);
      setBusy(false);
    }
  }

  useEffect(() => {
    if (reviewId) {
      void tryQuickSample(reviewId);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reviewId]);

  return (
    <ProfilePage
      title="三维重建"
      description="上传一张正侧视瓷器照片，自动还原瓷釉三维模型、器身尺寸与标准考古剖面线图。"
    >
      <div className="profile-tabs" aria-label="重建模式">
        <button
          type="button"
          aria-pressed={mode === "profile"}
          onClick={() => setMode("profile")}
        >
          旋转体剖面重建（推荐）
        </button>
        <button
          type="button"
          aria-pressed={mode === "ai3d"}
          onClick={() => setMode("ai3d")}
        >
          AI 3D 模型生成
        </button>
        <button
          type="button"
          aria-pressed={mode === "orbital"}
          onClick={() => setMode("orbital")}
        >
          多角度环绕建档
        </button>
      </div>
      {mode === "orbital" ? (
        <Multiview />
      ) : mode === "ai3d" ? (
        <Reconstruction embedded />
      ) : (
        <>
          <div className="profile-layout two">
            <form className="profile-card profile-form" onSubmit={submit}>
              <div className="profile-section-heading">
                <h2>选择照片</h2>
                <span>推荐平视正拍 · 保留口足</span>
              </div>

              <div className="profile-quick-samples">
                <span className="profile-help">一键试用馆藏：</span>
                {quickSamples.map((sample) => (
                  <button
                    key={sample.id}
                    type="button"
                    disabled={busy}
                    onClick={() => void tryQuickSample(sample.id)}
                  >
                    {sample.label}
                  </button>
                ))}
              </div>

              <div
                role="button"
                tabIndex={0}
                aria-label="点击或拖入瓷器正面照片"
                className={`profile-dropzone ${dragging ? "dragging" : ""}`}
                onClick={() => !busy && fileInputRef.current?.click()}
                onKeyDown={(event) => {
                  if (!busy && (event.key === "Enter" || event.key === " ")) {
                    event.preventDefault();
                    fileInputRef.current?.click();
                  }
                }}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={handleDrop}
              >
                {frontPreview ? (
                  <div className="profile-dropzone-preview">
                    <img src={frontPreview} alt="待重建瓷器预览" />
                    <div>
                      <strong>
                        {referenceItem ? referenceItem.name : front?.name}
                      </strong>
                      <span>点击或拖入新图片可替换</span>
                    </div>
                  </div>
                ) : (
                  <div className="profile-dropzone-empty">
                    <strong>点击上传或拖入瓷器照片</strong>
                    <span>支持 JPG / PNG / WebP，建议纯色背景、平视正拍</span>
                  </div>
                )}
              </div>
              <input
                ref={fileInputRef}
                type="file"
                hidden
                accept="image/jpeg,image/png,image/webp"
                onChange={(event) => pickFile(event.target.files?.[0])}
              />

              <details className="profile-advanced">
                <summary>进阶选项（尺寸定标 / 侧面照 / 边界微调）</summary>
                <div className="profile-advanced-body">
                  <div className="profile-form-columns">
                    <label>
                      定标依据
                      <select
                        value={scaleKind}
                        onChange={(event) => setScaleKind(event.target.value)}
                      >
                        <option value="height">已知通高</option>
                        <option value="rim">已知外口径</option>
                      </select>
                    </label>
                    <label>
                      真实尺寸（mm，可选）
                      <input
                        type="number"
                        min="2"
                        max="5000"
                        step="0.1"
                        inputMode="decimal"
                        placeholder="留空则按比例测算"
                        value={scale}
                        onChange={(event) => setScale(event.target.value)}
                      />
                    </label>
                  </div>
                  <label>
                    器口形态
                    <select
                      value={mouth}
                      onChange={(event) => setMouth(event.target.value)}
                    >
                      <option value="auto">自动判断</option>
                      <option value="open">敞口容器</option>
                      <option value="covered">有盖或封闭</option>
                    </select>
                  </label>
                  <label>
                    90° 侧面照片（扁壶或异形器可选补充）
                    <input
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      onChange={(event) =>
                        setSide(event.target.files?.[0] ?? null)
                      }
                    />
                  </label>
                  {result?.profile.correctedPreview && front && (
                    <label className="profile-check">
                      <input
                        type="checkbox"
                        checked={mark}
                        onChange={(event) => setMark(event.target.checked)}
                      />
                      手动微调口沿与底足上下边界
                    </label>
                  )}
                  {mark && (
                    <div className="profile-form-columns">
                      <label>
                        口沿位置 {rim}%
                        <input
                          type="range"
                          min="0"
                          max="45"
                          value={rim}
                          onChange={(e) => setRim(Number(e.target.value))}
                        />
                      </label>
                      <label>
                        足底位置 {foot}%
                        <input
                          type="range"
                          min="55"
                          max="100"
                          value={foot}
                          onChange={(e) => setFoot(Number(e.target.value))}
                        />
                      </label>
                    </div>
                  )}
                </div>
              </details>

              <div className="profile-actions">
                <button
                  type="submit"
                  className="primary"
                  disabled={!front || busy}
                >
                  {busy ? "正在重建…" : "开始三维重建"}
                </button>
              </div>
            </form>
            {result?.modelUrl ? (
              <ModelPanel key={result.modelUrl.slice(-40)} result={result} />
            ) : (
              <section className="profile-card profile-photo-panel">
                <h2>{result?.item?.name ?? "拍摄参考"}</h2>
                <img
                  src={result?.item?.imageUrl ?? "/media/cma-140168.jpg"}
                  alt={result?.item?.name ?? "馆藏青花梅瓶正侧视照片"}
                />
                <p>
                  {result?.item
                    ? "已载入馆藏照片轮廓，下方可查看尺寸与剖面线图。"
                    : "点左侧「一键试用馆藏」或上传照片，几秒内即可生成带瓷釉高光的 3D 模型。"}
                </p>
              </section>
            )}
          </div>
          {error && <LoadMessage error={error} />}
          {result && (
            <>
              <div className="profile-layout two">
                <section className="profile-card">
                  <h2>考古剖面线图</h2>
                  <ProfilePlot
                    traces={[
                      {
                        name: "正面外剖面",
                        points: result.profile.outerProfile,
                      },
                      ...(result.profile.sideProfile
                        ? [
                            {
                              name: "侧面外剖面",
                              points: result.profile.sideProfile,
                            },
                          ]
                        : []),
                      ...(result.profile.innerProfile.length
                        ? [
                            {
                              name: "内壁估算",
                              points: result.profile.innerProfile,
                              inner: true,
                            },
                          ]
                        : []),
                    ]}
                    physical={result.profile.unit === "mm"}
                  />
                  <DiagramLinks result={result} />
                </section>
                <section className="profile-card">
                  <h2>器身尺寸与比例</h2>
                  <MeasurementList profile={result.profile} />
                </section>
              </div>
              <div className="profile-layout two">
                <section className="profile-card">
                  <div className="profile-section-heading">
                    <h2>馆藏相似器型</h2>
                    <Link to="/shape-space">在器型图谱查看</Link>
                  </div>
                  <ResultLinks items={result.search.matches} />
                </section>
                {result.profile.views && (
                  <section className="profile-card">
                    <details>
                      <summary>查看输入原图与扶正裁切过程</summary>
                      <div className="profile-photos" style={{ marginTop: 12 }}>
                        {result.profile.views.map((view) => (
                          <figure key={view.role}>
                            <img src={view.dataUrl} alt={view.name} />
                            <figcaption>
                              {view.role === "front" ? "输入正面" : "输入侧面"} ·{" "}
                              {view.name}
                            </figcaption>
                          </figure>
                        ))}
                        {result.profile.correctedPreview && (
                          <figure>
                            <img
                              src={result.profile.correctedPreview}
                              alt="扶正裁切后的器身照片"
                            />
                            <figcaption>扶正并截除椭圆假顶后的参考图</figcaption>
                          </figure>
                        )}
                      </div>
                      {result.profile.perspectiveCorrection && (
                        <p className="profile-help">
                          自动扶正{" "}
                          {result.profile.perspectiveCorrection.axisTiltDeg.toFixed(
                            1,
                          )}
                          °。
                          {result.profile.perspectiveCorrection.corrected
                            ? `检测到微俯拍 ${result.profile.perspectiveCorrection.estimatedPitchDeg?.toFixed(1)}° 并已校正。`
                            : "按正视水平角度提取。"}
                        </p>
                      )}
                    </details>
                  </section>
                )}
              </div>
            </>
          )}
        </>
      )}
    </ProfilePage>
  );
}
