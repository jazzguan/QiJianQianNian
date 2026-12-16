import {chromium} from 'playwright';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const BASE = 'http://localhost:5173';
const ROOT = 'D:\\软创赛\\QiJianQianNian\\video';
const RAW = path.join(ROOT, 'raw');
const OUT = path.join(ROOT, 'remotion', 'public', 'demo');
const FFMPEG = 'C:\\Users\\29026\\AppData\\Local\\Doubao\\User Data\\sandbox_runtime\\bases\\443d029cf52a32ab98529bf54f395ce1\\python\\Lib\\site-packages\\imageio_ffmpeg\\binaries\\ffmpeg-win-x86_64-v9.0.2.exe';
const sleep = (p, ms) => p.waitForTimeout(ms);
const log = (...a) => console.log('[rec2]', ...a);

async function dragCanvas(page, dx = 300, steps = 36) {
  const c = page.locator('canvas').first();
  try {
    await c.waitFor({state: 'visible', timeout: 8000});
    const b = await c.boundingBox(); if (!b) return;
    const cx = b.x + b.width / 2, cy = b.y + b.height / 2;
    await page.mouse.move(cx, cy); await page.mouse.down();
    for (let i = 1; i <= steps; i++) { await page.mouse.move(cx + dx * i / steps, cy + Math.sin(i / 6) * 12, {steps: 2}); await page.waitForTimeout(28); }
    await page.mouse.up();
  } catch (e) { log('drag skip', e.message); }
}

const browser = await chromium.launch({headless: true, args: ['--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist']});

async function record(name, fn) {
  const ctx = await browser.newContext({viewport: {width: 1920, height: 1080}, storageState: path.join(RAW, 'state.json'), recordVideo: {dir: RAW, size: {width: 1920, height: 1080}}});
  const page = await ctx.newPage();
  try { await fn(page); } catch (e) { log(name, 'ERR', e.message); }
  await sleep(page, 700);
  const video = page.video(); await page.close();
  const vp = await video.path(); await ctx.close();
  const webm = path.join(RAW, name + '.webm'); fs.renameSync(vp, webm);
  const mp4 = path.join(OUT, name + '.mp4');
  execFileSync(FFMPEG, ['-y', '-i', webm, '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', '30', '-an', mp4], {stdio: 'ignore'});
  log(name, 'done');
}

// 我的重建：展开记录 → 点开 Agent 工作台（流水线+雷达）
await record('models', async (p) => {
  await p.goto(BASE + '/reconstruction', {waitUntil: 'load'});
  await sleep(p, 3200);
  await p.locator('summary:has-text("智能体重建记录")').click().catch(() => {});
  await sleep(p, 1200);
  await p.locator('button[aria-pressed]').first().click().catch(() => {});
  await sleep(p, 4200);
  await dragCanvas(p, 300, 34); await sleep(p, 1000);
  await p.mouse.wheel(0, 700); await sleep(p, 1800);
  await p.mouse.wheel(0, 500); await sleep(p, 1800);
  await p.mouse.wheel(0, 400); await sleep(p, 1600);
});

// 学习中心：统计 → 答题 → 反馈 → 进度
await record('learning', async (p) => {
  await p.goto(BASE + '/learning', {waitUntil: 'load'});
  await sleep(p, 3200);
  await p.locator('[aria-label="选择任务"]').first().selectOption({index: 1}).catch(() => {});
  await sleep(p, 1700);
  await p.locator('button').filter({hasText: /^(唐|宋|元|明|清)$/}).first().click().catch(() => {});
  await sleep(p, 2800);
  await p.mouse.wheel(0, 350); await sleep(p, 1600);
});

await browser.close();
log('DONE');