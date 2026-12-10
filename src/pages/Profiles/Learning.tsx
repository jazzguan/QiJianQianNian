import { useState } from "react";
import { Link } from "react-router-dom";
import {
  getProfile,
  getProfileExperiments,
  getProfileLessons,
  gradeProfileLesson,
} from "../../api/profiles";
import type { GeometryScore, ProfileLesson } from "../../api/profiles";
import {
  LoadMessage,
  ProfilePage,
  ProfilePlot,
  SketchSearch,
  useProfileData,
} from "./shared";

function Lesson({
  task,
  record,
}: {
  task: ProfileLesson;
  record: (id: string, correct: boolean) => void;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [feedback, setFeedback] = useState<Awaited<
    ReturnType<typeof gradeProfileLesson>
  > | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState("");
  const sources = useProfileData(
    () => Promise.all((task.ids ?? []).map(getProfile)),
    task.id,
  );
  const traces = task.shape
    ? [{ name: "器物剪影", points: task.shape }]
    : (sources.value ?? []).map((item, index) => ({
        name:
          task.type === "compare"
            ? `${index ? "右" : "左"}件`
            : (item.item?.name ?? "馆藏样本"),
        points: item.profile.outerProfile,
      }));

  function choose(value: string) {
    setFeedback(null);
    setSelected((past) =>
      task.type === "era"
        ? [value]
        : past.includes(value)
          ? past.filter((key) => key !== value)
          : [...past, value],
    );
  }
  async function submit() {
    setWaiting(true);
    setError("");
    try {
      const next = await gradeProfileLesson(task.id, selected);
      setFeedback(next);
      record(task.id, next.correct);
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setWaiting(false);
    }
  }

  return (
    <section className="profile-card profile-lesson">
      <h2>{task.title}</h2>
      <p>{task.prompt}</p>
      {sources.error && (
        <LoadMessage error={sources.error} retry={sources.retry} />
      )}
      <ProfilePlot traces={traces} />
      <div className="profile-choice-list">
        {task.options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={selected.includes(option.value)}
            onClick={() => choose(option.value)}
          >
            {task.type === "rank" && selected.includes(option.value) && (
              <span>{selected.indexOf(option.value) + 1}.</span>
            )}{" "}
            {option.label}
          </button>
        ))}
      </div>
      <div className="profile-actions">
        <button
          type="button"
          className="primary"
          onClick={submit}
          disabled={
            waiting ||
            !selected.length ||
            (task.type === "rank" && selected.length !== task.options.length)
          }
        >
          {waiting ? "判分中…" : "提交答案"}
        </button>
      </div>
      {error && <LoadMessage error={error} />}
      {feedback && (
        <p
          className={`profile-message ${feedback.correct ? "correct" : ""}`}
          role="status"
        >
          {feedback.correct
            ? "回答正确。"
            : `请再核对。参考答案为 ${feedback.expected.map((value) => task.options.find((option) => option.value === value)?.label ?? value).join("、")}。`}
          {feedback.note}
        </p>
      )}
    </section>
  );
}

export function ShapeLearning() {
  const lessons = useProfileData(getProfileLessons);
  const [task, setTask] = useState("");
  const [progress, setProgress] = useState<Record<string, boolean>>({});
  const selected =
    lessons.value?.items.find((item) => item.id === task) ??
    lessons.value?.items[0];
  return (
    <ProfilePage
      title="形制练习"
      description="结合器物剪影、剖面线图与特征比例，练习辨识中国古瓷的形制差异。"
    >
      <div className="profile-layout explore">
        <div className="profile-stack">
          {!lessons.value ? (
            <LoadMessage error={lessons.error} retry={lessons.retry} />
          ) : (
            <>
              <nav className="profile-tabs" aria-label="形制练习选项">
                {lessons.value.items.map((item) => (
                  <button
                    type="button"
                    key={item.id}
                    aria-pressed={selected?.id === item.id}
                    onClick={() => setTask(item.id)}
                  >
                    {item.title}
                  </button>
                ))}
              </nav>
              {selected && (
                <Lesson
                  key={selected.id}
                  task={selected}
                  record={(id, passed) =>
                    setProgress((past) => ({ ...past, [id]: passed }))
                  }
                />
              )}
            </>
          )}
        </div>
        <aside className="profile-stack">
          <SketchSearch />
          <section className="profile-card">
            <h2>本轮学习记录</h2>
            <p>
              已提交 {Object.keys(progress).length} 项，答对{" "}
              {Object.values(progress).filter(Boolean).length} 项。
            </p>
            <div className="profile-actions">
              <Link to="/learning">查看账号学习记录</Link>
            </div>
          </section>
        </aside>
      </div>
    </ProfilePage>
  );
}

export function ShapeLab() {
  const result = useProfileData(getProfileExperiments);
  const [sampleIndex, setSampleIndex] = useState(0);
  const [highlight, setHighlight] = useState("");
  const cases = result.value?.independentSamples;
  const sample = cases?.[sampleIndex] ?? result.value?.sample;
  return (
    <ProfilePage
      title="精度评测"
      description="对比自研旋转体剖面算法与通用三维模型在不同视角及真实博物馆扫描件上的误差。"
    >
      {!result.value ? (
        <LoadMessage error={result.error} retry={result.retry} />
      ) : (
        <>
          <section className="profile-card">
            <h2>受控渲染消融</h2>
            <GeometryTable rows={result.value.geometry} />
            {result.value.byPitch && (
              <p className="profile-help">
                完整方法分角度径向误差，
                {result.value.byPitch
                  .map(
                    (point) =>
                      `${point.pitch}° 为 ${point.radialMaePct.toFixed(2)}%H`,
                  )
                  .join("，")}
                。
              </p>
            )}
          </section>
          <section className="profile-card">
            <h2>独立几何参照</h2>
            {result.value.independentGeometry?.length ? (
              <GeometryTable rows={result.value.independentGeometry} />
            ) : (
              <p>等待上传独立基准与评测结果。</p>
            )}
            {sample && (
              <>
                {cases && cases.length > 1 ? (
                  <label className="profile-select">
                    参照案例
                    <select
                      value={sampleIndex}
                      onChange={(event) => {
                        setSampleIndex(Number(event.target.value));
                        setHighlight("");
                      }}
                    >
                      {cases.map((item, index) => (
                        <option key={item.label} value={index}>{item.label}</option>
                      ))}
                    </select>
                  </label>
                ) : <h3>{sample.label}</h3>}
                <label className="profile-select">
                  高亮与参照剖面的差异
                  <select
                    value={highlight || sample.traces[2]?.name || sample.traces[1]?.name}
                    onChange={(event) => setHighlight(event.target.value)}
                  >
                    {sample.traces.slice(1).map((trace) => (
                      <option key={trace.name}>{trace.name}</option>
                    ))}
                  </select>
                </label>
                <ProfilePlot
                  traces={sample.traces}
                  deviationTrace={highlight || sample.traces[2]?.name || sample.traces[1]?.name}
                />
              </>
            )}
          </section>
          <section className="profile-card">
            <h2>剖面指纹分类</h2>
            <p>
              分数描述这批馆藏样本的交叉验证表现。时代判断需要结合馆藏编目与其他证据。
            </p>
            {result.value.classification.length ? (
              <div className="profile-table">
                <table>
                  <thead>
                    <tr>
                      <th>任务</th>
                      <th>特征与分类器</th>
                      <th>样本</th>
                      <th>准确率</th>
                      <th>Macro F1</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.value.classification.map((row) => (
                      <tr key={`${row.task}-${row.method}`}>
                        <th scope="row">{row.task}</th>
                        <td>{row.method}</td>
                        <td>{row.samples}</td>
                        <td>{(row.accuracy * 100).toFixed(1)}%</td>
                        <td>{row.macroF1.toFixed(3)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p>交叉验证数据待更新。</p>
            )}
            {result.value.classification
              .filter((row) => row.method === "14 维 · kNN")
              .map((row) => (
                <details key={row.task}>
                  <summary>{row.task} · 混淆矩阵</summary>
                  <div className="profile-table">
                    <table>
                      <thead>
                        <tr>
                          <th>实际 / 预测</th>
                          {row.labels.map((name) => (
                            <th key={name}>{name}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {row.matrix.map((values, index) => (
                          <tr key={row.labels[index]}>
                            <th scope="row">{row.labels[index]}</th>
                            {values.map((value, column) => (
                              <td key={column}>{value}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              ))}
          </section>
          <section className="profile-card">
            <h2>说明与测试清单</h2>
            <dl className="profile-experiment-status">
              {(result.value.status ?? [])
                .filter((item) => !item.label.includes("E3"))
                .map((status) => (
                  <div key={status.label}>
                    <dt>{status.label}</dt>
                    <dd>{status.note}</dd>
                  </div>
                ))}
            </dl>
            <div className="profile-actions">
              <Link to="/shape-reconstruction">返回三维重建</Link>
            </div>
          </section>
        </>
      )}
    </ProfilePage>
  );
}

function GeometryTable({ rows }: { rows: GeometryScore[] }) {
  if (!rows.length) return <p>等待评测结果。</p>;
  return (
    <>
    <div className="profile-table">
      <table>
        <thead>
          <tr>
            <th>方法</th>
            <th>案例</th>
            <th>径向误差（%H）</th>
            <th>高腹比 MAE</th>
            <th>Chamfer-L1</th>
            <th>F@2%</th>
            <th>耗时（ms）</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.method}>
              <th scope="row">{row.method}</th>
              <td>{row.samples}</td>
              <td>{row.radialMaePct.toFixed(2)}</td>
              <td>{row.bellyRatioMae.toFixed(3)}</td>
              <td>{row.chamferL1.toFixed(4)}</td>
              <td>{(row.fscore2 * 100).toFixed(1)}%</td>
              <td>{row.elapsedMs?.toFixed(0) ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    {rows.some((row) => row.fscore1 != null) && (
      <details>
        <summary>口沿、腹部位置与对称性指标</summary>
        <p className="profile-help">
          腹高位置误差用器高百分位的差值表示。对称性偏差取八个方向半宽的标准差，再按器高归一。
        </p>
        <div className="profile-table">
          <table>
            <thead><tr>
              <th>方法</th>
              <th>高腹比误差（%）</th>
              <th>口腹比误差（%）</th>
              <th>腹高位置误差（百分点）</th>
              <th>对称性偏差（%H）</th>
              <th>F@1%</th>
            </tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.method}>
                  <th scope="row">{row.method}</th>
                  <td>{row.bellyRatioRelativePct?.toFixed(2) ?? "—"}</td>
                  <td>{row.rimRatioRelativePct?.toFixed(2) ?? "—"}</td>
                  <td>{row.bellyHeightErrorPp?.toFixed(2) ?? "—"}</td>
                  <td>{row.symmetryPct?.toFixed(2) ?? "—"}</td>
                  <td>{row.fscore1 == null ? "—" : `${(row.fscore1 * 100).toFixed(1)}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    )}
    </>
  );
}
