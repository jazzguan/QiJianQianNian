import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
export const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
export const dir = path.join(root, "video/remotion/public/v6/generated");
fs.mkdirSync(dir, { recursive: true });
export const base = process.env.SITE || "http://127.0.0.1:5173";
const chrome = path.join(root, "video/remotion/node_modules/.remotion/chrome-headless-shell");
const exe = fs.readdirSync(chrome, { recursive: true }).find((n) => n.endsWith("chrome-headless-shell.exe"));
export const launch = () =>
  chromium.launch({
    executablePath: exe ? path.join(chrome, exe) : undefined,
    headless: true,
    args: ["--use-gl=angle", "--enable-webgl", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader"],
  });
