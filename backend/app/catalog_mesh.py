"""Device selection and face budgets for the rebuilt catalog assets."""

import numpy as np
import trimesh


DETAIL_FACES = 1_000_000


def catalog_device(requested='auto'):
    if requested == 'cpu':
        return 'cpu'
    try:
        import torch
    except ImportError:
        if requested == 'cuda':
            raise RuntimeError('CUDA 建模需要安装支持 CUDA 的 PyTorch。') from None
        return 'cpu'
    if torch.cuda.is_available():
        return 'cuda'
    if requested == 'cuda':
        raise RuntimeError('PyTorch 无法访问 CUDA GPU，请检查显卡驱动和 Python 环境。')
    return 'cpu'


def simplify_closed_mesh(mesh, target):
    """Keep the original surface if simplification changes its connectivity."""
    if len(mesh.faces) <= target:
        return mesh
    topology = mesh.euler_number
    for aggression in (7, 4):
        reduced = mesh.simplify_quadric_decimation(face_count=target, aggression=aggression)
        if (len(reduced.faces) <= target and reduced.is_watertight
                and reduced.euler_number == topology):
            return reduced
    return mesh


def fit_detail_faces(mesh):
    """Fit the exact budget without collapsing modeled openings."""
    mesh = simplify_closed_mesh(mesh, DETAIL_FACES)
    count = len(mesh.faces)
    if not mesh.is_watertight or count > DETAIL_FACES or count % 2:
        raise ValueError('馆藏精细网格未能保留封闭器壁和面数预算。')
    # A center split leaves all of the original edges and openings intact.
    while len(mesh.faces) < DETAIL_FACES:
        splits = min(len(mesh.faces), (DETAIL_FACES - len(mesh.faces)) // 2)
        selected = np.argpartition(mesh.area_faces, -splits)[-splits:]
        faces = mesh.faces.copy()
        a, b, c = faces[selected].T
        centers = np.arange(len(mesh.vertices), len(mesh.vertices) + splits)
        faces[selected] = np.column_stack((a, b, centers))
        vertices = np.vstack((mesh.vertices, (mesh.vertices[a] + mesh.vertices[b] + mesh.vertices[c]) / 3))
        faces = np.vstack((faces, np.column_stack((b, c, centers)), np.column_stack((c, a, centers))))
        mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    return mesh
