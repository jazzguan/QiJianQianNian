import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { explainProfiles, getEvolution, getProfile } from "../../api/profiles";
import { PorcelainViewer } from "../../components/PorcelainViewer";
import type {
  CatalogueItem,
  EvolutionGroup,
  Explanation,
  Metric,
  ProfileResult,
  SearchResult,
} from "../../api/profiles";
import {
  DiagramLinks,
  ItemSource,
  LoadMessage,
  MeasurementList,
  metricKeys,
  metrics,
  ProfilePage,
  ProfilePlot,
  ResultLinks,
  showMetric,
  SketchSearch,
  useCatalogue,
  useLatestProfile,
  useProfileData,
} from "./shared";

const dynastyColor: Record<string, string> = {
  唐: "#af7240",
  宋: "#4b8275",
  元: "#5575a5",
  明: "#8e5253",
  清: "#78619b",
};

export function ProfileHome() {
  return (
    <div className="profile-page profile-home">
      <section className="profile-hero">
        <div>
          <p className="profile-kicker">中国古瓷三维形制学习平台</p>
          <h1>
            从照片看懂
            <br />
            千年器形。
          </h1>
          <p>
            上传一张瓷器照片，还原带真实釉质光影的三维模型、标准剖面与器身比例，顺着图谱对比不同朝代的肩线、腹径与圈足变化。
          </p>
          <div className="profile-actions">
            <Link className="primary" to="/shape-reconstruction">
              开始三维重建
            </Link>
            <Link to="/shape-space">逛逛器型图谱</Link>
          </div>
        </div>
        <figure className="profile-hero-stage">
          <PorcelainViewer
            modelUrl="/media/cma-119681.glb?v=photo-10"
            photoTexture
            showcase
            autoRotate
            showControls
            glaze={{
              color: "#ede5d3",
              roughness: 0.28,
              metalness: 0.02,
              clearcoat: 0.85,
              decoration: "plain",
              bumpScale: 0.04,
            }}
            className="profile-hero-viewer"
          />
          <figcaption>
            <span>北宋 · 磁州窑白地黑花梅瓶</span>
            <small>可拖动 360° 观察</small>
          </figcaption>
        </figure>
      </section>
      <div className="profile-home-links">
        <Link to="/shape-reconstruction">
          <h2>三维重建与量测</h2>
          <p>上传正侧视照片，生成瓷釉三维模型、器身尺寸与可导出的剖面线图。</p>
          <span>
            三维重建 <b aria-hidden="true">↗</b>
          </span>
        </Link>
        <Link to="/shape-evolution">
          <h2>双器剖面与演化</h2>
          <p>把两件器物的剖面叠在一起，直观对比口沿、腹部与圈足的演变。</p>
          <span>
            演化对比 <b aria-hidden="true">↗</b>
          </span>
        </Link>
        <Link to="/shape-learning">
          <h2>交互式读形练习</h2>
          <p>手绘轮廓检索相似古瓷，通过剪影判断和比例排序加深理解。</p>
          <span>
            形制练习 <b aria-hidden="true">↗</b>
          </span>
        </Link>
      </div>
    </div>
  );
}

function FormMap({
  full,
  visible,
  selected,
  query,
  choose,
}: {
  full: CatalogueItem[];
  visible: CatalogueItem[];
  selected: string;
  query?: [number, number];
  choose: (id: string) => void;
}) {
  const points = [
    ...full.map((item) => item.position),
    ...(query ? [query] : []),
  ];
  const xmin = Math.min(...points.map((p) => p[0])) - 0.3;
  const xmax = Math.max(...points.map((p) => p[0])) + 0.3;
  const ymin = Math.min(...points.map((p) => p[1])) - 0.3;
  const ymax = Math.max(...points.map((p) => p[1])) + 0.3;
  const position = ([x, y]: number[]) => [
    40 + (610 * (x - xmin)) / (xmax - xmin),
    356 - (326 * (y - ymin)) / (ymax - ymin),
  ];
  const ordered = [
    ...visible.filter((item) => item.id !== selected),
    ...visible.filter((item) => item.id === selected),
  ];
  return (
    <figure className="profile-map">
      <svg viewBox="0 0 690 400" aria-label="馆藏形制 PCA 散点图">
        {[40, 162, 284, 406, 528, 650].map((column) => (
          <line
            key={column}
            x1={column}
            x2={column}
            y1="26"
            y2="358"
            stroke="#e8e5da"
          />
        ))}
        {[30, 95, 160, 225, 290, 355].map((row) => (
          <line key={row} x1="40" x2="650" y1={row} y2={row} stroke="#e8e5da" />
        ))}
        <text x="52" y="20" fontSize="12" fill="#536761">
          肩腹重心 (PC2)
        </text>
        <text x="548" y="383" fontSize="12" fill="#536761">
          器型修长度 (PC1)
        </text>
        {ordered.map((item) => {
          const [x, y] = position(item.position);
          const current = selected === item.id;
          return (
            <circle
              key={item.id}
              cx={x}
              cy={y}
              r={current ? 9 : 5.3}
              fill={dynastyColor[item.dynasty] ?? "#79857b"}
              opacity={current ? 1 : 0.73}
              stroke={current ? "#182d27" : "#fffdf7"}
              strokeWidth={current ? 2.1 : 0.7}
              role="button"
              tabIndex={current ? 0 : -1}
              aria-label={`${item.name}，${item.dynasty}`}
              onClick={() => choose(item.id)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  choose(item.id);
                }
              }}
            >
              <title>
                {item.name} · {item.dynasty} · {item.category}
              </title>
            </circle>
          );
        })}
        {query && (
          <g transform={`translate(${position(query).join(" ")})`}>
            <path
              d="M0 -9L9 0 0 9 -9 0Z"
              fill="#24392f"
              stroke="white"
              strokeWidth="1.3"
            />
            <title>待检索器形</title>
          </g>
        )}
      </svg>
      <figcaption>
        {Object.entries(dynastyColor).map(([name, color]) => (
          <span key={name}>
            <i style={{ background: color }} />
            {name}
          </span>
        ))}
        {query && <span>◆ 待检索器形</span>}
      </figcaption>
    </figure>
  );
}

function CatalogueDetail({ id }: { id: string }) {
  const detail = useProfileData(() => getProfile(id), id);
  if (!detail.value?.item)
    return <LoadMessage error={detail.error} retry={detail.retry} />;
  const { item, profile, diagram, search } = detail.value as ProfileResult & {
    item: CatalogueItem;
  };
  return (
    <section className="profile-card profile-detail">
      <h2>{item.name}</h2>
      <ItemSource item={item} />
      {item.imageUrl && (
        <img
          className="profile-detail-photo"
          src={item.imageUrl}
          alt={item.name}
        />
      )}
      <ProfilePlot
        traces={[{ name: "馆藏外剖面", points: profile.outerProfile }]}
      />
      <div className="profile-actions">
        <Link to={`/shape-evolution?left=${encodeURIComponent(item.id)}`}>
          带入双器对比
        </Link>
        {item.imageUrl && (
          <Link
            to={`/shape-reconstruction?artifact=${encodeURIComponent(item.id)}`}
          >
            用这件照片试一次三维重建
          </Link>
        )}
      </div>
      <details>
        <summary>查看尺寸比例与线图导出</summary>
        <MeasurementList profile={profile} />
        <div className="profile-fingerprint">
          {Object.entries(profile.fingerprint.values).map(([key, value]) => (
            <div key={key}>
              <span>{profile.fingerprint.labels[key]}</span>
              <b>{showMetric(value, key)}</b>
            </div>
          ))}
        </div>
        <DiagramLinks result={{ ...detail.value, diagram }} />
      </details>
      <h3>相似器形</h3>
      <ResultLinks items={search.matches} />
      <details>
        <summary>AI 形制解读</summary>
        <ShapeExplanation key={id} ids={[id]} />
      </details>
    </section>
  );
}

function ShapeExplanation({ ids }: { ids: [string] | [string, string] }) {
  const [question, setQuestion] = useState(
    ids.length === 1 ? "这件器物的肩、腹、足有哪些形制特点？" : "这两件在肩、腹、足方面有哪些可以核对的差别？",
  );
  const [answer, setAnswer] = useState<Explanation | null>(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");

  async function ask() {
    setAsking(true);
    setError("");
    try {
      setAnswer(await explainProfiles(ids, question.trim()));
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setAsking(false);
    }
  }

  const sourceNames = {
    catalogue: "馆方编目",
    measurement: "剖面估计",
    neighbor: "形制近邻",
    reading: "馆方研究",
  };

  return (
    <>
      <form
        className="profile-filter"
        onSubmit={(event) => {
          event.preventDefault();
          if (question.trim()) void ask();
        }}
      >
        <label>
          形制问题
          <input value={question} onChange={(event) => setQuestion(event.target.value)} maxLength={280} />
        </label>
        <button className="profile-toggle" type="submit" disabled={asking || !question.trim()}>
          {asking ? "整理证据…" : "查看讲解"}
        </button>
      </form>
      {error && <LoadMessage error={error} />}
      {answer && (
        <div className="profile-explanation">
          <h3>形制数据参考</h3>
          <ul>
            {answer.facts.map((fact) => (
              <li key={fact.metric}>
                {fact.metric}，{fact.right == null
                  ? showMetric(fact.left)
                  : `左 ${showMetric(fact.left)}，右 ${showMetric(fact.right)}`}。
              </li>
            ))}
          </ul>
          <h3>AI 解读</h3>
          <p>{answer.answer ?? "当前没有可随引用展示的 AI 解读。形制估计和出处见本页。"}</p>
          <h3>资料出处</h3>
          <ol>
            {answer.citations.map((citation) => (
              <li key={citation.number} value={citation.number}>
                <b>{sourceNames[citation.kind]}</b>{" "}
                {citation.url
                  ? <a href={citation.url} target="_blank" rel="noreferrer">{citation.name}</a>
                  : citation.name}
                {(citation.measurements || citation.excerpt) && (
                  <p>{citation.measurements || citation.excerpt}</p>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}
    </>
  );
}

export function ShapeSpace() {
  const data = useCatalogue();
  const [url, setUrl] = useSearchParams();
  const [term, setTerm] = useState("");
  const [dynasty, setDynasty] = useState("");
  const [category, setCategory] = useState("");
  const [sketch, setSketch] = useState<SearchResult | null>(null);
  const { latest } = useLatestProfile();
  const items = data.value?.items ?? [];
  const filtered = items.filter(
    (item) =>
      (!dynasty || item.dynasty === dynasty) &&
      (!category || category === item.category) &&
      (!term ||
        `${item.name} ${item.category} ${item.id}`
          .toLowerCase()
          .includes(term.toLowerCase().trim())),
  );
  const selected = url.get("item") ?? filtered[0]?.id ?? "";
  const currentQuery = sketch ?? latest?.search;
  function choose(id: string) {
    setUrl({ item: id }, { replace: true });
  }
  return (
    <ProfilePage
      title="器型图谱"
      description="每件器物按肩、腹、足与修长比例落点分布，点击圆点查看馆藏细节与相似器型。"
    >
      {!data.value ? (
        <LoadMessage error={data.error} retry={data.retry} />
      ) : (
        <div className="profile-layout explore">
          <div className="profile-stack">
            <section className="profile-card">
              <div className="profile-section-heading">
                <h2>馆藏样本</h2>
                <span>
                  {filtered.length} / {items.length} 件
                </span>
              </div>
              <div className="profile-filter">
                <label>
                  馆藏搜索
                  <input
                    type="search"
                    value={term}
                    onChange={(e) => setTerm(e.target.value)}
                    placeholder="器名或编号"
                  />
                </label>
                <label>
                  朝代
                  <select
                    value={dynasty}
                    onChange={(e) => setDynasty(e.target.value)}
                  >
                    <option value="">全部</option>
                    {Object.keys(dynastyColor).map((key) => (
                      <option key={key}>{key}</option>
                    ))}
                  </select>
                </label>
                <label>
                  器类
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                  >
                    <option value="">全部</option>
                    {[...new Set(items.map((item) => item.category))]
                      .sort()
                      .map((key) => (
                        <option key={key}>{key}</option>
                      ))}
                  </select>
                </label>
              </div>
              <FormMap
                full={items}
                visible={filtered}
                choose={choose}
                selected={selected}
                query={currentQuery?.position}
              />
              <p className="profile-help">
                散点基于 14 维剖面特征主成分映射，共保留{" "}
                {Math.round(
                  data.value.explainedVariance.reduce((a, b) => a + b, 0) * 100,
                )}
                % 的器型差异信息。
              </p>
              <label className="profile-select">
                查看样本
                <select
                  value={
                    filtered.some((item) => item.id === selected)
                      ? selected
                      : ""
                  }
                  onChange={(e) => choose(e.target.value)}
                >
                  <option value="" disabled>
                    {filtered.length ? "请选择" : "当前筛选无结果"}
                  </option>
                  {filtered.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} · {item.dynasty}
                    </option>
                  ))}
                </select>
              </label>
              {currentQuery && (
                <>
                  <h3>查询相似结果</h3>
                  <ResultLinks items={currentQuery.matches} />
                </>
              )}
            </section>
            <SketchSearch onMatch={setSketch} />
          </div>
          {selected ? (
            <CatalogueDetail id={selected} />
          ) : (
            <p className="profile-message">调整筛选以查看器物。</p>
          )}
        </div>
      )}
    </ProfilePage>
  );
}

function EvolutionChart({
  group,
  metric,
}: {
  group: EvolutionGroup;
  metric: Metric;
}) {
  const points = group.series.map((item) => ({
    ...item,
    value: item.metrics[metric],
  }));
  const values = points.flatMap(({ value }) =>
    value ? [value.mean, ...(value.interval ?? [])] : [],
  );
  const low = Math.min(...values);
  const high = Math.max(...values);
  const span = Math.max(0.05, high - low);
  const project = (value: number) => 206 - ((value - low) / span) * 158;
  const plotted = points.flatMap((point, index) =>
    point.value ? [{ index, ...point, value: point.value }] : [],
  );
  return (
    <figure className="profile-plot evolution-chart">
      <svg
        viewBox="0 0 600 260"
        role="img"
        aria-label={`${group.category}历代样本${metrics[metric]}趋势及置信区间`}
      >
        {[0, 0.25, 0.5, 0.75, 1].map((ratio) => (
          <g key={ratio}>
            <line
              x1="64"
              x2="554"
              y1={project(low + ratio * span)}
              y2={project(low + ratio * span)}
              stroke="#dfdbcf"
            />
            <text
              x="12"
              y={project(low + ratio * span) + 4}
              fontSize="12"
              fill="#596b62"
            >
              {showMetric(low + ratio * span, metric)}
            </text>
          </g>
        ))}
        <polyline
          points={plotted
            .map(
              ({ index, value }) =>
                `${82 + index * 106},${project(value.mean)}`,
            )
            .join(" ")}
          fill="none"
          stroke="#54847a"
          strokeDasharray="5 4"
        />
        {plotted.map(({ index, value, dynasty, n }) => {
          const x = 82 + index * 106;
          return (
            <g key={dynasty}>
              {value.interval && (
                <path
                  d={`M${x - 5} ${project(value.interval[0])}h10m-5 0V${project(value.interval[1])}m-5 0h10`}
                  stroke="#75948a"
                  fill="none"
                />
              )}
              <circle
                cx={x}
                cy={project(value.mean)}
                r="6"
                fill={dynastyColor[dynasty]}
              >
                <title>
                  {dynasty} · {showMetric(value.mean, metric)} · {n} 件
                </title>
              </circle>
            </g>
          );
        })}
        {points.map(({ dynasty, n }, index) => (
          <text
            key={dynasty}
            x={82 + index * 106}
            y="239"
            textAnchor="middle"
            fill="#536761"
            fontSize="13"
          >
            {dynasty}（{n}）
          </text>
        ))}
      </svg>
      <figcaption>
        圆点为样本均值，误差棒为 95% 置信区间。括号内为样本件数。
      </figcaption>
    </figure>
  );
}

function loadPair(left: string, right: string, latest: ProfileResult | null) {
  return Promise.all([
    left === "upload" && latest ? Promise.resolve(latest) : getProfile(left),
    getProfile(right),
  ]);
}

export function ShapeEvolution() {
  const data = useCatalogue();
  const evolution = useProfileData(getEvolution);
  const { latest } = useLatestProfile();
  const [url, setUrl] = useSearchParams();
  const [category, setCategory] = useState("罐");
  const [metric, setMetric] = useState<Metric>("heightBellyRatio");
  const [physical, setPhysical] = useState(false);
  const entries = data.value?.items ?? [];
  const left = url.get("left") ?? entries[0]?.id ?? "";
  const right =
    url.get("right") ?? entries.find((item) => item.id !== left)?.id ?? "";
  const canCompare = !!left && !!right;
  const pair = useProfileData(
    () => (canCompare ? loadPair(left, right, latest) : Promise.resolve(null)),
    `${left}|${right}`,
  );
  const stat =
    evolution.value?.groups.find((group) => group.category === category) ??
    evolution.value?.groups[0];
  const absolute =
    pair.value?.every((item) => item.profile.unit === "mm") ?? false;
  const traces = useMemo(
    () =>
      pair.value?.map((item, index) => ({
        name: `${index ? "右" : "左"} · ${item.item?.name ?? "本次重建"}`,
        points: item.profile.outerProfile,
      })) ?? [],
    [pair.value],
  );
  return (
    <ProfilePage
      title="演化对比"
      description="查看同类馆藏在不同朝代的器型走势，并将任意两件器物的剖面叠在一起比较。"
    >
      <section className="profile-card">
        <div className="profile-section-heading">
          <h2>馆藏样本的朝代分布</h2>
          {stat && (
            <div className="profile-filter">
              <label>
                器类
                <select
                  value={stat.category}
                  onChange={(e) => setCategory(e.target.value)}
                >
                  {evolution.value!.groups.map((group) => (
                    <option key={group.category}>{group.category}</option>
                  ))}
                </select>
              </label>
              <label>
                指标
                <select
                  value={metric}
                  onChange={(e) => setMetric(e.target.value as Metric)}
                >
                  {metricKeys.map((key) => (
                    <option key={key} value={key}>
                      {metrics[key]}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}
        </div>
        {stat ? (
          <>
            <EvolutionChart group={stat} metric={metric} />
            <p className="profile-help">
              开放馆藏存在收录偏差，图表描述这批样本。小样本时期宜结合单件档案解读。
            </p>
          </>
        ) : (
          <LoadMessage error={evolution.error} retry={evolution.retry} />
        )}
      </section>
      <section className="profile-card">
        <div className="profile-section-heading">
          <h2>双器剖面叠加</h2>
          {absolute && (
            <button
              type="button"
              className="profile-toggle"
              onClick={() => setPhysical(!physical)}
            >
              {physical ? "切换统一器高" : "切换毫米尺度"}
            </button>
          )}
        </div>
        {!data.value ? (
          <LoadMessage error={data.error} retry={data.retry} />
        ) : (
          <div className="profile-filter">
            <label>
              左件
              <select
                value={left}
                onChange={(e) =>
                  setUrl({ left: e.target.value, right }, { replace: true })
                }
              >
                {latest && <option value="upload">本次上传重建</option>}
                {entries.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              右件
              <select
                value={right}
                onChange={(e) =>
                  setUrl({ left, right: e.target.value }, { replace: true })
                }
              >
                {entries.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
        {pair.error && <LoadMessage error={pair.error} retry={pair.retry} />}
        {pair.value && (
          <>
            <ProfilePlot traces={traces} physical={absolute && physical} />
            <div className="profile-difference">
              {metricKeys.map((key) => {
                const a = pair.value![0].profile.measurements[key]?.value ?? 0;
                const b = pair.value![1].profile.measurements[key]?.value ?? 0;
                const delta = a - b;
                return (
                  <div key={key}>
                    <span>{metrics[key]}</span>
                    <meter
                      min={0}
                      max={key === "heightBellyRatio" ? 2 : 1}
                      value={Math.min(
                        Math.abs(delta),
                        key === "heightBellyRatio" ? 2 : 1,
                      )}
                    />
                    <span>
                      {showMetric(a, key)} / {showMetric(b, key)} · 左减右{" "}
                      {delta > 0 ? "+" : ""}
                      {showMetric(delta, key)}
                    </span>
                  </div>
                );
              })}
            </div>
            <div className="profile-actions">
              {pair.value.map(
                (result, index) =>
                  result.item && (
                    <Link
                      key={index}
                      to={`/shape-space?item=${encodeURIComponent(result.item.id)}`}
                    >
                      {index === 0 ? "左" : "右"}件档案
                    </Link>
                  ),
              )}
            </div>
          </>
        )}
      </section>
      {canCompare && left !== "upload" && (
        <section className="profile-card">
          <h2>AI 形制解读</h2>
          <ShapeExplanation key={`${left}|${right}`} ids={[left, right]} />
        </section>
      )}
    </ProfilePage>
  );
}
