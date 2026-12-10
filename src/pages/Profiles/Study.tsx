import { useEffect, useState } from "react";
import { request } from "../../api/client";
import type { CatalogueItem, Profile } from "../../api/profiles";
import {
  ItemSource,
  LoadMessage,
  MeasurementList,
  ProfilePage,
  ProfilePlot,
} from "./shared";

type State =
  | {
      stage: "pre" | "post";
      questions: { prompt: string; options: string[] }[];
    }
  | {
      stage: "learn";
      secondsLeft: number;
      items: { item: CatalogueItem; profile: Profile | null }[];
    }
  | { stage: "sus"; sus: string[] }
  | {
      stage: "completed";
      result: { pre: number; post: number; total: number; sus: number | null };
    };

const sessionKey = "qj-profile-study-token";
const prefix = "/profiles/study";

export default function ShapeStudy() {
  const [token, setToken] = useState(
    () => localStorage.getItem(sessionKey) ?? "",
  );
  const [state, setState] = useState<State | null>(null);
  const [choices, setChoices] = useState<Record<number, number>>({});
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [end, setEnd] = useState(0);
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    if (state?.stage !== "learn") return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [state?.stage]);

  function show(result: State) {
    setState(result);
    setChoices({});
    if (result.stage === "learn") {
      const loadedAt = Date.now();
      setNow(loadedAt);
      setEnd(loadedAt + result.secondsLeft * 1000);
    }
  }

  useEffect(() => {
    if (!token) return;
    let active = true;
    request<State>(`${prefix}/${token}`)
      .then((result) => {
        if (active) show(result);
      })
      .catch((cause: Error) => {
        if (active) setError(cause.message);
      });
    return () => {
      active = false;
    };
  }, [token]);

  async function execute(action: "start" | "answers" | "continue", count = 0) {
    setPending(true);
    setError("");
    try {
      if (action === "start") {
        const next = await request<{ token: string }>(`${prefix}/start`, {
          method: "POST",
        });
        localStorage.setItem(sessionKey, next.token);
        setToken(next.token);
      } else {
        await request(`${prefix}/${token}/${action}`, {
          method: "POST",
          body:
            action === "answers"
              ? JSON.stringify({
                  choices: Array.from(
                    { length: count },
                    (_, index) => choices[index],
                  ),
                })
              : undefined,
        });
        show(await request<State>(`${prefix}/${token}`));
      }
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setPending(false);
    }
  }

  const seconds = Math.max(0, Math.ceil((end - now) / 1000));
  const form =
    state?.stage === "pre" || state?.stage === "post"
      ? state.questions
      : state?.stage === "sus"
        ? state.sus.map((prompt) => ({
            prompt,
            options: ["1", "2", "3", "4", "5"],
          }))
        : null;
  return (
    <ProfilePage
      title="形制教学实验"
      description="课程研究参与入口。系统匿名记录前测、后测与问卷分数。参加由本人自愿决定。"
    >
      {error && <LoadMessage error={error} />}
      {!token && (
        <section className="profile-card">
          <h2>参加实验</h2>
          <p>完成前测后，系统会分配一组学习材料。阅读约 20 分钟后完成后测。</p>
          <div className="profile-actions">
            <button
              type="button"
              className="primary"
              disabled={pending}
              onClick={() => execute("start")}
            >
              同意并开始
            </button>
          </div>
        </section>
      )}
      {token && !state && !error && <LoadMessage />}
      {token && !state && error && (
        <div className="profile-actions">
          <button
            type="button"
            onClick={() => {
              localStorage.removeItem(sessionKey);
              setToken("");
              setError("");
            }}
          >
            返回实验入口
          </button>
        </div>
      )}
      {form && (
        <form
          className="profile-card"
          onSubmit={(event) => {
            event.preventDefault();
            void execute("answers", form.length);
          }}
        >
          <h2>
            {state?.stage === "pre"
              ? "前测"
              : state?.stage === "post"
                ? "后测"
                : "系统可用性问卷"}
          </h2>
          {state?.stage === "sus" && <p>1 表示非常不同意，5 表示非常同意。</p>}
          {form.map(({ prompt, options }, index) => (
            <fieldset
              className="profile-study-question"
              key={`${state?.stage}-${index}`}
            >
              <legend>
                {index + 1}. {prompt}
              </legend>
              <div className="profile-choice-list">
                {options.map((option, optionIndex) => {
                  const value = optionIndex + (state?.stage === "sus" ? 1 : 0);
                  return (
                    <label key={option}>
                      <input
                        type="radio"
                        name={`question-${index}`}
                        required
                        checked={choices[index] === value}
                        onChange={() =>
                          setChoices((past) => ({ ...past, [index]: value }))
                        }
                      />{" "}
                      {option}
                    </label>
                  );
                })}
              </div>
            </fieldset>
          ))}
          <div className="profile-actions">
            <button
              type="submit"
              className="primary"
              disabled={pending || Object.keys(choices).length !== form.length}
            >
              提交并继续
            </button>
          </div>
        </form>
      )}
      {state?.stage === "learn" && (
        <>
          <section className="profile-card">
            <h2>学习材料</h2>
            <p>
              观察口沿、腹部最大宽度和足径。高腹比表示同样宽度下器身的相对高度，腹径位置用距足底的高度表示。再想一想哪些结构适合用额外角度核对。
            </p>
            <div className="profile-actions">
              <button
                type="button"
                className="primary"
                disabled={pending || seconds > 0}
                onClick={() => execute("continue")}
              >
                {seconds > 0
                  ? `还可学习 ${Math.floor(seconds / 60)} 分 ${seconds % 60} 秒`
                  : "开始后测"}
              </button>
            </div>
          </section>
          <div className="profile-layout two">
            {state.items.map(({ item, profile }) => (
              <section className="profile-card" key={item.id}>
                <h2>{item.name}</h2>
                <ItemSource item={item} />
                {item.imageUrl && (
                  <img
                    className="profile-detail-photo"
                    src={item.imageUrl}
                    alt={item.name}
                  />
                )}
                <p>{item.measurementsText}</p>
                {profile && (
                  <>
                    <ProfilePlot
                      traces={[
                        { name: "外剖面", points: profile.outerProfile },
                      ]}
                    />
                    <MeasurementList profile={profile} />
                  </>
                )}
              </section>
            ))}
          </div>
        </>
      )}
      {state?.stage === "completed" && (
        <section className="profile-card">
          <h2>实验完成</h2>
          <p>
            前测 {state.result.pre} / {state.result.total}，后测{" "}
            {state.result.post} / {state.result.total}。
          </p>
        </section>
      )}
    </ProfilePage>
  );
}
