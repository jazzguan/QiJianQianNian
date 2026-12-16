"""Prepare a reproducible scan-derived 2D/3D benchmark without writing archive paths."""

import argparse
import io
import json
import zipfile
from pathlib import Path

import cv2
import numpy as np
import trimesh
from PIL import Image

from app.morphology import normalize_mesh


def _draco_scan(path):
    import DracoPy
    from pygltflib import GLTF2

    gltf = GLTF2().load(str(path))
    buffer = gltf.binary_blob()
    meshes = []

    def visit(index, ancestor):
        node = gltf.nodes[index]
        if node.matrix:
            local = np.asarray(node.matrix, dtype=float).reshape(4, 4).T
        else:
            quaternion = node.rotation or [0, 0, 0, 1]
            local = trimesh.transformations.quaternion_matrix([quaternion[3], *quaternion[:3]])
            local[:3, :3] = local[:3, :3] @ np.diag(node.scale or [1, 1, 1])
            local[:3, 3] = node.translation or [0, 0, 0]
        transform = ancestor @ local
        if node.mesh is not None:
            for primitive in gltf.meshes[node.mesh].primitives:
                extension = primitive.extensions.get('KHR_draco_mesh_compression')
                if extension is None:
                    raise ValueError('Expected a Draco mesh primitive in the reference GLB.')
                view = gltf.bufferViews[extension['bufferView']]
                start = view.byteOffset or 0
                decoded = DracoPy.decode(buffer[start:start + view.byteLength])
                mesh = trimesh.Trimesh(vertices=decoded.points, faces=decoded.faces, process=False)
                meshes.append(mesh.apply_transform(transform))
        for child in node.children or []:
            visit(child, transform)

    for root in gltf.scenes[gltf.scene or 0].nodes:
        visit(root, np.eye(4))
    if not meshes:
        raise ValueError('The reference GLB contains no scene mesh.')
    return trimesh.util.concatenate(meshes)


def scan_from_archive(path, up):
    if path.suffix.lower() == '.glb':
        return normalize_mesh(_draco_scan(path), up_axis=up)
    with zipfile.ZipFile(path) as archive:
        entries = [entry for entry in archive.infolist() if Path(entry.filename).suffix.lower() == '.obj' and
                   not entry.filename.startswith('__MACOSX/') and 0 < entry.file_size < 90_000_000]
        if not entries:
            raise ValueError('The documented archive did not contain a supported OBJ mesh.')
        mesh = trimesh.load(io.BytesIO(archive.read(max(entries, key=lambda entry: entry.file_size))),
                            file_type='obj', force='scene', skip_materials=True).to_geometry()
    return normalize_mesh(mesh, up_axis=up)


def render_scan(mesh):
    vectors = mesh.vertices
    scale = 294 / max(mesh.extents[1], mesh.extents[0])
    points = np.rint(np.column_stack((192 + scale * vectors[:, 0], 339 - scale * vectors[:, 1]))).astype('int32')
    center = mesh.triangles_center[:, 2]
    output = np.zeros((384, 384, 4), dtype=np.uint8)
    light = np.clip(mesh.face_normals @ np.array([-.35, .42, .79]), -.5, 1)
    palette = np.clip(np.array([176, 143, 111]) * (0.76 + .34 * light[:, None]), 0, 255).astype(int)
    for j in np.argsort(center):
        cv2.fillConvexPoly(output, points[mesh.faces[j]], (*map(int, palette[j]), 255))
    return Image.fromarray(output)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('archive', type=Path, help='Public OBJ archive or Draco GLB')
    cli.add_argument('output', type=Path)
    cli.add_argument('--id', required=True)
    cli.add_argument('--source', required=True)
    cli.add_argument('--up', choices=('y', 'z', '-y', '-z'), default='y')
    cli.add_argument('--photo', type=Path, help='Optional separately captured, documented image of the same object')
    args = cli.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    mesh = scan_from_archive(args.archive, args.up)
    mesh.export(str(args.output / 'reference.glb'))
    if args.photo:
        image = args.photo.name
        (args.output / image).write_bytes(args.photo.read_bytes())
    else:
        image = 'scan-render.png'
        render_scan(mesh).save(args.output / image)
    case = {'id': args.id, 'image': image, 'reference': 'reference.glb', 'up': 'y', 'source': args.source,
            'inputKind': 'independent_photo' if args.photo else 'scan_render', 'mouth': 'open', 'baselines': {}}
    (args.output / 'manifest.json').write_text(json.dumps({'cases': [case]}, indent=2) + '\n', encoding='utf-8')
    print('Reference scan prepared:', args.id, len(mesh.faces), tuple(mesh.extents))


if __name__ == '__main__':
    main()
