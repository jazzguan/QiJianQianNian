import {chromium} from 'playwright';
import path from 'node:path';

const ROOT = 'D:\\软创赛\\QiJianQianNian\\video';
const OUT = path.join(ROOT, 'analysis');
const pages = (process.argv[2] || 'library,timeline,ai-explain,learning,shape-space,reconstruction').split(',');
const browser = await chromium.launch({headless: true, args: ['--use-gl=angle', '--enable-webgl', '--ignore-gpu-blocklist']});
const ctx = await browser.newContext({viewport: {width: 1920, height: 1080}, storageState: path.join(ROOT, 'raw', 'state.json')});
const page = await ctx.newPage();
for (const p of pages) {
  await page.goto('http://localhost:5173/' + p, {waitUntil: 'load'});
  await page.waitForTimeout(p === 'reconstruction' ? 5000 : 3500);
  await page.screenshot({path: path.join(OUT, `page_${p.replace(/\//g, '_')}.png`)});
  console.log('shot', p);
}
await browser.close();
