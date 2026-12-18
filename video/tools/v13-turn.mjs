import { launch, root } from "./v6-browser.mjs";
import { createServer } from "node:http";
import fs from "node:fs";
import path from "node:path";
const out = path.join(root, "video/remotion/public/v13/generated");
fs.mkdirSync(out, { recursive: true });
const routes = {
  "/three.js": "node_modules/three/build/three.module.js",
  "/three.core.js": "node_modules/three/build/three.core.js",
  "/loaders/GLTFLoader.js":
    "node_modules/three/examples/jsm/loaders/GLTFLoader.js",
  "/utils/BufferGeometryUtils.js":
    "node_modules/three/examples/jsm/utils/BufferGeometryUtils.js",
  "/video/remotion/public/v7/rose.glb": "video/remotion/public/v7/rose.glb",
};
const html = fs
  .readFileSync(path.join(root, "video/tools/v6-stage.html"), "utf8")
  .replace(
    '<script type="module">',
    '<script type="importmap">{"imports":{"three":"/three.js","three/examples/jsm/":"/"}}</script><script type="module">',
  );
const server = createServer((req, res) => {
  if (req.url === "/") {
    res.setHeader("Content-Type", "text/html");
    return res.end(html);
  }
  const f = routes[req.url];
  if (!f) {
    res.writeHead(404);
    return res.end();
  }
  res.setHeader(
    "Content-Type",
    f.endsWith(".js") ? "text/javascript" : "model/gltf-binary",
  );
  fs.createReadStream(path.join(root, f)).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const browser = await launch();
try {
  const p = await browser.newPage();
  p.on("pageerror", (e) => console.error(e.message));
  await p.goto("http://127.0.0.1:" + server.address().port + "/");
  await p.waitForFunction(() => !!window.turn);
  await p.evaluate(() => window.loadVessel("replay"));
  const ease = (t) => (1 - Math.cos(Math.PI * Math.max(0, Math.min(1, t)))) / 2;
  const frames = process.argv.slice(2).map(Number);
  for (const t of frames.length
    ? frames
    : Array.from({ length: 131 }, (_, i) => i)) {
    // Back away before lowering the camera so that the foot stays in frame.
    const k = ease(t / 91),
      tilt = 1.535 - 1.44 * ease(t / 113);
    const pose = [
      0.42 - 0.65 * ease(t / 133),
      tilt,
      3.13 + 1.83 * k,
      .126 * ease((t - 6) / 38) * (1 - ease((t - 44) / 42)),
    ];
    const data = await p.evaluate(
      (pose) => window.turn("stage", 200, pose),
      pose,
    );
    fs.writeFileSync(
      path.join(out, "pull" + t + ".png"),
      Buffer.from(data.split(",")[1], "base64"),
    );
    if (t % 30 === 0) console.log("pull", t);
  }
} finally {
  await browser.close();
  server.close();
}
