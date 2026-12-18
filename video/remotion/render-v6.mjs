import { bundle } from "@remotion/bundler";
import { selectComposition, renderMedia, renderStill } from "@remotion/renderer";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";
const version = ["v13","v12","v11","v10","v9","v8","v7"].find(v=>process.argv.includes("--"+v)) ?? "v6";
const bookEdition = ["v10","v11","v12","v13"].includes(version);
const total = 5284;
process.chdir(path.dirname(fileURLToPath(import.meta.url)));
const plan = JSON.parse(fs.readFileSync("./src/" + (bookEdition ? "v10" : version) + "/plan.json", "utf8"));
const dir = path.resolve("../frames/" + version),
  out = path.resolve("../out/" + version);
for (const p of [dir, out]) fs.mkdirSync(p, { recursive: true });
const ff = process.env.FFMPEG || "ffmpeg";
const cmd = (...args) =>
  execFileSync(ff, ["-xerror", "-loglevel", "error", "-y", ...args], { stdio: "inherit" });
const args = process.argv.slice(2).filter((arg) => arg !== "--"+version);
const chapters = plan.map(([name, start], i) => ({ name, start, len: (plan[i + 1]?.[1] ?? total) - start }));
const music = "public/audio/bgm.wav";
const mux = (input, start, n, output) =>
  cmd(
    ...input,
    "-ss",
    String(start / 30),
    "-i",
    music,
    "-map",
    "0:v",
    "-map",
    "1:a",
    "-c:v",
    "copy",
    "-c:a",
    "aac",
    "-b:a",
    "256k",
    "-t",
    String(n / 30),
    "-movflags",
    "+faststart",
    output,
  );
if (args.length !== 1 || args[0] !== "join") {
  const serveUrl = await bundle({ entryPoint: path.resolve("src/index.ts"), enableCaching: true });
  const opt = { serveUrl, id: "Film" + version.toUpperCase(), logLevel: "error" };
  const composition = await selectComposition(opt);
  if (args[0] === "check") {
    for (const f of args.slice(1).map(Number))
      await renderStill({
        ...opt,
        composition,
        frame: f,
        output: dir + "/f" + f + ".jpg",
        imageFormat: "jpeg",
        scale: 0.5,
      });
  } else
    for (const [i, { name, start, len }] of chapters.entries()) {
      if (args.length && !args.includes(String(i + 1))) continue;
      let last = 0;
      const file = dir + "/" + name + ".mp4";
      console.log(name, start, len);
      await renderMedia({
        ...opt,
        composition,
        frameRange: [start, start + len - 1],
        muted: true,
        codec: "h264",
        pixelFormat: "yuv420p",
        jpegQuality: 95,
        crf: 16,
        concurrency: bookEdition || ["v6","v9"].includes(version) ? 5 : 3,
        outputLocation: file,
        onProgress: (p) => {
          if (p.renderedFrames - last >= 250) {
            last = p.renderedFrames;
            console.log(name, last);
          }
        },
      });
      if (version !== "v9" && !bookEdition) mux(["-i", file], start, len, out + "/" + name + ".mp4");
      console.log(name, "ready");
    }
}
if (!args.length || args.includes("join")) {
  for (const { name } of chapters) fs.accessSync(dir + "/" + name + ".mp4");
  if(version==="v9" || bookEdition) for(const {name,start,len} of chapters)
    mux(["-i",dir+"/"+name+".mp4"],start,len,out+"/"+name+".mp4");
  fs.writeFileSync(dir + "/list.txt", chapters.map((c) => "file " + c.name + ".mp4").join("\n"));
  mux(
    ["-f", "concat", "-safe", "0", "-i", dir + "/list.txt"],
    0,
    total,
    path.resolve("../out/qijianqiannian_" + version + ".mp4"),
  );
}

// Export one continuous pair for reviewing the two reconstruction stories.
if(bookEdition && (!args.length || args.includes("join"))){
  for(const [first,last,key] of [[0,3,"opening"],[3,5,"reconstruction"]]){
    const list=dir+"/"+key+".txt";
    fs.writeFileSync(list,chapters.slice(first,last).map(c=>"file "+c.name+".mp4").join("\n"));
    mux(["-f","concat","-safe","0","-i",list],chapters[first].start,chapters[last].start-chapters[first].start,out+"/"+key+".mp4");
  }
}
if (["v8","v9"].includes(version) && (!args.length || args.includes("join"))) {
  const core = version==="v9" ? chapters.slice(4,6) : chapters.slice(2, 4);
  const prefix = version==="v9" ? "05-06" : "03-04";
  fs.writeFileSync(dir + "/core.txt", core.map(c => "file " + c.name + ".mp4").join("\n"));
  mux(["-f", "concat", "-safe", "0", "-i", dir + "/core.txt"], core[0].start, core[0].len + core[1].len, out + "/"+prefix+"-reconstruction.mp4");
}
