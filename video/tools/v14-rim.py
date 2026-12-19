"""Rebuild the lip on the independent display mesh. Keep the trial pair separate."""
from pathlib import Path
import numpy as np, cv2, trimesh
from PIL import Image
from scipy.interpolate import CubicSpline
base=Path('video/remotion/public')
out=base/'v14/generated'
out.mkdir(exist_ok=True,parents=True)
def display():
    m=trimesh.load(base/'v7/rose.glb',force='mesh',process=False)
    h=26.10
    v,f,u=trimesh.intersections.slice_faces_plane(m.vertices,m.faces,[0,-1,0],[0,h,0],uv=m.visual.uv)
    # Keep the original boundary exactly. Each edge, including UV splits, is
    # shared with the first strip of the new neck.
    edges=f[:,[[0,1],[1,2],[2,0]]].reshape(-1,2)
    edges=edges[np.all(abs(v[edges,1]-h)<1e-7,axis=1)]
    row,local=np.unique(edges,return_inverse=True)
    aa,bb=local.reshape(-1,2).T
    center=np.array([.08,0])
    p=v[row][:,[0,2]]-center
    direction=p/np.linalg.norm(p,axis=1)[:,None]
    boundary=u[row,0]
    # Use a plain strip at the right of the atlas gutter for glazed interior.
    mat=m.visual.material
    tex=np.array(mat.baseColorTexture.convert('RGB'))
    ys=np.arange(len(tex))
    col=np.array([np.interp(ys,[0,120,300,620,800,1535],levels) for levels in
                  [(246,226,197,154,144,144),(238,221,192,149,139,139),(220,208,179,139,129,129)]]).T
    tex[:,3960:4020]=col[:,None,:]
    tex[:14]=[188,151,53]
    tex[14:20]=np.linspace([188,151,53],tex[20],6)
    mat.baseColorTexture=Image.fromarray(tex)
    # Rounded rolled lip, narrowing throat, gently cupped base.
    knots=np.array([[3.16,h],[3.18,26.7],[3.38,27.4],[3.81,28.25],
        [4.36,29.01],[4.60,29.41],[4.62,29.61],[4.53,29.79],[4.38,29.89],
        [4.23,29.86],[4.13,29.76],[4.02,29.51],[3.69,28.96],
        [3.21,28.19],[2.96,27.55],[2.84,26.92],[2.68,26.64],[2.29,26.46],[1.47,26.34],[.63,26.29],[0,26.28]])
    s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(knots,axis=0),axis=1))]
    curve=CubicSpline(s,knots,axis=0)
    verts=[v];uvs=[u];faces=[f];prev=row
    for j,t in enumerate(np.linspace(0,s[-1],101)[1:-1]):
        r,y=curve(t)
        k=np.clip(t/1.2,0,1)
        xy=center+(1-k)**2*(p-3.16*direction)+r*direction
        nxt=len(v)+j*len(row)+np.arange(len(row))
        verts.append(np.column_stack([xy[:,0],np.full(len(row),y),xy[:,1]]))
        faces.extend([np.column_stack([prev[bb],prev[aa],nxt[aa]]),np.column_stack([prev[bb],nxt[aa],nxt[bb]])])
        # Use the original gold strip up to the inner edge.
        if t<s[9]:
            val=np.interp(t,[0,s[5],s[6],s[8],s[9]],[.86976,.976,.994,.996,.995])
            uv=np.column_stack([boundary,np.full(len(row),val)])
        else:
            val=np.interp(t,[s[9],s[11],s[14],s[17],s[-1]],[.995,.957,.875,.72,.705])
            uv=np.tile([3990/5424,val],(len(row),1))
        uvs.append(uv)
        prev=nxt
    last=len(v)+99*len(row)
    verts.append(np.array([[center[0],26.28,center[1]]]))
    uvs.append(np.array([[3990/5424,.705]]))
    faces.append(np.column_stack([prev[bb],prev[aa],np.full(len(aa),last)]))
    model=trimesh.Trimesh(vertices=np.vstack(verts),faces=np.vstack(faces),visual=trimesh.visual.TextureVisuals(uv=np.vstack(uvs),material=mat),process=False)
    weld=model.copy()
    weld.merge_vertices(merge_tex=True,merge_norm=True,digits_vertex=6)
    weld.update_faces(weld.nondegenerate_faces(height=1e-10))
    weld.remove_unreferenced_vertices()
    print('geometry',weld.is_watertight,weld.is_winding_consistent,weld.euler_number)
    from scipy.spatial import cKDTree
    ids=cKDTree(weld.vertices).query(model.vertices)[1]
    model.vertex_normals=weld.vertex_normals[ids]
    model.export(out/'rose.glb',include_normals=True)

    assert weld.is_watertight and weld.is_winding_consistent and weld.euler_number==-2
if __name__=='__main__':
    display()

