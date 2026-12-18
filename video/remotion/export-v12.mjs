import { build } from "esbuild";
import { fileURLToPath } from "node:url";
import fs from "node:fs";
import { launch } from "../tools/v6-browser.mjs";
const story = process.argv.includes("--v13");
const dir = new URL(story ? "../out/v13/" : "../out/v12/", import.meta.url);
fs.mkdirSync(dir, { recursive: true });
const output = new URL("agent.html", dir);
const {
  outputFiles: [js],
} = await build({
  entryPoints: [fileURLToPath(new URL("src/v12/Player.tsx", import.meta.url))],
  bundle: true,
  minify: true,
  write: false,
  define: {
    "process.env.NODE_ENV": '"production"',
    STORY_EDITION: JSON.stringify(story),
  },
});
fs.writeFileSync(
  output,
  `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>器见千年 · 双耳瓶迭代记录</title>
<style>@font-face{font-family:"Noto Serif SC";font-weight:100 900;src:url("../../remotion/public/fonts/NotoSerifSC.ttf")}@font-face{font-family:"Noto Sans SC";font-weight:100 900;src:url("../../remotion/public/fonts/NotoSansSC.ttf")}body{margin:0;background:#172b26;overflow:hidden}button,input{cursor:pointer}</style>
<div id="root"></div><script>${js.text}</script></html>`,
);
const browser = await launch();
try {
  const p = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("requestfailed", (req) => errors.push(req.url()));
  p.setDefaultTimeout(6000);
  await p.goto(output.href);
  await p.getByText("播放任务", { exact: false }).click();
  await p.getByText("分离背景", { exact: true }).waitFor();
  await p
    .getByText(story ? "调用修复工具" : "自动修复", { exact: true })
    .click();
  await p.getByLabel("拖动对比瓶口").fill(story ? "323" : "356");
  await p.getByText("复检瓶口", { exact: true }).click();
  await p
    .getByText(story ? "查看整器示意" : "查看混元整器", { exact: false })
    .click();
  if (story) {
    await p.getByText("瓶口已修复", { exact: true }).waitFor();
    await p.evaluate(() =>
      Promise.all(Array.from(document.images, (img) => img.decode())),
    );
    await p.getByText("视觉质检", { exact: true }).click();
    await p.getByText("发现封口", { exact: true }).waitFor();
  } else await p.getByText("回看瓶口修复记录", { exact: false }).click();
  await p.evaluate(() =>
    Promise.all(Array.from(document.images, (img) => img.decode())),
  );
  if (errors.length) throw new Error(errors.join(","));
  console.log("Agent replay ready");
} finally {
  await browser.close();
}
