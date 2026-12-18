import { launch, root } from "./v6-browser.mjs";
import { createServer } from "vite";
import fs from "node:fs";
const dir = root + "/video/remotion/public/v9/generated/";
fs.mkdirSync(dir, { recursive: true });
const server = await createServer({
  root,
  cacheDir: "video/frames/v9/.vite",
  server: { host: "127.0.0.1", port: 5921, open: false, watch: null },
  optimizeDeps: { entries: ["index.html", "video/tools/v9-input.html"] },
});
await server.listen();
const url = server.resolvedUrls.local[0];
console.log(url);
const browser = await launch();
try {
  const p = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1.5,
  });
  p.setDefaultTimeout(90000);
  p.on("response", (r) => {
    if (r.status() >= 400) console.log(r.status(), r.url().slice(0, 100));
  });
  await p.route("**/*", (route) =>
    route.request().url().startsWith(url) ? route.continue() : route.abort(),
  );
  p.on("pageerror", (e) => console.log(e.message.slice(0, 160)));
  const pick = async (photo, name) => {
    await p
      .locator("input[type=file]")
      .first()
      .setInputFiles({
        name,
        mimeType: "image/jpeg",
        buffer: fs.readFileSync(root + "/" + photo),
      });
    await p.waitForTimeout(750);
    await p.evaluate(() => document.fonts.ready);
  };
  // Capture only the local input and photo checks, no account or reconstruction request.
  await p.goto(url + "video/tools/v9-input.html");
  const panel = p.locator("#panel");
  await panel.locator("input").first().waitFor({ state: "attached" });
  await p.evaluate(() => document.fonts.ready);
  await panel.screenshot({ path: dir + "upload.jpg", quality: 96 });
  await pick("仓库/7/art5115820304.jpg", "粉彩双耳瓶.jpg");
  await p.waitForTimeout(900);
  await panel.screenshot({ path: dir + "rose.jpg", quality: 96 });
  console.log("upload panel ready");
  await p.goto(url + "studio", { waitUntil: "domcontentloaded" });
  await p.waitForSelector(".studio-photo");
  await pick(
    "video/remotion/public/photos/hero-meiping-clean.jpg",
    "青花梅瓶.jpg",
  );
  await p.screenshot({
    path: dir + "selected.jpg",
    quality: 97,
    animations: "disabled",
  });
  console.log("photo ready");
} catch (e) {
  console.error(e);
  process.exitCode = 1;
} finally {
  await browser.close();
  await server.close();
}
