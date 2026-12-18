import React, { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import { Replay } from "./Replay";
const dir = "../../remotion/public/";
declare const STORY_EDITION: boolean;
const story = typeof STORY_EDITION !== "undefined" && STORY_EDITION;
function Player() {
  const [t, set] = useState(0),
    [playing, play] = useState(false);
  const seek = (s: number) => {
    play(false);
    set(s);
  };
  const toggle = () => {
    if (t >= 545) set(0);
    play(!playing);
  };
  useEffect(() => {
    const resize = () => {
      document.documentElement.style.setProperty(
        "--zoom",
        String(Math.min(innerWidth / 1920, innerHeight / 1080)),
      );
    };
    resize();
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    if (!playing) return;
    const start = performance.now(),
      origin = t;
    let id = 0;
    const tick = () => {
      const current = Math.min(
        545,
        origin + Math.floor((performance.now() - start) * 0.03),
      );
      set(current);
      if (current === 545) play(false);
      else id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [playing]);
  return (
    <div
      style={{
        position: "absolute",
        left: "50%",
        top: "50%",
        width: 1920,
        height: 1080,
        transform: "translate(-50%,-50%) scale(var(--zoom))",
      }}
    >
      <Replay
        story={story}
        t={t}
        playing={playing}
        image={(path, style) => <img style={style} src={dir + path} alt="" />}
        toggle={toggle}
        seek={seek}
      />
      <div
        style={{
          position: "absolute",
          top: 932,
          left: 78,
          width: 1764,
          fontSize: 28,
          color: "#23483f",
          fontFamily: "Noto Sans SC",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between" }}>
          <span>
            {story
              ? "点击迭代记录查看步骤，拖动滑块对照瓶口。整器示意使用同一原照的独立展示模型。"
              : "点击迭代记录查看步骤，拖动滑块对照瓶口。混元整器来自另一项任务。"}
          </span>
          <button className="trace-btn" onClick={() => seek(545)}>
            {story ? "查看整器示意 →" : "查看混元整器 →"}
          </button>
        </div>
        <input
          style={{ width: "100%", accentColor: "#236357", marginTop: 30 }}
          type="range"
          min="0"
          max="545"
          value={t}
          aria-label="回放进度"
          onChange={(e) => seek(Number(e.target.value))}
        />
      </div>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<Player />);
