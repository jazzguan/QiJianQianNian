"""照片前景轮廓与前后镜像纹饰投影，保持照片颜色和上下方向。"""
import io
import tempfile
import time
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image
from scipy.ndimage import binary_closing, binary_fill_holes, label, map_coordinates

from . import config
from .foreground import remove_background

PHOTO_SURFACE_VERSION = 6


def segment_photo(image, *, keep_openings=False):
    alpha = np.asarray(remove_background(image))[:, :, 3]
    mask = binary_closing(alpha > (150 if keep_openings else 180), iterations=2)
    if not keep_openings:
        mask = binary_fill_holes(mask)
    regions, count = label(mask)
    if not count: raise ValueError('照片未提取到器物前景')
    sizes = np.bincount(regions.ravel()); sizes[0] = 0
    return regions == np.argmax(sizes)


def photo_surface(image, mask=None, size=1536):
    """纹理u=0/1对应正面中心，v=1对应器口；背面关于z=0平面镜像。"""
    image = image.convert('RGB')
    image.thumbnail((1024,1536))
    mask = segment_photo(image) if mask is None else np.asarray(mask,dtype=bool)
    if mask.shape != (image.height,image.width): raise ValueError('前景与照片尺寸不一致')
    ys, _ = np.where(mask)
    if not len(ys): raise ValueError('照片没有前景')
    top,bottom = int(ys.min()),int(ys.max())
    height = bottom-top
    if height<20: raise ValueError('照片轮廓高度不足')
    rows=np.arange(top,bottom+1)
    left=np.zeros(len(rows));right=np.zeros(len(rows));valid=[]
    for i,row in enumerate(rows):
        indices=np.flatnonzero(mask[row])
        if len(indices):left[i],right[i]=indices[0],indices[-1];valid.append(i)
    left=np.interp(np.arange(len(rows)),valid,left[valid])
    right=np.interp(np.arange(len(rows)),valid,right[valid])
    widths=right-left+1
    profile=[]
    for row in np.linspace(bottom,top,128):
        index=row-top
        lo,hi=max(0,int(index)-2),min(len(rows),int(index)+3)
        profile.append([round(float(np.median(widths[lo:hi])/2*30/height),4),round(float((bottom-row)*30/height),4)])
    sample_y=np.linspace(top,bottom,size)
    l=np.interp(sample_y,rows,left)[:,None]
    r=np.interp(sample_y,rows,right)[:,None]
    angle = np.linspace(0, 2 * np.pi, size)
    pixels = np.asarray(image, dtype=np.float32)
    midpoint, radius = (l + r) / 2, (r - l) / 2

    def sample_photo(horizontal):
        x = midpoint + radius * horizontal
        y = np.broadcast_to(sample_y[:, None], x.shape)
        return np.stack([
            map_coordinates(channel, [y, x], order=1, mode='nearest')
            for channel in np.moveaxis(pixels, -1, 0)
        ], axis=-1)

    sampled = sample_photo(np.sin(angle))
    for direction, middle in [(1, np.pi / 2), (-1, 3 * np.pi / 2)]:
        offset = (angle - middle) / np.radians(32)
        band = np.abs(offset) < 1
        local = offset[band]
        # Carry one continuous strip of the nearby motif across each seam.
        # Feather its edges into the original projection on both sides.
        neighbor = sample_photo(direction * (.79 + .105 * local))
        taper = np.clip((1 - np.abs(local)) / .8, 0, 1)
        weight = (taper * taper * (3 - 2 * taper))[None, :, None]
        sampled[:, band] += (neighbor - sampled[:, band]) * weight
    atlas_image=Image.fromarray(np.round(sampled).astype(np.uint8))
    # JPEG 带有格式信息，glTF 导出将其嵌入为压缩纹理。
    buffer=io.BytesIO();atlas_image.save(buffer,format='JPEG',quality=94,subsampling=0)
    atlas_image=Image.open(io.BytesIO(buffer.getvalue()))
    return profile,atlas_image,{'version':PHOTO_SURFACE_VERSION,'coverage':'symmetric-full','method':'正面照片投影、背面镜像及侧面纹路过渡','sourceBounds':[int(left.min()),top,int(right.max()),bottom]}


def profile_mesh(profile,segments=128):
    points=np.asarray(profile,dtype=float)
    theta=np.linspace(0,2*np.pi,segments+1)
    radius=points[:,0,None];height=points[:,1,None]
    vertices=np.stack([radius*np.sin(theta),np.broadcast_to(height,(len(points),segments+1)),radius*np.cos(theta)],axis=-1).reshape(-1,3)
    indices=np.arange(len(points)*(segments+1)).reshape(len(points),segments+1)
    a,b,c,d=indices[:-1,:-1],indices[:-1,1:],indices[1:,1:],indices[1:,:-1]
    faces=np.concatenate([np.stack([a,b,c],axis=-1).reshape(-1,3),np.stack([a,c,d],axis=-1).reshape(-1,3)])
    return trimesh.Trimesh(vertices=vertices,faces=faces,process=False)


def apply_photo_texture(mesh,atlas,*,center_x=None):
    vertices=np.asarray(mesh.vertices)
    x = vertices[:, 0] if center_x is None else vertices[:, 0] - center_x
    u=np.mod(np.arctan2(x,vertices[:,2])/(2*np.pi),1)
    return attach_wrapped_photo_texture(mesh, atlas, u, preserve_normals=center_x is not None)


def attach_wrapped_photo_texture(mesh, atlas, u, *, preserve_normals=True):
    vertices=np.asarray(mesh.vertices)
    lo,hi=mesh.bounds[:,1]
    v=(vertices[:,1]-lo)/(hi-lo)
    uv=np.column_stack([u,v])
    faces=mesh.faces.copy()
    face_u=u[faces]
    seams=np.flatnonzero(np.ptp(face_u,axis=1)>.5)
    duplicate={};extra_vertices=[];extra_uv=[]
    for face_id in seams:
        for corner,vertex_id in enumerate(faces[face_id]):
            if u[vertex_id]>=.5:continue
            if vertex_id not in duplicate:
                duplicate[vertex_id]=len(vertices)+len(extra_vertices)
                extra_vertices.append(vertices[vertex_id]);extra_uv.append(uv[vertex_id]+[1,0])
            faces[face_id,corner]=duplicate[vertex_id]
    if extra_vertices:
        vertices=np.vstack([vertices,extra_vertices]);uv=np.vstack([uv,extra_uv])
    textured=trimesh.Trimesh(vertices=vertices,faces=faces,process=False)
    if preserve_normals:
        normals = mesh.vertex_normals
        textured.vertex_normals = np.vstack([normals, normals[list(duplicate)]])
    return attach_photo_texture(textured, atlas, uv)


def attach_photo_texture(mesh, atlas, uv):
    material=trimesh.visual.material.PBRMaterial(name='Visible photograph',baseColorTexture=atlas,
        baseColorFactor=[1.,1.,1.,1.],metallicFactor=0.,roughnessFactor=.9,doubleSided=True)
    mesh.visual=trimesh.visual.texture.TextureVisuals(uv=uv,material=material)
    return mesh


def export_photo_model(mesh, path, *, clearcoat=None, coat_roughness=.26):
    from trimesh.exchange.gltf import export_glb

    def material_extensions(document):
        if clearcoat is None:
            name, values = 'KHR_materials_unlit', {}
        else:
            name = 'KHR_materials_clearcoat'
            values = {'clearcoatFactor': clearcoat, 'clearcoatRoughnessFactor': coat_roughness}
        for material in document.get('materials', ()):
            settings = values.copy()
            if clearcoat is not None:
                if 'normalTexture' in material:
                    settings['clearcoatNormalTexture'] = {**material['normalTexture'], 'scale': .7}
                coverage = material.get('pbrMetallicRoughness', {}).get('metallicRoughnessTexture')
                if coverage is not None:
                    # The catalog packs coat coverage into the red channel.
                    settings['clearcoatTexture'] = coverage.copy()
            material.setdefault('extensions', {})[name] = settings
        used = document.setdefault('extensionsUsed', [])
        if name not in used:
            used.append(name)

    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f'.{path.stem}-', suffix='.glb', delete=False) as output:
        temporary = Path(output.name)
    try:
        temporary.write_bytes(export_glb(mesh, include_normals=True if clearcoat is not None else None,
                                         tree_postprocessor=material_extensions))
        for retry in range(5):
            try:
                temporary.replace(path)
                break
            except OSError:
                if retry == 4:
                    raise
                time.sleep(.2)
    finally:
        temporary.unlink(missing_ok=True)


CATALOG_DETAIL_VERSION = 17
CATALOG_CALIBRATED_VERSION = 20
# Base roughness, clearcoat coverage, and clearcoat roughness for each finish.
_CATALOG_GLAZE = {
    'cma-111799': (.46, .33, .35),
    'cma-134979': (.40, .39, .33),
    'cma-140168': (.44, .32, .34),
    'cma-140187': (.37, .46, .30),
    'cma-284746': (.43, .35, .30),
    'cma-311692': (.41, .38, .29),
    'cma-93946': (.36, .43, .29),
}
_CATALOG_DETAIL_OVERRIDES = {'cma-119577': 18, **dict.fromkeys(_CATALOG_GLAZE, CATALOG_CALIBRATED_VERSION)}


def _collection_photo(media, name, handles):
    from .catalog_handles import prepare_catalog_surface

    with Image.open(media / f'{name}.jpg') as image:
        surface = prepare_catalog_surface(image, handles, encode_texture=False)
    print_photo = media / f'{name}.print.jpg'
    if print_photo.is_file():
        with Image.open(print_photo) as image:
            surface.use_texture_source(image)
    return surface


def _save_catalog_albedo(artifact, mesh, atlas, media, *, normal=None, glaze_map=None, occlusion=None):
    name = artifact['id']
    glaze = artifact.get('glaze', {})
    roughness = float(np.clip(glaze.get('roughness', .38), .22, .75))
    clearcoat = float(np.clip(glaze.get('clearcoat', .5), 0, 1))
    roughness, clearcoat, coat_roughness = _CATALOG_GLAZE.get(name, (roughness, clearcoat, .26))
    # Average the normals across duplicated UV seam vertices, without merging
    # the vertices in the exported mesh or changing their texture coordinates.
    points, welded = np.unique(mesh.vertices, axis=0, return_inverse=True)
    welded = welded.reshape(-1)
    normals = trimesh.geometry.weighted_vertex_normals(
        len(points), welded[mesh.faces], mesh.face_normals, mesh.face_angles,
    )
    mesh.vertex_normals = normals[welded]
    attach_photo_texture(mesh, atlas, mesh.visual.uv)
    material = mesh.visual.material
    material.name = 'Ceramic albedo'
    material.roughnessFactor = 1.0 if glaze_map is not None else roughness
    material.metallicRoughnessTexture = glaze_map
    material.normalTexture = normal
    material.occlusionTexture = occlusion
    export_photo_model(mesh, media / f'{name}.detail.glb', clearcoat=clearcoat, coat_roughness=coat_roughness)
    atlas.save(media / f'{name}.texture.jpg', quality=97, subsampling=0)


def _catalog_albedo_projection(projection, name, *, normal, glaze_map):
    from .catalog_albedo import ALBEDO_MODEL

    version = _CATALOG_DETAIL_OVERRIDES.get(name, CATALOG_DETAIL_VERSION)
    detail = {**projection, 'version': version, 'method': '高清原照光照校正与水平周期贴图',
              'coverage': 'periodic-photo', 'albedoModel': ALBEDO_MODEL, 'horizontalRepeats': 2}
    detail.pop('surfaceDetail', None)
    if normal is not None:
        detail['surfaceDetail'] = {'cma-111799': 'photo-crackle-normal',
                                   'cma-119577': 'photo-relief-normal'}.get(name, 'photo-engraving-normal')
    if glaze_map is not None:
        detail['surfaceRoughness'] = 'glaze-and-exposed-clay'
    return detail


def collection_surface(artifact, media, *, device='auto'):
    from .catalog_albedo import catalog_relief_normal, collection_albedo
    from .catalog_handles import CATALOG_HANDLES, build_catalog_handle_mesh
    from .catalog_mesh import catalog_device, fit_detail_faces
    from .catalog_mouths import (CATALOG_FEET, CATALOG_FOOT_RECESSES, CATALOG_MOUTHS,
                                 CATALOG_RIBS, build_catalog_vessel)
    from .catalog_texture import catalog_cavity_occlusion, catalog_glaze_map, texture_catalog_hd
    from .morphology import measure_profile
    from .uncertainty import compute_coarse_shape

    media = Path(media)
    name = artifact['id']
    handles = CATALOG_HANDLES.get(name)
    mouth = CATALOG_MOUTHS.get(name)
    foot = CATALOG_FEET.get(name)
    surface = _collection_photo(media, name, handles)
    device = catalog_device(device)
    if handles:
        mesh = build_catalog_handle_mesh(surface, handles, mouth, device=device, high_detail=True, foot=foot)
    elif mouth:
        mesh = build_catalog_vessel(surface, mouth, device=device, high_detail=True, foot=foot,
                                    recess=CATALOG_FOOT_RECESSES.get(name), ribs=CATALOG_RIBS.get(name))
    else:
        mesh = surface.build_mesh()

    mesh = fit_detail_faces(mesh)
    profile = compute_coarse_shape(mesh, n=128)
    albedo, relief = collection_albedo(media, name, surface, device=device)
    detail = texture_catalog_hd(mesh, surface, handles, mouth=mouth, device=device, albedo=albedo,
                                artifact_id=name)
    atlas = detail.visual.material.baseColorTexture
    layout = atlas.info['catalog_hd_layout']
    normal = catalog_relief_normal(surface, relief, mouth=mouth, layout=layout, device=device,
                                   artifact_id=name, spec=handles, atlas=atlas)
    glaze = _CATALOG_GLAZE.get(name)
    glaze_map = catalog_glaze_map(atlas, layout, name, glaze[0]) if glaze else None
    occlusion = catalog_cavity_occlusion(layout, mouth, surface.projection['sourceBounds']) if glaze else None
    _save_catalog_albedo(artifact, detail, atlas, media, normal=normal, glaze_map=glaze_map, occlusion=occlusion)
    projection = _catalog_albedo_projection(surface.projection, name, normal=normal, glaze_map=glaze_map)
    projection.update(device=device, textureSize=list(atlas.size), triangleCount=len(detail.faces),
                      chartLayout=layout)
    if mouth:
        projection['mouth'] = 'open' if mouth.opening else 'covered'
        model_method = '馆藏照片复原 · 口沿校准与内壁估计' if mouth.opening else '馆藏照片复原 · 保留可见盖形'
    else:
        model_method = '馆藏正面轮廓复原 · 厚度估计'
    params = measure_profile(profile)
    artifact = artifact.copy()
    artifact.pop('modelPreviewUrl', None)
    return {
        **artifact,
        'shape': params['shape'],
        'params': params,
        'modelUrl': f"/media/{name}.detail.glb?v=photo-{projection['version']}",
        'textureProjection': projection,
        'modelMethod': model_method,
    }


def retouch_collection_texture(artifact, media, *, device='auto'):
    from .catalog_albedo import catalog_relief_normal, collection_albedo
    from .catalog_handles import CATALOG_HANDLES
    from .catalog_mesh import catalog_device
    from .catalog_mouths import CATALOG_MOUTHS
    from .catalog_texture import catalog_atlas_hd, catalog_cavity_occlusion, catalog_glaze_map

    existing = artifact.get('textureProjection') or {}
    calibrated = artifact['id'] in _CATALOG_GLAZE
    if 'chartLayout' not in existing or (calibrated and existing.get('version', 0) < CATALOG_CALIBRATED_VERSION):
        return collection_surface(artifact, media, device=device)

    media = Path(media)
    name = artifact['id']
    spec = CATALOG_HANDLES.get(name)
    mouth = CATALOG_MOUTHS.get(name)
    surface = _collection_photo(media, name, spec)
    if existing.get('sourceBounds') != surface.projection['sourceBounds']:
        raise ValueError(f'{name} 的照片裁切已变化，请完整重建网格和 UV。')
    device = catalog_device(device)
    albedo, relief = collection_albedo(media, name, surface, device=device)
    layout = existing['chartLayout']
    atlas = catalog_atlas_hd(surface, spec, mouth=mouth, layout=layout, device=device, albedo=albedo,
                             artifact_id=name)
    normal = catalog_relief_normal(surface, relief, mouth=mouth, layout=layout, device=device,
                                   artifact_id=name, spec=spec, atlas=atlas)
    mesh = trimesh.load_mesh(media / f'{name}.detail.glb', process=False)
    glaze = _CATALOG_GLAZE.get(name)
    glaze_map = catalog_glaze_map(atlas, layout, name, glaze[0]) if glaze else None
    occlusion = catalog_cavity_occlusion(layout, mouth, surface.projection['sourceBounds']) if glaze else None
    _save_catalog_albedo(artifact, mesh, atlas, media, normal=normal, glaze_map=glaze_map, occlusion=occlusion)
    projection = _catalog_albedo_projection({**existing, 'device': device, 'textureSize': list(atlas.size)},
                                           name, normal=normal, glaze_map=glaze_map)
    projection.pop('previewChartLayout', None)
    projection.pop('textureSourceSize', None)
    if 'textureSourceSize' in surface.projection:
        projection['textureSourceSize'] = surface.projection['textureSourceSize']
    artifact = artifact.copy()
    artifact.pop('modelPreviewUrl', None)
    return {**artifact, 'modelUrl': f"/media/{name}.detail.glb?v=photo-{projection['version']}",
            'textureProjection': projection}
