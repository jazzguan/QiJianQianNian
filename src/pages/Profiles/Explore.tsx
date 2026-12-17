import { useMemo, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { explainProfiles, getProfile } from "../../api/profiles";
import { PorcelainViewer } from "../../components/PorcelainViewer";
import type {
  CatalogueItem,
  Explanation,
  ProfileResult,
  SearchResult,
} from "../../api/profiles";
import {
  DiagramLinks,
  ItemSource,
  LoadMessage,
  MeasurementList,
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
            上传瓷器正面照片，观察三维模型的釉质、纹饰与形制。可补充实拍侧面，也可查看 AI 补全的其他视角。
          </p>
          <div className="profile-actions">
            <Link className="primary" to="/reconstruction">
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
        <Link to="/reconstruction">
          <h2>AI 三维重建</h2>
          <p>上传照片生成瓷器模型，旋转查看器身与釉面细节，并使用自然语言精修。</p>
          <span>
            三维重建 <b aria-hidden="true">↗</b>
          </span>
        </Link>
        <Link to="/library">
          <h2>文物库</h2>
          <p>浏览馆藏照片、三维模型和器物资料。</p>
          <span>查看馆藏 <b aria-hidden="true">↗</b></span>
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
        {item.imageUrl && (
          <Link
            to={`/reconstruction?artifact=${encodeURIComponent(item.id)}`}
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
  const {state} = useLocation();
  const studioSearch: SearchResult | undefined = state?.studioSearch;
  const currentQuery = sketch ?? studioSearch ?? latest?.search;
  function choose(id: string) {
    setUrl({ item: id }, { replace: true, state });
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
              {studioSearch && !sketch && <div className="my-4 rounded-lg bg-[#eee5d6] px-4 py-3">
                <h3 className="text-lg text-[#285c54]">工作台轮廓 · 相似馆藏</h3>
                <div className="mt-2 flex flex-wrap gap-2">
                  {studioSearch.matches.map(item=><button className="btn-ghost" key={item.id} onClick={()=>choose(item.id)}>
                    {item.dynasty} · {item.name}
                  </button>)}
                </div>
              </div>}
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
