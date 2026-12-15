import { useState } from "react";
import { Link } from "react-router-dom";
import {
  getProfile,
  getProfileLessons,
  gradeProfileLesson,
} from "../../api/profiles";
import type { ProfileLesson } from "../../api/profiles";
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
