import { launch, base, root } from "./v6-browser.mjs";
import fs from "node:fs";
const out = root + "/video/remotion/public/v8/generated/";
const browser = await launch();
try {
  const p = await browser.newPage();
  p.on("pageerror", (e) => console.log(e.message));
  await p.goto(base + "/video/tools/v8-lathe.html");
  await p.waitForFunction(() => !!window.draw);
  for (const [key, count] of [
    ["spin", 130],
    ["rim", 96],
  ]) {
    if (process.argv[2] && process.argv[2] !== key) continue;
    for (let i = 0; i < count; i++) {
      const png = await p.evaluate(([key, i]) => window.draw(key, i), [key, i]);
      fs.writeFileSync(out + key + i + ".png", Buffer.from(png.split(",")[1], "base64"));
    }
    console.log(key, count);
  }
} finally {
  await browser.close();
}
