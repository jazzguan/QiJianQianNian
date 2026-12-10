import { createContext, useContext, useEffect, useRef, useState } from "react";
import type { PointerEvent, ReactNode } from "react";
import { Link } from "react-router-dom";
import { getProfileCatalogue, searchByOutline } from "../../api/profiles";
import type {
  CatalogueItem,
  Metric,
  Profile,
  ProfileCatalogue,
  ProfilePoint,
  ProfileResult,
  SearchResult,
} from "../../api/profiles";
import "./profiles.css";

export const metrics: Record<Metric, string> = {
  heightBellyRatio: "高腹比",
  mouthBellyRatio: "口腹比",
  footBellyRatio: "足腹比",
  bellyPosition: "最大腹径位置",
};
export const metricKeys = Object.keys(metrics) as Metric[];
const lineColors = ["#267266", "#a95335", "#42638e", "#896738"];

const ProfileContext = createContext<{
  latest: ProfileResult | null;
  setLatest: (value: ProfileResult) => void;
}>({ latest: null, setLatest: () => {} });

function openWorkbench(access: (db: IDBDatabase) => void) {
  try {
    const request = indexedDB.open("qj-profile-workbench", 1);
    request.onupgradeneeded = () =>
      request.result.createObjectStore("profiles");
    request.onsuccess = () => access(request.result);
  } catch {
    // The open workbench can still export the current Profile in private or restricted sessions.
  }
}

export function ProfileProvider({ children }: { children: ReactNode }) {
  const [latest, updateLatest] = useState<ProfileResult | null>(null);
  useEffect(() => {
    openWorkbench((db) => {
      const request = db
        .transaction("profiles")
        .objectStore("profiles")
        .get("latest");
      request.onsuccess = () =>
        updateLatest((current) => current ?? request.result ?? null);
      db.close();
    });
  }, []);

  function setLatest(value: ProfileResult) {
    updateLatest(value);
    openWorkbench((db) => {
      db.transaction("profiles", "readwrite")
        .objectStore("profiles")
        .put(value, "latest");
      db.close();
    });
  }
  return (
    <ProfileContext.Provider value={{ latest, setLatest }}>
      {children}
    </ProfileContext.Provider>
  );
}

export const useLatestProfile = () => useContext(ProfileContext);

export function useProfileData<T>(load: () => Promise<T>, key?: string) {
  const [value, setValue] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const loader = useRef(load);
  loader.current = load;
  useEffect(() => {
    let current = true;
    setValue(null);
    setError("");
    loader
      .current()
      .then((next) => {
        if (current) setValue(next);
      })
      .catch((cause: Error) => {
        if (current) setError(cause.message);
      });
    return () => {
      current = false;
    };
  }, [key, retry]);
  return { value, error, retry: () => setRetry((count) => count + 1) };
}

let catalogueRequest: Promise<ProfileCatalogue> | null = null;
function loadCatalogue() {
  catalogueRequest ??= getProfileCatalogue().catch((cause) => {
    catalogueRequest = null;
    throw cause;
  });
  return catalogueRequest;
}
export const useCatalogue = () => useProfileData(loadCatalogue);

export function ProfilePage({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <div className="profile-page">
      <header className="profile-heading">
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </header>
      {children}
    </div>
  );
}

export function LoadMessage({
  error,
  retry,
}: {
  error?: string;
  retry?: () => void;
}) {
  return error ? (
    <div className="profile-message error" role="alert">
      {error}{" "}
      {retry && (
        <button type="button" onClick={retry}>
          重试
        </button>
      )}
    </div>
  ) : (
    <p className="profile-message" role="status">
      正在加载形制数据…
    </p>
  );
}

export function showMetric(value: number | null | undefined, key?: string) {
  if (value == null) return "—";
  return key === "bellyPosition"
    ? `${(value * 100).toFixed(1)}%`
    : String(Number(value.toFixed(3)));
}

export function ProfilePlot({
  traces,
  physical = false,
  className = "",
  deviationTrace,
}: {
  traces: { name: string; points: ProfilePoint[]; inner?: boolean }[];
  physical?: boolean;
  className?: string;
  deviationTrace?: string;
}) {
  const valid = traces.filter((trace) => trace.points.length > 1);
  if (!valid.length) return null;
  const metres = (points: ProfilePoint[]) =>
    Math.max(...points.map((p) => p.y), 0.0001);
  const baseHeight = Math.max(
    ...valid
      .filter((trace) => !trace.inner)
      .map((trace) => metres(trace.points)),
  );
  const normalized = valid.map((trace) => ({
    ...trace,
    scale: physical
      ? baseHeight
      : trace.inner
        ? baseHeight
        : metres(trace.points),
  }));
  const widest = Math.max(
    0.01,
    ...normalized.flatMap((trace) =>
      trace.points.map((p) => p.r / trace.scale),
    ),
  );
  const scale = Math.min(230, 215 / widest);
  const x = (r: number, direction: number) => 250 + direction * r * scale;
  const y = (h: number) => 256 - h * scale;
  const coords = (trace: (typeof normalized)[number], direction: number) =>
    trace.points.map(
      (point) => `${x(point.r / trace.scale, direction)},${y(point.y / trace.scale)}`,
    );
  const deviation = normalized.find((trace) => trace.name === deviationTrace);
  return (
    <figure className={`profile-plot ${className}`}>
      <svg
        viewBox="0 0 500 280"
        role="img"
        aria-label={physical ? "毫米尺度剖面叠加图" : "统一器高剖面叠加图"}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((step) => (
          <g key={step}>
            <line x1="27" x2="475" y1={y(step)} y2={y(step)} stroke="#e3dfd3" />
            <text x="10" y={y(step) - 3} fill="#6b746c" fontSize="10">
              {physical ? `${Math.round(step * baseHeight)}` : `${step * 100}%`}
            </text>
          </g>
        ))}
        <line
          x1="250"
          x2="250"
          y1="17"
          y2="265"
          stroke="#a8ab9d"
          strokeDasharray="5 5"
        />
        {deviation && deviation !== normalized[0] && [-1, 1].map((direction) => (
          <polygon
            key={direction}
            points={[...coords(normalized[0], direction), ...coords(deviation, direction).reverse()].join(" ")}
            fill="#c45146"
            fillOpacity="0.17"
            fillRule="evenodd"
          />
        ))}
        {normalized.flatMap((trace, index) =>
          (trace.inner ? [1] : [-1, 1]).map((direction) => (
            <polyline
              key={`${index}:${direction}`}
              points={coords(trace, direction).join(" ")}
              fill="none"
              stroke={lineColors[index % lineColors.length]}
              strokeWidth="2.6"
              strokeLinejoin="round"
              strokeDasharray={trace.inner ? "4 5" : undefined}
            />
          )),
        )}
      </svg>
      <figcaption>
        {valid.map((trace, index) => (
          <span key={`${trace.name}-${index}`}>
            <i style={{ background: lineColors[index % lineColors.length] }} />
            {trace.name}
          </span>
        ))}
        {deviation && deviation !== normalized[0] && (
          <span><i style={{ background: "#e9a59e" }} />{deviation.name} 与参考剖面的差异</span>
        )}
      </figcaption>
    </figure>
  );
}

const measurementLabels: Record<string, string> = {
  height: "通高",
  mouthDiameter: "口沿外径",
  maxBellyDiameter: "最大腹宽",
  footDiameter: "器足外径",
  bellyDepthWidthRatio: "腹部厚宽比",
  mouthInnerDiameter: "可见口沿内径",
  capacity: "内腔容量",
  estimatedCapacity: "示意容量",
  shoulderSlope: "肩部斜率",
  ...metrics,
};
const sources: Record<string, string> = {
  front_outline: "正面照片测算",
  catalogue_outline: "馆藏照片测算",
  known_height: "按输入通高定标",
  known_rim: "按输入口径定标",
  scaled_from_rim: "按已知口径换算",
  museum_height_from_dimensions: "馆方记录定标",
  paired_outlines: "正侧双图测算",
  rim_opening_estimate: "口沿透视估计",
  unobserved: "需补充侧面或实测",
  inferred_interior: "按内壁估算",
};
const lengths = new Set([
  "height",
  "mouthDiameter",
  "maxBellyDiameter",
  "footDiameter",
  "mouthInnerDiameter",
]);

export function MeasurementList({ profile }: { profile: Profile }) {
  return (
    <dl className="profile-measurements">
      {Object.entries(measurementLabels).map(([key, label]) => {
        const datum = profile.measurements[key];
        if (!datum) return null;
        let suffix = "";
        if (datum.value != null && lengths.has(key))
          suffix = profile.unit === "mm" ? " mm" : " H";
        if (datum.value != null && key === "estimatedCapacity") suffix = " mL";
        return (
          <div key={key}>
            <dt>{label}</dt>
            <dd>
              {showMetric(datum.value, key)}
              {suffix}
              <small>{sources[datum.source] ?? datum.source}</small>
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

export function downloadText(contents: string, mime: string, filename: string) {
  const url = URL.createObjectURL(new Blob([contents], { type: mime }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function DiagramLinks({ result }: { result: ProfileResult }) {
  const name = result.item?.id ?? "陶瓷形制";
  return (
    <div className="profile-actions">
      <button
        type="button"
        onClick={() =>
          downloadText(
            result.diagram.svg,
            "image/svg+xml;charset=utf-8",
            `${name}.svg`,
          )
        }
      >
        导出 SVG
      </button>
      <button
        type="button"
        onClick={() =>
          downloadText(result.diagram.dxf, "application/dxf", `${name}.dxf`)
        }
      >
        导出 DXF
      </button>
      <button
        type="button"
        onClick={() =>
          downloadText(
            JSON.stringify(result.profile, null, 2),
            "application/json",
            `${name}.json`,
          )
        }
      >
        导出 Profile
      </button>
      {result.modelUrl && (
        <a href={result.modelUrl} download={`${name}.glb`}>
          下载 GLB
        </a>
      )}
    </div>
  );
}

export function ResultLinks({ items }: { items: SearchResult["matches"] }) {
  return (
    <ul className="profile-result-list">
      {items.map((item) => (
        <li key={item.id}>
          <Link to={`/shape-space?item=${encodeURIComponent(item.id)}`}>
            <span>{item.name}</span>
            <small>
              {item.dynasty} · {item.category} · 相似度{" "}
              {Math.round(item.similarity * 100)}%
            </small>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function ItemSource({ item }: { item: CatalogueItem }) {
  return (
    <div className="profile-source">
      <span>
        {[item.dynasty, item.category, item.kiln, item.institution]
          .filter(Boolean)
          .join(" · ")}
      </span>
      {item.sourceUrl && (
        <a href={item.sourceUrl} target="_blank" rel="noreferrer">
          馆方档案{item.license ? ` · ${item.license}` : ""}
        </a>
      )}
    </div>
  );
}

export function SketchSearch({
  onMatch,
}: {
  onMatch?: (result: SearchResult) => void;
}) {
  const [ink, setInk] = useState<number[][]>([]);
  const active = useRef<number | null>(null);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(false);

  function mark(event: PointerEvent<SVGSVGElement>) {
    const svg = event.currentTarget;
    const matrix = svg.getScreenCTM();
    if (!matrix) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(
      matrix.inverse(),
    );
    const xy = [
      Math.max(44, Math.min(294, point.x)),
      Math.max(8, Math.min(188, point.y)),
    ];
    setInk((past) => {
      const previous = past[past.length - 1];
      return !previous ||
        Math.hypot(xy[0] - previous[0], xy[1] - previous[1]) > 1.4
        ? [...past.slice(-299), xy]
        : past;
    });
  }

  async function search() {
    setWaiting(true);
    setError("");
    try {
      const match = await searchByOutline(
        ink.map(([x, y]) => [x - 43, 194 - y]),
      );
      setResult(match);
      onMatch?.(match);
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setWaiting(false);
    }
  }

  return (
    <section className="profile-card profile-sketch">
      <h2>手绘剖面搜形</h2>
      <p>沿中轴右侧画一条从器口到器底的外轮廓。</p>
      <svg
        viewBox="0 0 300 194"
        role="img"
        aria-label="手绘器物右半外轮廓"
        onPointerDown={(event) => {
          active.current = event.pointerId;
          event.currentTarget.setPointerCapture(event.pointerId);
          setInk([]);
          setResult(null);
          mark(event);
        }}
        onPointerMove={(event) => {
          if (active.current === event.pointerId) mark(event);
        }}
        onPointerUp={() => {
          active.current = null;
        }}
        onPointerCancel={() => {
          active.current = null;
        }}
      >
        {[18, 57, 96, 135, 174].map((row) => (
          <line key={row} x1="43" x2="296" y1={row} y2={row} stroke="#ddd8cc" />
        ))}
        <line
          x1="43"
          x2="43"
          y1="8"
          y2="188"
          stroke="#7b8375"
          strokeDasharray="4 4"
        />
        <text x="7" y="22" fontSize="10" fill="#536761">
          器口
        </text>
        <text x="7" y="179" fontSize="10" fill="#536761">
          器底
        </text>
        <polyline
          points={ink.map((point) => point.join(",")).join(" ")}
          fill="none"
          stroke="#267266"
          strokeWidth="2.8"
        />
      </svg>
      <div className="profile-actions">
        <button
          type="button"
          className="primary"
          disabled={ink.length < 8 || waiting}
          onClick={search}
        >
          {waiting ? "检索中…" : "查找相似器物"}
        </button>
        <button
          type="button"
          onClick={() => {
            setInk([]);
            setResult(null);
            setError("");
          }}
        >
          清除
        </button>
      </div>
      {error && (
        <p className="profile-message error" role="alert">
          {error}
        </p>
      )}
      {result && <ResultLinks items={result.matches} />}
    </section>
  );
}
