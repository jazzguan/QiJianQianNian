import {chromium} from 'playwright';
import {execFileSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = 'D:\\软创赛\\QiJianQianNian\\video';
const RAW = path.join(ROOT, 'raw');
const OUT = path.join(ROOT, 'remotion', 'public', 'demo2');
const FFMPEG = 'C:\\Users\\29026\\AppData\\Local\\Doubao\\User Data\\sandbox_runtime\\bases\\443d029cf52a32ab98529bf54f395ce1\\python\\Lib\\site-packages\\imageio_ffmpeg\\binaries\\ffmpeg-win-x86_64-v9.0.2.exe';
fs.mkdirSync(OUT, {recursive: true});
const sleep = (p, ms) => p.waitForTimeout(ms);
const log = (...a) => console.log('[v3]', ...a);

async function dragCanvas(page, dx = 260, steps = 30) {
  const c = page.locator('canvas').first();
  try {
    await c.waitFor({state: 'visible', timeout: 8000});
    const b = await c.boundingBox(); if (!b) return;
    const cx = b.x + b.width / 2, cy = b.y + b.height / 2;
    await page.mouse.move(cx, cy); await page.mouse.down();
    for (let i = 1; i <= steps; i++) { await page.mouse.move(cx + dx * i / steps, cy + Math.sin(i / 6) * 10, {steps: 2}); await page.waitForTimeout(30); }
    await page.mouse.up();
  } catch (e) { log('drag skip', e.message); }
}

const browser = await chromium.launch({headless: true, args: ['--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist']});

async function record(name, fn) {
  const ctx = await browser.newContext({viewport: {width: 1920, height: 1080}, storageState: path.join(RAW, 'state.json'), recordVideo: {dir: RAW, size: {width: 1920, height: 1080}}});
  const page = await ctx.newPage();
  try { await fn(page); } catch (e) { log(name, 'ERR', e.message); }
  await sleep(page, 600);
  const video = page.video(); await page.close();
  const vp = await video.path(); await ctx.close();
  const webm = path.join(RAW, name + '.webm'); fs.renameSync(vp, webm);
  const mp4 = path.join(OUT, name + '.mp4');
  execFileSync(FFMPEG, ['-y', '-i', webm, '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', '30', '-an', mp4], {stdio: 'ignore'});
  log(name, 'done');
}

const only = process.argv[2];

if (!only || only === 'home') await record('home', async (page) => {
  await page.goto('http://localhost:5173/', {waitUntil: 'load'});
  await sleep(page, 5200);
  await dragCanvas(page, 220);
  await sleep(page, 2500);
});

if (!only || only === 'studio') await record('studio', async (page) => {
  await page.goto('http://localhost:5173/studio?autostart=1', {waitUntil: 'load'});
  await sleep(page, 15500);
  await page.getByRole('button', {name: '生成新版本'}).click({timeout: 8000}).catch(e => log('refine click', e.message));
  await sleep(page, 3600);
});

if (!only || only === 'modalities') await record('modalities', async (page) => {
  await page.goto('http://localhost:5173/studio', {waitUntil: 'load'});
  await sleep(page, 2600);
  await page.getByRole('button', {name: /自然语言/}).click({timeout: 8000});
  await sleep(page, 900);
  const ta = page.locator('textarea');
  await ta.fill('');
  await ta.pressSequentially('青白釉玉壶春瓶，小口长颈，垂腹', {delay: 80});
  await sleep(page, 1500);
  await page.getByRole('button', {name: '启动智能体流水线'}).click({timeout: 8000});
  await sleep(page, 2800);
  await page.getByRole('button', {name: /语音描述/}).click({timeout: 8000});
  await sleep(page, 900);
  await page.getByRole('button', {name: /开始录音/}).click({timeout: 8000});
  await sleep(page, 3600);
  await page.getByRole('button', {name: /轮廓草图/}).click({timeout: 8000});
  await sleep(page, 1200);
  const svg = page.locator('svg.cursor-crosshair');
  const bb = await svg.boundingBox();
  const P = [[100,32],[118,33],[122,42],[116,62],[130,92],[160,128],[176,160],[172,196],[152,236],[140,262],[146,268],[146,280],[100,280]];
  const px = (x, y) => [bb.x + x / 200 * bb.width, bb.y + y / 290 * bb.height];
  const path = [];
  for (let i = 0; i < P.length - 1; i++) for (let k = 0; k < 6; k++) { const t = k / 6; path.push(px(P[i][0] + (P[i+1][0]-P[i][0])*t, P[i][1] + (P[i+1][1]-P[i][1])*t)); }
  path.push(px(100, 280));
  await page.mouse.move(...path[0]); await page.mouse.down();
  for (const q of path) { await page.mouse.move(q[0], q[1]); await sleep(page, 22); }
  await page.mouse.up();
  await sleep(page, 1600);
  await page.getByRole('button', {name: '重新运行'}).click({timeout: 8000});
  await sleep(page, 3400);
});
if (!only || only === 'library') await record('library', async (page) => {
  await page.goto('http://localhost:5173/library', {waitUntil: 'load'});
  await sleep(page, 2600);
  await page.mouse.wheel(0, 260); await sleep(page, 900);
  const cards = page.locator('a[href^="/library/"]');
  const n = Math.min(await cards.count(), 8);
  const picks = n >= 4 ? [1, 3, 5] : [0, 1, 2].filter((i) => i < n);
  for (const i of picks) {
    await cards.nth(i).click({timeout: 8000});
    await sleep(page, 5200);
    await page.mouse.move(900, 500); await page.mouse.down(); await page.mouse.move(1050, 520, {steps: 18}); await page.mouse.up();
    await sleep(page, 1200);
    await page.goBack();
    await sleep(page, 1500);
  }
});
if (!only || only === 'timeline') await record('timeline', async (page) => {
  await page.goto('http://localhost:5173/timeline', {waitUntil: 'load'});
  await sleep(page, 2600);
  const slider = page.getByLabel('拖动历史时间轴');
  const bb = await slider.boundingBox();
  const y = bb.y + bb.height / 2;
  const track = async (from, to, steps, dt) => {
    await page.mouse.move(bb.x + bb.width * from, y); await page.mouse.down();
    for (let i = 1; i <= steps; i++) { await page.mouse.move(bb.x + bb.width * (from + (to - from) * i / steps), y); await sleep(page, dt); }
    await page.mouse.up();
  };
  await sleep(page, 600);
  await track(0, 0.5, 24, 70); await sleep(page, 700);
  await track(0.5, 1.0, 24, 70); await sleep(page, 700);
  await track(1.0, 2.0, 30, 60); await sleep(page, 700);
  await track(2.0, 3.0, 30, 60); await sleep(page, 900);
});
if (!only || only === 'ai') await record('ai', async (page) => {
  await page.goto('http://localhost:5173/ai-explain', {waitUntil: 'load'});
  await sleep(page, 4000);
  await page.mouse.wheel(0, 260); await sleep(page, 2800);
});

if (!only || only === 'learning') await record('learning', async (page) => {
  await page.goto('http://localhost:5173/learning', {waitUntil: 'load'});
  await sleep(page, 4500);
});

await browser.close();
