import { launch, root, base } from "./v6-browser.mjs";
import fs from "node:fs";
import assert from "node:assert/strict";
const out = root + "/video/remotion/public/v8/generated/";
fs.mkdirSync(out, { recursive: true });
const browser = await launch();
try {
  const p = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.6 });
  p.setDefaultTimeout(12000);
  p.on("pageerror", (e) => console.log(e.message));
  const click = (name) => p.getByRole("button", { name, exact: true }).click();
  const coords = async (name) => {
    let r = await p.getByRole("button", { name, exact: true }).boundingBox();
    console.log(name, r.x + r.width / 2, r.y + r.height / 2);
  };
  const shot = async (name, t = 350) => {
    await p.waitForTimeout(t);
    await p.screenshot({ path: out + name + ".jpg", quality: 97, animations: "disabled" });
  };
  await p.goto(base + "/studio");
  await p.waitForSelector(".studio-stage canvas");
  await p.evaluate(() => document.fonts.ready);
  if (!process.argv.includes("sketch")) {
    await shot("studio", 740);
    await coords("从照片重建");
    await coords("线框");
    await coords("白模");
    await coords("纹饰");
    await click("线框");
    await shot("wire");
    await click("白模");
    await shot("clay");
    await click("纹饰");
    await shot("color");
    const waiting = p.waitForResponse((r) => r.url().endsWith("/profiles/reconstruct"));
    await click("从照片重建");
    const res = await (await waiting).json();
    assert.ok(res.modelUrl);
    fs.writeFileSync(out + "profile.json", JSON.stringify(res.profile.outerProfile));
    await p.getByText("下载三维模型").waitFor();
    await click("白模");
    await shot("computed", 550);
    await click("自然语言");
    const text = "青白釉玉壶春瓶，小口长颈，垂腹";
    for (let i = 1; i <= text.length; i++) {
      await p.getByRole("textbox").fill(text.slice(0, i));
      await shot("type" + i, 85);
    }
    await shot("jade");
    await click("语音描述");
    await click("试用示例转写");
    await shot("voice", 600);
    await click("实测尺寸");
    await shot("size");
  }
  await click("自然语言");
  await p.getByRole("textbox").fill("青白釉玉壶春瓶，小口长颈，垂腹");
  await click("轮廓草图");
  const svg = p.locator("svg.cursor-crosshair");
  const b = await svg.boundingBox();
  console.log("sketch", b);
  // Replay a hand-drawn study using 19 checkpoints from the Song vase silhouette.
  const profile = JSON.parse(fs.readFileSync(root + "/video/remotion/src/v6/outlines.json"))[0];
  const pts = [
    ...[127, 124, 120, 118, 114, 110, 104, 99, 92, 82, 73, 62, 50, 38, 27, 16, 8, 4, 0].map((i) => {
      const [r, h] = profile[i];
      return [100 + Math.round(r * 8.8), Math.round(275 - h * 8.8)];
    }),
  ];
  const cursor = [];
  for (let i = 0; i <= (pts.length - 1) * 4; i++) {
    const k = Math.min(pts.length - 2, Math.floor(i / 4)),
      r = i / 4 - k;
    const [x, y] = pts[k].map((v, j) => v * (1 - r) + pts[k + 1][j] * r);
    const pos = [b.x + b.width / 2 + ((x - 100) * b.height) / 290, b.y + (y * b.height) / 290];
    cursor.push(pos);
    await p.mouse.move(...pos);
    if (!i) await p.mouse.down();
    if (!process.argv.includes("fast")) await shot("pen" + i, 14);
  }
  fs.writeFileSync(out + "cursor.json", JSON.stringify(cursor));
  await p.mouse.up();
  await coords("以形搜形");
  await shot("sketch", 650);
  const searching = p.waitForResponse((r) => r.url().endsWith("/profiles/search"));
  await click("以形搜形");
  const matches = await (await searching).json();
  console.log("match", matches.matches?.map((o) => [o.id, o.name, o.similarity]) ?? matches);
  fs.writeFileSync(out + "matches.json", JSON.stringify(matches));
  await p.getByLabel("馆藏形制 PCA 散点图").waitFor({ timeout: 30000 });
  await p.getByText("工作台轮廓 · 相似馆藏").waitFor();
  await shot("found", 1400);
  await p.evaluate(() => window.scrollBy(0, 214));
  await shot("atlas", 520);
  if (matches.matches.find((o) => o.id === "cma-119681")) {
    const el = p.locator("button").filter({ hasText: "梅瓶：磁州窑" }).first();
    const loc = await el.boundingBox();
    console.log("song", loc.x + loc.width / 2, loc.y + loc.height / 2);
    await el.click();
    await p.mouse.move(0, 0);
    await p.waitForURL("**/shape-space?item=cma-119681");
    await shot("matchSong", 1250);
    await p.evaluate(() => window.scrollTo(0, 0));
    await shot("matchHead", 450);
  }
} finally {
  await browser.close();
}
