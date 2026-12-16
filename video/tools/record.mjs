import {chromium} from 'playwright';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const BASE = 'http://localhost:5173';
const ROOT = 'D:\\软创赛\\QiJianQianNian\\video';
const RAW = path.join(ROOT, 'raw');
const OUT = path.join(ROOT, 'remotion', 'public', 'demo');
const FFMPEG = 'C:\\Users\\29026\\AppData\\Local\\Doubao\\User Data\\sandbox_runtime\\bases\\443d029cf52a32ab98529bf54f395ce1\\python\\Lib\\site-packages\\imageio_ffmpeg\\binaries\\ffmpeg-win-x86_64-v9.0.2.exe';
fs.mkdirSync(RAW, {recursive: true});
fs.mkdirSync(OUT, {recursive: true});

const sleep = (p, ms) => p.waitForTimeout(ms);
const log = (...a) => console.log('[rec]', ...a);

async function dragCanvas(page, dx = 320, steps = 40) {
  const c = page.locator('canvas').first();
  try {
    await c.waitFor({state: 'visible', timeout: 8000});
    const b = await c.boundingBox();
    if (!b) return;
    const cx = b.x + b.width / 2, cy = b.y + b.height / 2;
    await page.mouse.move(cx, cy);
    await page.mouse.down();
    for (let i = 1; i <= steps; i++) {
      await page.mouse.move(cx + (dx * i) / steps, cy + Math.sin(i / 6) * 14, {steps: 2});
      await page.waitForTimeout(28);
    }
    await page.mouse.up();
  } catch (e) {
    log('drag skip', e.message);
  }
}

const browser = await chromium.launch({headless: true, args: ['--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist']});

// 登录一次，保存会话
const loginCtx = await browser.newContext({viewport: {width: 1920, height: 1080}});
const lp = await loginCtx.newPage();
await lp.goto(BASE + '/auth', {waitUntil: 'networkidle'});
await lp.fill('input[autocomplete="username"]', '管锦泽');
await lp.fill('input[type="password"]', 'qjqn2026demo');
await lp.click('button.btn-gold:has-text("登录")');
await lp.waitForURL('**/learning', {timeout: 15000}).catch(() => {});
await sleep(lp, 1500);
const state = await loginCtx.storageState();
fs.writeFileSync(path.join(RAW, 'state.json'), JSON.stringify(state));
await loginCtx.close();
log('login ok');

async function record(name, fn) {
  const ctx = await browser.newContext({
    viewport: {width: 1920, height: 1080},
    storageState: path.join(RAW, 'state.json'),
    recordVideo: {dir: RAW, size: {width: 1920, height: 1080}},
  });
  const page = await ctx.newPage();
  page.on('pageerror', (e) => log(name, 'pageerror', e.message));
  try {
    await fn(page);
  } catch (e) {
    log(name, 'ERR', e.message);
  }
  await sleep(page, 800);
  const video = page.video();
  await page.close();
  const vp = await video.path();
  await ctx.close();
  const webm = path.join(RAW, name + '.webm');
  fs.renameSync(vp, webm);
  const mp4 = path.join(OUT, name + '.mp4');
  execFileSync(FFMPEG, ['-y', '-i', webm, '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', '30', '-an', mp4], {stdio: 'ignore'});
  log(name, '->', mp4);
}

// 1 文物库 + 三维查看
await record('library', async (p) => {
  await p.goto(BASE + '/library', {waitUntil: 'networkidle'});
  await sleep(p, 2600);
  await p.mouse.wheel(0, 500); await sleep(p, 1400);
  await p.mouse.wheel(0, -500); await sleep(p, 900);
  const card = p.locator('a[href^="/library/"]').first();
  await card.click();
  await sleep(p, 3600);
  await dragCanvas(p, 360, 46); await sleep(p, 900);
  await dragCanvas(p, -240, 34); await sleep(p, 1200);
});

// 2 时间轴演化
await record('timeline', async (p) => {
  await p.goto(BASE + '/timeline', {waitUntil: 'networkidle'});
  await sleep(p, 3200);
  const slider = p.locator('[aria-label="拖动历史时间轴"]').first();
  try {
    const b = await slider.boundingBox();
    if (b) {
      for (const fx of [0.1, 0.35, 0.6, 0.85, 1.0]) {
        await p.mouse.move(b.x + b.width * fx, b.y + b.height / 2);
        await p.mouse.down(); await p.mouse.move(b.x + b.width * fx, b.y + b.height / 2, {steps: 6}); await p.mouse.up();
        await sleep(p, 1700);
      }
    }
  } catch (e) { log('timeline slider', e.message); }
  await dragCanvas(p, 260, 30); await sleep(p, 1200);
});

// 3 AI 讲解
await record('ai', async (p) => {
  await p.goto(BASE + '/ai-explain?artifact=cma-119681', {waitUntil: 'networkidle'});
  await sleep(p, 3600);
  for (const part of ['器口', '器身', '纹饰区域']) {
    await p.locator(`button:has-text("${part}")`).first().click().catch(() => {});
    await sleep(p, 1900);
  }
  await dragCanvas(p, 280, 32); await sleep(p, 800);
  await p.fill('textarea[placeholder*="输入关于"]', '这件梅瓶的器型有什么特点？');
  await sleep(p, 700);
  await p.locator('button.btn-gold').last().click().catch(() => {});
  await sleep(p, 13000);
});

// 4 我的重建 + 形制检索
await record('models', async (p) => {
  await p.goto(BASE + '/reconstruction', {waitUntil: 'networkidle'});
  await sleep(p, 3000);
  await p.locator('button[aria-pressed]').first().click().catch(() => {});
  await sleep(p, 3200);
  await p.mouse.wheel(0, 600); await sleep(p, 1600);
  await p.mouse.wheel(0, -300); await sleep(p, 1200);
  await p.goto(BASE + '/fingerprint', {waitUntil: 'networkidle'});
  await sleep(p, 2600);
  await p.locator('button.btn-gold').first().click().catch(() => {});
  await sleep(p, 3000);
});

// 5 学习中心
await record('learning', async (p) => {
  await p.goto(BASE + '/learning', {waitUntil: 'networkidle'});
  await sleep(p, 3000);
  const sel = p.locator('[aria-label="选择任务"]').first();
  await sel.selectOption({index: 1}).catch(() => {});
  await sleep(p, 1600);
  const opt = p.locator('button.btn-ghost, button').filter({hasText: /唐|宋|元|明|清/}).first();
  await opt.click().catch(() => {});
  await sleep(p, 2600);
  await p.mouse.wheel(0, 300); await sleep(p, 1400);
});

await browser.close();
log('ALL DONE');