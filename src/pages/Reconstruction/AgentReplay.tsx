import { useEffect, useState, useRef } from "react";
import { ObjectView } from "./ObjectView";
import source from "../../../video/remotion/public/v6/a.png";
import front from "../../../video/remotion/public/v6/b.png";
import before from "../../../video/remotion/public/v6/pre.png";
import after from "../../../video/remotion/public/v6/post.png";
import model from "../../../video/remotion/public/v7/rose.glb?url";
import report from "../../../video/remotion/public/v7/record.json";
import face from "../../../video/remotion/public/v7/front.png";
import side from "../../../video/remotion/public/v7/side.png";
import back from "../../../video/remotion/public/v7/back.png";
import top from "../../../video/remotion/public/v7/top.png";
import "./replay.css";

const steps = [
  ["原照建形", "第四轮 · 自动重建", "从正面照片提取前景，生成网格，再将原照贴回表面。"],
  ["检查瓶口", "第四轮 · 人工复核", "从上方看，瓶口被一层面封住了。正面照看不出这个问题。"],
  ["沿瓶颈开腔", "第四、五轮 · 同视角对照", "团队按颈部截面改进开腔算法，保留外壁，补出口沿和内壁。"],
  ["重新生成", "本机复跑 · 本地混元 2mini", "用同一张原照再次运行智能体。拖动模型，观察口沿与双耳。"],
  [
    "四视角复核",
    "本机复跑 · 白模检查",
    "内腔深度约为模型高度的 " +
      (report.assessment.measurements.cavityDepthRatio * 100).toFixed(1) +
      "%。真实深度仍需实测。",
  ],
];
const views = [face, side, back, top],
  labels = ["正面", "侧面", "背面", "俯视"];
export function AgentReplay({ startTask }: { startTask: () => void }) {
  const [step, go] = useState(0),
    [play, run] = useState(false),
    [split, slide] = useState(50),
    [mode, show] = useState(0),
    [zoom, focus] = useState(-1),
    [auto, spin] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  function select(i: number) {
    run(false);
    go(i);
    focus(-1);
    slide(50);
    show(0);
    spin(false);
  }
  useEffect(() => {
    if (!play) return;
    let frame = 0;
    const started = performance.now();
    if (step === 2) {
      const animate = (now: number) => {
        const p = Math.min(1, (now - started) / 3400);
        slide(Math.round(50 - 48 * Math.cos(p * Math.PI)));
        if (p < 1) frame = requestAnimationFrame(animate);
      };
      frame = requestAnimationFrame(animate);
    }
    const timer = window.setTimeout(() => {
      if (step === steps.length - 1) run(false);
      else go(step + 1);
    }, [2800, 3200, 4300, 5000, 5000][step]);
    return () => {
      clearTimeout(timer);
      cancelAnimationFrame(frame);
    };
  }, [step, play]);
  return (
    <div className="replay">
      <header>
        <span>
          <b>实验回放</b>　双耳瓶的瓶口修复
        </span>
        <button onClick={startTask}>＋ 新建重建任务</button>
      </header>
      <div className="studio-grid">
        <aside className="studio-side">
          <h2>
            <small>壹</small>原始照片
          </h2>
          <img className="replay-input" alt="粉彩双耳瓶原照" src={source} />
          <div className="replay-meta">
            <b>粉彩双耳瓶</b>
            <span>正面实拍　·　单图输入</span>
            <span>Hunyuan3D-2mini</span>
          </div>
          <button
            className="btn-gold"
            onClick={() => {
              if (play) run(false);
              else {
                select(0);
                run(true);
              }
            }}
          >
            {play ? "暂停回放" : "播放实验记录"}
          </button>
        </aside>
        <div ref={stage} className="studio-stage replay-stage">
          <div className="studio-title">{steps[step][1]}</div>
          <button
            className="expand"
            onClick={() =>
              document.fullscreenElement ? document.exitFullscreen() : stage.current?.requestFullscreen()
            }
          >
            全屏
          </button>
          {step === 0 && <img src={front} alt="第四轮正面模型" className="replay-main" />}
          {step === 1 && (
            <div className="rim">
              <img src={before} alt="第四轮封闭的瓶口" />
              <div className="mark" />
            </div>
          )}
          {step === 2 && (
            <div className="rim">
              <img alt="第四轮" src={before} />
              <img
                alt="第五轮"
                className="after"
                src={after}
                style={{ clipPath: "inset(0 " + (100 - split) + "% 0 0)" }}
              />
              <span className="handle" style={{ left: split + "%" }}>
                ‹ ›
              </span>
              <input
                type="range"
                aria-label="拖动对比瓶口"
                value={split}
                onChange={(e) => {
                  run(false);
                  slide(Number(e.target.value));
                }}
              />
            </div>
          )}
          {step < 3 && (
            <div className="stage-hint">
              {["第四轮　 /　 正面观察", "俯视　 /　 瓶口封闭", "第五轮　 ‹　拖动对比　›　 第四轮"][step]}
            </div>
          )}
          {step === 3 && (
            <>
              <div className="replay-glb">
                <ObjectView url={model} mode={mode} angle={0} auto={play || auto} />
              </div>
              <div className="studio-controls">
                {["纹饰", "白模", "线框"].map((label, i) => (
                  <button
                    key={label}
                    aria-pressed={mode === i}
                    onClick={() => {
                      run(false);
                      show(i);
                    }}
                  >
                    {label}
                  </button>
                ))}
                <button
                  aria-pressed={auto || play}
                  onClick={() => {
                    spin(!(auto || play));
                    run(false);
                  }}
                >
                  旋转
                </button>
              </div>
            </>
          )}
          {step === 4 && (
            <div className={"angles" + (zoom >= 0 ? " enlarged" : "")}>
              {views.map(
                (src, i) =>
                  (zoom < 0 || zoom === i) && (
                    <button
                      key={src}
                      aria-label={zoom < 0 ? labels[i] : "返回四视角"}
                      onClick={() => {
                        run(false);
                        focus(zoom === i ? -1 : i);
                      }}
                    >
                      <img alt={labels[i]} src={src} />
                      {zoom < 0 ? labels[i] : "返回四视角"}
                    </button>
                  ),
              )}
            </div>
          )}
        </div>
        <aside className="studio-side">
          <h2>
            <small>贰</small>重建记录
          </h2>
          <div className="steps">
            {steps.map(([title], i) => (
              <button key={title} onClick={() => select(i)} aria-pressed={i === step}>
                <i aria-hidden="true">{step > i ? "✓" : "0" + (i + 1)}</i>
                {title}
              </button>
            ))}
          </div>
          <div className="diagnosis" aria-live="polite">
            <strong>{["正面观察", "瓶口封闭", "内腔已打开", "本机生成结果", "从多个角度观察"][step]}</strong>
            <p>{steps[step][2]}</p>
          </div>
          {step >= 3 && (
            <a download="双耳瓶-本机复跑.glb" href={model}>
              {report.faces.toLocaleString("en-US")} 面　·　下载 GLB ↓
            </a>
          )}
        </aside>
      </div>
      <details className="mt-5 rounded-xl border border-ink/10 p-4">
        <summary className="cursor-pointer">本机复跑日志　 /　智能体离线任务</summary>
        {report.steps.map((s) => (
          <p className="mt-3" key={s.stage}>
            <b>{s.stage}</b>　{s.summary}
          </p>
        ))}
        <p className="mt-3">本次运行使用几何检查。背面纹饰由单张正面照片推断，局部有拉伸。</p>
      </details>
    </div>
  );
}
