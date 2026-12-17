import { launch, base, dir } from "./v6-browser.mjs";
import fs from "node:fs";
const browser = await launch();
try {
  const p = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.33 });
  p.on("pageerror", (e) => console.error("JS", e.message.slice(0, 150)));
  p.setDefaultTimeout(14000);
  const sleep = (ms) => p.waitForTimeout(ms);
  const shot = async (n, ms = 470) => {
    await sleep(ms);
    await p.screenshot({ path: dir + "/" + n + ".jpg", quality: 95, animations: "disabled" });
  };
  const go = async (route) => {
    await p.goto(base + route);
    await p.evaluate(() => document.fonts.ready);
  };
  const click = async (name) => p.getByRole("button", { name, exact: true }).first().click();
  const group = process.argv[2];
  if (!group || group === "studio") {
    await go("/studio");
    await p.waitForSelector("canvas");
    await shot("studio", 1000);
    const waiting = p.waitForResponse((r) => r.url().endsWith("/profiles/reconstruct"));
    await click("从照片重建");
    const res = await (await waiting).json();
    console.log(
      "profile",
      res.profile?.measurements,
      res.search?.matches.map((i) => i.name),
    );
    await p.getByText("下载三维模型").waitFor();
    await shot("rebuilt", 850);
    await click("白模");
    await shot("white");
    await click("线框");
    await shot("wire");
    await click("证据");
    await shot("evidence");
    await click("侧面");
    await shot("eside");
    await click("纹饰");
    await shot("side");
    await click("正面");
    await shot("front");
    const a = await p.locator(".studio-stage canvas").boundingBox();
    const drag = async (prefix, dx, dy, n) => {
      const x = a.x + a.width * 0.63,
        y = a.y + a.height * 0.43;
      await p.mouse.move(x, y);
      await p.mouse.down();
      for (let i = 0; i < n; i++) {
        const u = 0.5 - 0.5 * Math.cos((i / (n - 1)) * Math.PI);
        await p.mouse.move(x + dx * u, y + dy * u);
        await shot(prefix + i, 18);
      }
      await p.mouse.up();
    };
    await drag("orb", -232, 85, 64);
    await click("证据");
    await shot("evrot");
    await click("自然语言");
    await shot("text");
    const desc = "青白釉玉壶春瓶，小口长颈，垂腹";
    for (let i = 1; i <= desc.length; i++) {
      await p.getByRole("textbox").fill(desc.slice(0, i));
      await shot("type" + i, 90);
    }
    await shot("jadeText", 520);
    await click("语音描述");
    await click("试用示例转写");
    await shot("voice", 840);
    await click("自然语言");
    await p.getByRole("textbox").fill(desc);
    await click("轮廓草图");
    await shot("draw");
    const b = await p.locator("svg.cursor-crosshair").boundingBox();
    const points = [
      [100, 14],
      [126, 14],
      [120, 32],
      [116, 57],
      [119, 88],
      [137, 118],
      [166, 143],
      [185, 173],
      [187, 197],
      [177, 220],
      [154, 244],
      [144, 259],
      [146, 277],
      [100, 277],
    ];
    for (let i = 0; i <= 52; i++) {
      const k = Math.min(12, Math.floor(i / 4)),
        t = i / 4 - k;
      const xy = points[k].map((v, j) => v + (points[k + 1][j] - v) * t);
      await p.mouse.move(b.x + b.width / 2 + ((xy[0] - 100) * b.height) / 290, b.y + (xy[1] * b.height) / 290);
      if (!i) await p.mouse.down();
      await shot("pen" + i, 12);
    }
    await p.mouse.up();
    await shot("sketch", 900);
    await click("实测尺寸");
    await shot("size");
    console.log("studio done");
  }
  if (!group || group === "tour") {
    await go("/");
    await p.waitForSelector("canvas");
    await shot("home", 2400);
    await go("/library");
    await p.waitForSelector('a[href^="/library/"] img');
    await shot("library", 850);
    await go("/library/cma-119681");
    await p.waitForSelector("canvas");
    await shot("detail", 1500);
    await go("/shape-space?item=cma-119681");
    await p.getByLabel("馆藏形制 PCA 散点图").waitFor({ timeout: 35000 });
    await shot("map", 2200);
    await p.evaluate(() => window.scrollBy(0, 245));
    await shot("mapBottom", 500);
    await go("/ai-explain?artifact=cma-119681");
    await p
      .getByText(/图像观察/)
      .first()
      .waitFor();
    await shot("explain", 1050);
    await p.evaluate(() => window.scrollBy(0, 229));
    console.log("ai", (await p.locator("main button").allTextContents()).slice(0, 14));
    for (const [part, label] of [
      ["器口", "mouth"],
      ["器颈", "neck"],
      ["纹饰区域", "deco"],
    ]) {
      const el = p.getByRole("button", { name: part, exact: true });
      if (await el.count()) {
        await el.first().click();
        await shot(label, 830);
      }
    }
    await go("/timeline");
    await p.waitForSelector("canvas");
    const track = p.getByLabel("拖动历史时间轴");
    await p.evaluate(() => window.scrollBy(0, 236));
    await sleep(1400);
    const r = await track.boundingBox();
    await p.mouse.move(r.x + 7, r.y + r.height / 2);
    await p.mouse.down();
    for (let i = 0; i <= 112; i++) {
      const u = i / 112,
        v = (Math.floor(u * 4) + 0.5 - 0.5 * Math.cos(Math.PI * ((u * 4) % 1))) / 4;
      await p.mouse.move(r.x + 7 + v * (r.width - 14), r.y + r.height / 2);
      await shot("time" + i, 16);
    }
    await p.mouse.up();
    console.log("tour done");
  }
} finally {
  await browser.close();
}
