from pathlib import Path
import cv2, numpy as np, trimesh
from PIL import Image
base=Path('video/remotion/public')
out=base/'v14/generated'
out.mkdir(exist_ok=True,parents=True)
work=Path('video/frames/v14')
work.mkdir(exist_ok=True,parents=True)
m=trimesh.load(base/'models/hero-meiping.glb',force='mesh',process=False)
tex=np.array(m.visual.material.baseColorTexture.convert('RGB'))
uv=m.visual.uv.copy()*[4096,-4096]+[-.5,4095.5]
xyz=m.vertices
th=np.arctan2(xyz[:,0],xyz[:,2])/(2*np.pi)%1
cyl=np.column_stack([th*3072,xyz[:,1]*1500])
def samples(a,b,w,h):
    # Map triangle interiors between UV atlas and cylindrical coordinates.
    for i in m.faces[xyz[m.faces,1].min(1)<.39]:
        src,dst=a[i].copy(),b[i].copy()
        c=src if a is cyl else dst
        if np.ptp(c[:,0])>1536:c[c[:,0]<1536,0]+=3072
        x0,y0=np.maximum(0,np.floor(src.min(0)).astype(int))
        x1,y1=np.minimum([w,h],np.ceil(src.max(0)).astype(int)+1)
        if x0>=x1 or y0>=y1:continue
        yy,xx=np.mgrid[y0:y1,x0:x1]
        r,s,t=src
        den=(s[1]-t[1])*(r[0]-t[0])+(t[0]-s[0])*(r[1]-t[1])
        if abs(den)<.000001:continue
        A=((s[1]-t[1])*(xx-t[0])+(t[0]-s[0])*(yy-t[1]))/den
        B=((t[1]-r[1])*(xx-t[0])+(r[0]-t[0])*(yy-t[1]))/den
        mask=(A>=-1e-6)&(B>=-1e-6)&(A+B<1.000001)
        yield yy[mask],xx[mask],dst[2]+A[mask,None]*(dst[0]-dst[2])+B[mask,None]*(dst[1]-dst[2])
def unwrap():
    grid=np.zeros((562,3240,2),np.float32)
    for y,x,pos in samples(cyl,uv,3240,562):grid[y,x]=pos
    a=cv2.remap(tex,grid,None,cv2.INTER_CUBIC)
    a[:,:168]=np.where((grid[:,3072:,0:1]>0),a[:,3072:],a[:,:168])
    Image.fromarray(a[::-1,:3072]).save(work/'unwrap.png')
    Image.fromarray(a[::-1,:3072]).resize((1536,281)).save(work/'preview.png')
def meiping():
    # Repeat a complete lappet sampled on the same porcelain. Hide the
    # wrap inside the unpainted channel, matching the curvature of the stem.
    yy,xx=np.mgrid[:562,:3072].astype(np.float32)
    sy=(yy-19)*500/224+94
    knots=[90,145,190,226,275,335,405,474,535,590]
    from scipy.interpolate import PchipInterpolator
    left=PchipInterpolator(knots,[179,180,184,199,211,208,212,222,238,257])(sy)
    right=PchipInterpolator(knots,[359,360,360,375,379,366,365,375,394,414])(sy)
    phase=(xx*11/3072+.28)%1
    orig=cv2.imread(str(work/'crop.png'))[:,:,::-1]
    def motif(p):
        return cv2.remap(orig,(left+(right-left)*p).astype('f'),sy,cv2.INTER_CUBIC,borderMode=cv2.BORDER_REFLECT)
    k=np.clip((phase-.91)/.09,0,1)[:,:,None]
    patch=(motif(phase)*(1-k)+motif(phase-1)*k).astype('uint8')
    Image.fromarray(patch[20:244,:1000]).save(work/'tile.png')
    active=np.zeros(tex.shape[:2],np.uint8)
    plane=np.zeros_like(tex)
    for y,x,pos in samples(uv,cyl,4096,4096):
        row=(561-pos[:,1])/2
        ok=(row>=24)&(row<=239)
        if not ok.any():continue
        x,y=x[ok],y[ok]
        coord=np.column_stack((pos[ok,0],row[ok])).astype('f').reshape(-1,1,2)
        plane[y,x]=cv2.remap(patch,coord,None,cv2.INTER_CUBIC,borderMode=cv2.BORDER_WRAP)[:,0]
        active[y,x]=np.rint(255*np.clip(np.minimum((row[ok]-24)/11,(239-row[ok])/11),0,1)).astype('uint8')
    # Extend across the UV island gutter so mipmapping cannot reintroduce seams.
    from scipy.ndimage import distance_transform_edt
    dist,idx=distance_transform_edt(active==0,return_indices=True)
    y,x=np.where(dist<6)
    a,b=idx[:,y,x]
    alpha=active[a,b,None].astype('f')/255
    tex[y,x]=np.rint(plane[a,b]*alpha+tex[y,x]*(1-alpha)).astype('uint8')
    m.visual.material.baseColorTexture=Image.fromarray(tex)
    m.visual.material.normalTexture=None
    m.visual.material.metallicRoughnessTexture=None
    m.visual.material.metallicFactor=0.
    m.export(out/'meiping.glb',include_normals=True)
if __name__=='__main__':
    Image.fromarray(tex[300:940,1190:1780]).save(work/'crop.png')
    meiping()
