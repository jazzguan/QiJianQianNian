import {launch,base,dir,root} from './v6-browser.mjs'
import assert from 'node:assert/strict'
import path from 'node:path'
const browser=await launch()
try{
const p=await browser.newPage({viewport:{width:1440,height:900}})
const errors=[]
p.on('pageerror',e=>errors.push(e.message))
const shot=async n=>{await p.waitForTimeout(600);await p.screenshot({path:path.join(root,'video/frames/v6/'+n+'.jpg'),quality:94})}
const click=async name=>p.getByRole('button',{name,exact:true}).click()
await p.goto(base+'/studio')
await p.waitForSelector('.studio-stage canvas')
await click('对照本机混元结果')
await p.getByText('0.9903',{exact:true}).waitFor()
await p.waitForSelector('.studio-stage canvas')
await shot('check-local')
await click('返回成品示例')
const run=async ()=>{
const response=p.waitForResponse(r=>r.url().endsWith('/profiles/reconstruct'))
await click('从照片重建')
const r=await response;assert.equal(r.status(),200)
const obj=await r.json()
assert(obj.modelUrl.startsWith('data:model/gltf-binary;base64,Z2xURg'))
await p.getByText('下载三维模型').waitFor()
await p.waitForSelector('.studio-stage canvas')
return obj.profile.measurements.heightBellyRatio.value
}
const a=await run()
await click('证据');await click('侧面');await shot('check-side')
const input=p.locator('input[type=file]')
await input.first().setInputFiles(path.join(root,'video/remotion/public/photos/cma-119681.jpg'))
assert.equal(await p.getByText('下载三维模型').count(),0)
const b=await run()
assert.notEqual(a,b); console.log('distinct inputs',a,b)
await shot('check-second')
await click('自然语言')
await p.getByRole('textbox').fill('青白釉玉壶春瓶，小口长颈，垂腹')
await shot('check-text')
await click('实测尺寸')
await p.getByText('24.5 cm',{exact:true}).waitFor()
await p.setViewportSize({width:390,height:844})
await click('照片复原')
await shot('check-mobile')
assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth),390)
assert.deepEqual(errors,[])
console.log('OK')
}finally{await browser.close()}
