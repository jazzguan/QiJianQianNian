"""Validate a self-contained GLB and derive its viewing coordinates."""

import io
import json
import struct

import numpy as np
import trimesh

from .config import DISPLAY_HEIGHT
from .morphology import measure_profile
from .uncertainty import compute_coarse_shape

MAX_GLB_BYTES = 64 * 1024 * 1024
_MAX_GLTF_JSON_BYTES = 4 * 1024 * 1024
_MAX_SCENE_TRIANGLES = 2_000_000
_COMPONENT_BYTES = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
_ACCESSOR_WIDTH = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT2': 4, 'MAT3': 9, 'MAT4': 16}


def _document(data):
    magic, version, size, json_size, kind = struct.unpack_from('<4sIII4s', data)
    cursor = 20 + json_size
    if (magic != b'glTF' or version != 2 or size != len(data) or kind != b'JSON'
            or json_size % 4 or cursor + 8 > size):
        raise ValueError('请选择有效的 GLB 2.0 文件。')
    if json_size > _MAX_GLTF_JSON_BYTES:
        raise ValueError('GLB 的场景描述过大。')
    document = json.loads(data[20:cursor])
    if document.get('asset', {}).get('version') != '2.0':
        raise ValueError('请选择有效的 GLB 2.0 文件。')

    # Self-contained GLB has one internal buffer. Keep external filenames out of
    # both the server parser and the browser loader.
    buffers = document.get('buffers', [])
    binary_size, kind = struct.unpack_from('<I4s', data, cursor)
    if (len(buffers) != 1 or 'uri' in buffers[0] or kind != b'BIN\0'
            or binary_size % 4 or cursor + 8 + binary_size > size):
        raise ValueError('请导出包含网格与纹理的自包含 GLB。')
    buffer_size = buffers[0]['byteLength']
    if not binary_size - 3 <= buffer_size <= binary_size:
        raise ValueError('GLB 的内嵌缓冲区长度无效。')

    views = document.get('bufferViews', [])
    view_bytes = 0
    for view in views:
        length = view['byteLength']
        offset = view.get('byteOffset', 0)
        if view['buffer'] != 0 or length <= 0 or offset < 0 or offset + length > buffer_size:
            raise ValueError('GLB 的网格数据范围无效。')
        view_bytes += length

    accessor_bytes = 0
    for accessor in document.get('accessors', []):
        count = accessor['count']
        if type(count) is not int or not 0 < count <= 3 * _MAX_SCENE_TRIANGLES:
            raise ValueError('GLB 的网格数据过大或无效。')
        accessor_bytes += count * _COMPONENT_BYTES[accessor['componentType']] * _ACCESSOR_WIDTH[accessor['type']]
    if view_bytes + accessor_bytes > 3 * MAX_GLB_BYTES:
        raise ValueError('GLB 的解码数据过大。')

    for image in document.get('images', []):
        if 'uri' in image:
            if not isinstance(image['uri'], str) or not image['uri'].startswith('data:image/'):
                raise ValueError('GLB 包含外部纹理，请在导出时嵌入纹理。')
        elif not 0 <= image['bufferView'] < len(views):
            raise ValueError('GLB 的内嵌纹理数据范围无效。')

    if set(document.get('extensionsRequired', ())) & {
        'KHR_draco_mesh_compression', 'EXT_meshopt_compression', 'KHR_texture_basisu',
    }:
        raise ValueError('该 GLB 需要额外的压缩解码器，请导出标准 GLB。')
    return document


def _validate_nodes(document):
    nodes = document.get('nodes', [])
    if len(nodes) > 4096:
        raise ValueError('GLB 场景中的节点过多。')
    parents = set()
    for node in nodes:
        for child in node.get('children', ()):
            if type(child) is not int or not 0 <= child < len(nodes) or child in parents:
                raise ValueError('GLB 的场景节点关系无效。')
            parents.add(child)
    pending = [(root, 0) for root in range(len(nodes)) if root not in parents]
    seen = 0
    while pending:
        node, depth = pending.pop()
        if depth > 64:
            raise ValueError('GLB 场景的节点层级过深。')
        seen += 1
        pending.extend((child, depth + 1) for child in nodes[node].get('children', ()))
    if seen != len(nodes):
        raise ValueError('GLB 场景节点不能循环引用。')


def glb_model_info(data):
    """Return outline measurements and a display transform for unchanged GLB bytes."""
    try:
        _validate_nodes(_document(data))
        scene = trimesh.load_scene(io.BytesIO(data), file_type='glb', process=False, skip_materials=True)
        positions = []
        face_count = 0
        vertex_count = 0
        for node in scene.graph.nodes_geometry:
            transform, geometry = scene.graph[node]
            mesh = scene.geometry[geometry]
            if not isinstance(mesh, trimesh.Trimesh) or not len(mesh.faces):
                continue
            if mesh.faces.min() < 0 or mesh.faces.max() >= len(mesh.vertices):
                raise ValueError('GLB 包含无效的三角面索引。')
            face_count += len(mesh.faces)
            vertex_count += len(mesh.vertices)
            if face_count > _MAX_SCENE_TRIANGLES:
                raise ValueError('GLB 场景最多支持 200 万个三角面。')
            if vertex_count > 3 * _MAX_SCENE_TRIANGLES:
                raise ValueError('GLB 场景中的顶点过多。')
            positions.append(trimesh.transform_points(mesh.vertices, transform))
        if not positions:
            raise ValueError('GLB 中没有可用的三角网格。')
        vertices = np.vstack(positions)
        if not np.isfinite(vertices).all():
            raise ValueError('GLB 含有无效的顶点坐标。')
        low, high = vertices.min(axis=0), vertices.max(axis=0)
        extent = high - low
        if extent[1] <= 0 or max(extent[0], extent[2]) <= 0:
            raise ValueError('GLB 模型须在 Y 轴方向有高度，并具有横向宽度。')
        scale = DISPLAY_HEIGHT / extent[1]
        origin = np.array([low[0] + extent[0] / 2, low[1], low[2] + extent[2] / 2])
        offset = -origin * scale
        normalized = (vertices - origin) * scale
        if not np.isfinite(offset).all() or not np.isfinite(normalized).all() or np.max(np.abs(normalized)) > 1e6:
            raise ValueError('GLB 的模型坐标或比例超出显示范围。')
        shape = np.asarray(compute_coarse_shape(trimesh.Trimesh(vertices=normalized, process=False), n=64))
        radii = shape[:, 0]
        valid = np.flatnonzero(radii > 0)
        shape[:, 0] = np.interp(shape[:, 1], shape[valid, 1], radii[valid])
        return measure_profile(shape), {'offset': offset.tolist(), 'scale': float(scale)}
    except (AttributeError, AssertionError, IndexError, KeyError, NotImplementedError,
            OverflowError, RecursionError, struct.error, TypeError, UnicodeError,
            json.JSONDecodeError) as error:
        raise ValueError('无法读取 GLB 网格，请检查文件格式。') from error
