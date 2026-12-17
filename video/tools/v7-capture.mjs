import { launch, base, root } from "./v6-browser.mjs";
import fs from "node:fs";
import assert from "node:assert/strict";
const out = root + "/video/remotion/public/v7/generated/";
fs.mkdirSync(out, { recursive: true });
const browser = await launch();
try {
  const p = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  const button = (name) => p.getByRole("button", { name, exact: true });
  const click = (name) => button(name).click();
  const capture = async (name, delay = 200) => {
    await p.mouse.move(4, 4);
    await p.waitForTimeout(delay);
    await p.screenshot({ path: out + name + ".jpg", quality: 98, animations: "disabled" });
  };
  const log = async (name) => {
    const b = await button(name).boundingBox();
    console.log(name, Math.round(b.x + b.width / 2), Math.round(b.y + b.height / 2));
  };
  await p.goto(base + "/studio");
  await p.waitForSelector(".studio-stage canvas");
  await p.evaluate(() => document.fonts.ready);
  await capture("studio", 1000);
  await log("智能体重建");
  await click("智能体重建");
  await capture("intro", 850);
  await log("播放实验记录");
  console.log("box", await p.locator(".replay-stage").boundingBox());
  await click("播放实验记录");
  await capture("play");
  await click("暂停回放");
  for (const name of ["原照建形", "检查瓶口", "沿瓶颈开腔", "重新生成", "四视角复核"]) await log(name);
  await click("检查瓶口");
  await capture("issue");
  await click("沿瓶颈开腔");
  const slider = p.getByLabel("拖动对比瓶口");
  const box = await slider.boundingBox();
  console.log("slider", box);
  await capture("split");
  for (let i = 0; i <= 40; i++) {
    const value = Math.round(3 + (94 * i) / 40);
    await slider.evaluate((el, v) => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v);
      el.dispatchEvent(new Event("input", { bubbles: true }));
    }, value);
    await capture("drag" + i, 24);
  }
  for (const [label, value] of [
    ["left", 0],
    ["right", 100],
  ]) {
    await slider.evaluate((el, v) => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, v);
      el.dispatchEvent(new Event("input", { bubbles: true }));
    }, value);
    assert.equal(await slider.inputValue(), String(value));
    await capture(label);
  }
  await click("重新生成");
  await p.waitForSelector(".replay-stage canvas");
  await capture("actual", 800);
  for (const [title, n] of [
    ["白模", "clay"],
    ["线框", "wire"],
    ["纹饰", "texture"],
  ]) {
    await log(title);
    await click(title);
    await capture(n, 520);
  }
  await click("四视角复核");
  await capture("quad", 520);
  await click("俯视");
  await capture("top");
  await click("返回四视角");
  await click("＋ 新建重建任务");
  await click("← 查看双耳瓶实验回放");
  await p.setViewportSize({ width: 390, height: 844 });
  await click("沿瓶颈开腔");
  await capture("phone");
  assert.equal(await p.evaluate(() => document.documentElement.scrollWidth), 390);
  assert.deepEqual(errors, []);
  console.log("ok");
} finally {
  await browser.close();
}
