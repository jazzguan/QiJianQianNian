import { launch, root } from "./v6-browser.mjs";
import fs from "node:fs";
import path from "node:path";
import { createServer } from "node:http";
const base = path.join(root, "video/remotion/public");
const gallery = process.argv.includes("--gallery");
const dir = path.join(base, gallery ? "v11/generated" : "v10/generated");
fs.mkdirSync(dir, { recursive: true });
if (gallery) fs.copyFileSync(path.join(root,"仓库/7/art5115820304.jpg"),path.join(dir,"input.jpg"));
const paths = {
  "/three.js": [
    path.join(root, "node_modules/three/build/three.module.js"),
    "text/javascript",
  ],
  "/three.core.js": [
    path.join(root, "node_modules/three/build/three.core.js"),
    "text/javascript",
  ],
  "/loaders/GLTFLoader.js": [
    path.join(root, "node_modules/three/examples/jsm/loaders/GLTFLoader.js"),
    "text/javascript",
  ],
  "/utils/BufferGeometryUtils.js": [
    path.join(
      root,
      "node_modules/three/examples/jsm/utils/BufferGeometryUtils.js",
    ),
    "text/javascript",
  ],
  "/book.js": [path.join(root, "video/tools/v10-scene.js"), "text/javascript"],
  "/vase.glb": [
    path.join(base, "models/hero-meiping.glb"),
    "model/gltf-binary",
  ],
  "/serif.ttf": [path.join(base, "fonts/NotoSerifSC.ttf"), "font/ttf"],
  "/flower.jpg": [path.join(base, "photos/meiping-macro.jpg"), "image/jpeg"],
};
const server = createServer((req, res) => {
  if (req.url === "/") {
    res.setHeader("Content-Type", "text/html");
    res.end(
      '<meta charset="utf-8"><script type="importmap">{"imports":{"three":"/three.js"}}</script><script type="module" src="/book.js"></script>',
    );
    return;
  }
  const entry = paths[req.url];
  if (!entry || !fs.existsSync(entry[0])) {
    res.writeHead(404);
    res.end();
    return;
  }
  res.setHeader("Content-Type", entry[1]);
  fs.createReadStream(entry[0]).pipe(res);
});
await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
const b = await launch();
try {
  const page = await b.newPage();
  page.on("pageerror", (e) => console.error(e.message));
  page.on("console", (m) => {
    if (m.type() === "error") console.error(m.text());
  });
  await page.goto("http://127.0.0.1:" + server.address().port + "/");
  await page.waitForFunction(() => !!window.paintBook, null, {
    timeout: 45000,
  });
  const selected = process.argv.slice(2).filter(v => v !== "--gallery").map(Number);
  const list = gallery ? Array.from({length:325},(_,i)=>i) : selected.length
    ? selected
    : [...Array.from({ length: 534 }, (_, i) => i), 535, 536, 534];
  for (const i of list) {
    const frame = await page.evaluate(([i,spin]) => window.paintBook(spin ? 536 : i, spin ? i : 0), [i,gallery]);
    fs.writeFileSync(
      path.join(dir, gallery ? "spin" + i + ".png" : i === 536 ? "vessel.png" : "page" + i + ".jpg"),
      Buffer.from(frame.split(",")[1], "base64"),
    );
    if (selected.length || i % 60 === 0) console.log("book", i);
  }
} finally {
  await b.close();
  server.close();
}
