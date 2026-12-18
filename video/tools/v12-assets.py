"""Prepare the front-angle drag and the two archived versions of the same task."""
from pathlib import Path
import json, os, sqlite3, sys
import cv2
import numpy as np
import trimesh

os.chdir(Path(__file__).resolve().parents[2])
root = Path('.')
public = root/'video/remotion/public'
out = public/'v12/generated'
out.mkdir(parents=True,exist_ok=True)

def drag():
    # Interpolate only the preview, leaving the interface and subtitles untouched.
    read = lambda i: cv2.imread(str(public/f'v6/generated/orb{i}.jpg'))[200:992,680:1236].copy()
    grid = np.indices((792,556),dtype=np.float32)[::-1].transpose(1,2,0).copy()
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    dis.setFinestScale(0)
    prev = -1
    for t in range(162):
        u = np.clip((t-16)/113,0,1)
        v = 16*(.5-.5*np.cos(np.pi*u))**.58
        i = min(15,int(v))
        if i != prev:
            a,b = read(i),read(i+1)
            A,B = [cv2.cvtColor(x,cv2.COLOR_BGR2GRAY) for x in [a,b]]
            f,r = dis.calc(A,B,None),dis.calc(B,A,None)
            prev = i
        k = float(v-i)
        move = lambda im,flow,dt:cv2.remap(im,grid-flow*dt,None,cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE)
        img = cv2.addWeighted(move(a,f,k),1-k,move(b,r,1-k),k,0)
        img = cv2.addWeighted(img,1.28,cv2.GaussianBlur(img,(0,0),1.35),-.28,0)
        cv2.imwrite(str(out/f'drag{t}.png'),img)

def rim(path,name):
    # Orthographic top view in the native coordinates of both GLBs.
    # Use the same field of view and light for direct shape comparison.
    m = trimesh.load(path,force='mesh')
    n=1200
    z=np.zeros((n,n),dtype=np.float32)
    pts=m.vertices[:,[0,2,1]].copy()
    pts[:,:2]=pts[:,:2]*(n/11.5)+n/2
    tris=pts[m.faces]
    for tri in tris[tris[:,:,2].max(axis=1)>16]:
        x0,y0=np.maximum(0,np.floor(tri[:,:2].min(axis=0)).astype(int))
        x1,y1=np.minimum(n,np.ceil(tri[:,:2].max(axis=0)).astype(int)+1)
        if x0>=x1 or y0>=y1:continue
        (ax,ay,az),(bx,by,bz),(cx,cy,cz)=tri
        den=(by-cy)*(ax-cx)+(cx-bx)*(ay-cy)
        if abs(den)<1e-7:continue
        y,x=np.ogrid[y0:y1,x0:x1]
        a=((by-cy)*(x-cx)+(cx-bx)*(y-cy))/den
        b=((cy-ay)*(x-cx)+(ax-cx)*(y-cy))/den
        part=z[y0:y1,x0:x1]
        np.maximum(part,np.where((a>=-1e-6)&(b>=-1e-6)&(a+b<=1.000001),az*a+bz*b+cz*(1-a-b),0),out=part)
    gy,gx=np.gradient(cv2.GaussianBlur(z,(0,0),3.3)*n/11.5)
    light=np.clip((.69+.52*gx+.51*gy)/np.sqrt(1+gx*gx+gy*gy),0,1)
    ao=np.exp(-np.maximum(0,30-z)*.124)
    img=(.12+(.39+.53*light)*ao)[:,:,None]*np.array([221,238,255])
    cv2.imwrite(str(out/(name+'.png')), np.clip(img,0,255).astype('uint8'))
    if name=='v1':
        wire=np.zeros((n,n),dtype=np.uint8)
        for tri in tris[tris[:,:,2].min(axis=1)>26.5]:
            cv2.polylines(wire,[np.rint(tri[:,:2]).astype('int32')],True,255,2,cv2.LINE_AA)
        cv2.imwrite(str(out/'wire.png'),np.dstack([wire]*4))

def task():
    folder=next((root/'backend/outputs').glob('08bab615-*.agent'))
    with sqlite3.connect((root/'backend/data/app.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as db:
        record=json.loads(db.execute('select data from reconstructions where id=?',(folder.stem,)).fetchone()[0])
    old,new=record['versions']
    assert new['source']=='auto' and new['parentId']==old['id']
    assert record['resolvedEngine']=='triposr'
    states = [v['assessment']['measurements']['mouthState'] for v in [old,new]]
    assert states==['sealed','open']
    info=dict(engine='TripoSR',states=states,steps=[x['stage'] for x in record['agentTrace']],
              remaining=new['assessment']['defects'],depth=new['assessment']['measurements']['cavityDepthRatio'])
    (out/'task.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
    for v in ['v1','v2']:rim(folder/(v+'.glb'),v)
    img=cv2.imread(str(folder/'v1.purified.png'),cv2.IMREAD_UNCHANGED)
    print('foreground',img.shape)
    cv2.imwrite(str(out/'mask.png'),img)
    cv2.imwrite(str(out/'source.jpg'),cv2.imread(str(folder/'diagnosed.jpg')),[cv2.IMWRITE_JPEG_QUALITY,98])

if __name__=='__main__':
    if 'drag' not in sys.argv:task()
    if 'task' not in sys.argv:drag()
