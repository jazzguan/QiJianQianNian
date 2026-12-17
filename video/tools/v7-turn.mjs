import { launch, base, root } from "./v6-browser.mjs";
import fs from "node:fs";
const out = root + "/video/remotion/public/v7/";
fs.mkdirSync(out + "generated", { recursive: true });
const browser = await launch();
try {
  const p = await browser.newPage();
  await p.goto(base + "/video/tools/v6-stage.html");
  await p.waitForFunction(() => !!window.turn);
  const render = async (name, pose) => {
    const data = await p.evaluate(
      ([pose, detail]) => window.turn(detail ? "stage" : "clay", 200, pose),
      [pose, name === "color" || name.startsWith("generated/")],
    );
    fs.writeFileSync(out + name + ".png", Buffer.from(data.split(",")[1], "base64"));
  };
  const ease = (t) => (1 - Math.cos(Math.PI * Math.max(0, Math.min(1, t)))) / 2;
  for (const [id, src] of [
    ["r", "replay"],
    ["m", "hero-meiping"],
  ]) {
    console.log(await p.evaluate((src) => window.loadVessel(src), src));
    if (id === "r") {
      await render("color", [0, 0.04, 4.74, 0]);
      for (const [name, yaw, pitch, d, y] of [
        ["front", 0, 0.04, 4.74, 0],
        ["side", Math.PI / 2, 0.04, 4.74, 0],
        ["back", Math.PI, 0.04, 4.74, 0],
        ["top", 0, 1.47, 2.88, 0],
      ])
        await render(name, [yaw, pitch, d, y]);
    }
    if (process.argv[2] === "views") continue;
    const draw = async (i) => {
      const t = i / 129,
        k = ease(t);
      const pose =
        id === "r"
          ? [0.32 - 0.56 * k, 0.76 - 0.69 * k, 2.55 + 2.41 * k, 0.595 * (1 - k)]
          : [-0.24 + 0.69 * k, 0.07 + 0.24 * k, 4.96 - 1.78 * k, 0.335 * k];
      await render("generated/" + id + i, pose);
    };
    for (const i of [0, 32, 64, 96, 129]) await draw(i);
    if (process.argv[2] !== "test")
      for (let i = 0; i < 130; i++) {
        if (i % 50 === 0) console.log(id, i);
        await draw(i);
      }
  }
} finally {
  await browser.close();
}
