"""Extract V6 chapter thumbnails, chapter menu and contact sheet from the master."""
from pathlib import Path
import json
import sys
version = "v8" if "--v8" in sys.argv else "v7" if "--v7" in sys.argv else "v6"
import cv2
from PIL import Image, ImageDraw, ImageFont

video = Path(__file__).resolve().parents[1]
out = video / f'out/{version}'
out.mkdir(parents=True, exist_ok=True)
plan = json.loads((video / f'remotion/src/{version}/plan.json').read_text('utf-8'))
shots = [
    ('哪一边是照片？', '双耳瓶的瓶口为何封住了', 65),
    ('换个角度看古瓷', '从口沿到圈足，走进数字展厅', 382),
    ('一只扁壶有多厚？', '多视角约束、网格和贴图', 650),
    ('把一张照片立起来', '剖面复原、证据视图和混元复核', 241),
    ('自己造一只瓶', '文字、语音示例、草图和尺寸', 335),
    ('找到相似的梅瓶', '文物库、器型图谱与肩腹比较', 454),
    ('从器形读到纹样', '朝代时间轴与 AI 部位讲解', 483),
    ('哪一只更修长？', '轮廓叠合、双耳瓶回看与署名', 167),
]
if version == "v7":
    shots[3] = ("智能体重建", "复核瓶口、对照修复、检查白模", 223)

if version == "v8":
    shots[2] = ("一条线转出一只瓶", "提取轮廓、旋转建模、还原青花", 574)
    shots[3] = ("两只耳朵怎么办？", "双耳瓶与智能体质检回放", 440)
    shots[4] = ("轮到你来画", "文字、语音示例、尺寸与手绘", 404)
    shots[5] = ("古人也画过吗？", "以形搜形与宋明梅瓶比较", 478)
    shots[6] = ("从器形读到纹样", "时间轴与 AI 部位讲解", 580)
    shots[7] = ("哪一只更修长？", "轮廓叠合与五朝馆藏", 157)

def font(size, serif=False):
    return ImageFont.truetype(str(video / 'remotion/public/fonts' / ('NotoSerifSC.ttf' if serif else 'NotoSansSC.ttf')), size)

cap = cv2.VideoCapture(str(video / f'out/qijianqiannian_{version}.mp4'))
assert cap.isOpened() and len(shots) == len(plan)
sheet = Image.new('RGB', (1720, 1248), '#f6f0e5')
draw = ImageDraw.Draw(sheet)
draw.text((58, 36), '器 见 千 年', font=font(56, True), fill='#193a35')
draw.text((1660, 73), f'AI 应用与实践     /     {version.upper()}     ·     02:56     ·     1080p', anchor='rm', font=font(25), fill='#745234')
draw.line((60, 128, 1660, 128), fill='#bda98b')
info = []
for i, ((key, start), (title, sub, offset)) in enumerate(zip(plan, shots)):
    cap.set(cv2.CAP_PROP_POS_FRAMES, start + offset)
    ok, frame = cap.read()
    assert ok
    t = round(start / 30)
    time = f'{t//60:02d}:{t%60:02d}'
    photo = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    photo.thumbnail((768, 432), Image.Resampling.LANCZOS)
    photo.save(out / (key+'.jpg'), quality=94)
    x, y = 60 + 814 * (i%2), 166 + 264 * (i//2)
    sheet.paste(photo.resize((384,216), Image.Resampling.LANCZOS), (x,y))
    draw.text((x+413,y+19), f'0{i+1}     /     {time}', font=font(23), fill='#995034')
    draw.text((x+413,y+76), title, font=font(34,True), fill='#193a35')
    draw.text((x+413,y+147), sub, font=font(22), fill='#725c48')
    info.append([key,start,time,title])
cap.release()
sheet.save(out / '分镜总览.jpg', quality=95, subsampling=0)
template = (video / 'tools/v6-review.html').read_text('utf-8')
(out/'index.html').write_text(template.replace('V6',version.upper()).replace('_v6.mp4','_'+version+'.mp4').replace('/*CHAPTERS*/[]',json.dumps(info,ensure_ascii=False)), encoding='utf-8')
