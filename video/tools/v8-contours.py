from pathlib import Path
import cv2
import numpy as np
import json

root = Path(__file__).resolve().parents[1]/"remotion"
pub = root/"public"
gen = pub/"v8/generated"
def read(f):
    return cv2.imdecode(np.fromfile(pub/f,np.uint8), -1)

blue = read("photos/hero-meiping-clean.jpg")
mask = (blue.min(axis=2)<234).astype(np.uint8)*255
edges,_=cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
mask[:]=0
cv2.drawContours(mask,[max(edges,key=cv2.contourArea)],-1,255,-1)
x,y,w,h = cv2.boundingRect(mask)
a = np.dstack([blue,cv2.GaussianBlur(mask,(5,5),0.7)])[y:y+h,x:x+w]
cv2.imencode(".png",a)[1].tofile(gen/"source.png")
def edge(m):
    h,w=m.shape
    radii=[]
    for i in np.linspace(0,h-1,128):
        pix=np.flatnonzero(m[round(i)]>120)
        radii.append(round((int(pix[-1])-int(pix[0])+1)/(2*h),5))
    return radii
r=read("v6/a.png")[:,:,3]
actual = json.loads((gen/'profile.json').read_text())
d={"ratio":w/h,"blue":edge(a[:,:,3]),"rose":edge(r[10:1131,19:642]),
   "profile":[p['r'] for p in actual[::-1]],"cursor":json.loads((gen/'cursor.json').read_text())}
(root/"src/v8/contours.json").write_text(json.dumps(d,separators=(',',':')))
print('radius',max(d['profile']),max(d['blue']),d['rose'][16:44])

# Remove the flat backing from the archived Met front render for the three-object comparison.
v=read("v6/met0.png")
delta=np.max(np.abs(v.astype(float)-v[5,5]),axis=2)
alpha=np.clip((delta-9)*255/12,0,255).astype(np.uint8)
cv2.imencode(".png",np.dstack([v,alpha]))[1].tofile(gen/"flask.png")
