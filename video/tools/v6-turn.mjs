import { dir, launch, base } from "./v6-browser.mjs";
import fs from "node:fs";
const browser = await launch();
try {
  const p = await browser.newPage();
  p.on("pageerror", (e) => console.error(e.message));
  await p.goto(base + "/video/tools/v6-stage.html");
  await p.waitForFunction(() => !!window.turn);
  for (const [id, src, count] of [
    ["agent", "agent", 130],
    ["rose", "famille-rose", 261],
    ["blue", "hero-meiping", 392],
    ["jade", "celadon-vase", 131],
    ["song", "cma-119681", 130],
    ["ming", "cma-122443", 120],
  ]) {
    if (process.argv[2] && !["test", "--resume", id].includes(process.argv[2])) continue;
    console.log(id, await p.evaluate((src) => window.loadVessel(src), src));
    const n = process.argv[2] === "test" ? [0, 60, 121, 193] : Array.from({ length: count }, (_, k) => k);
    for (const i of n) {
      const f = dir + "/" + id + i + ".png";
      if (process.argv.includes("--resume") && fs.existsSync(f)) continue;
      const data = await p.evaluate(([id, i]) => window.turn(id, i), [id, i]);
      fs.writeFileSync(f, Buffer.from(data.split(",")[1], "base64"));
      if (i % 100 === 0) console.log(id, i);
    }
  }
} finally {
  await browser.close();
}
