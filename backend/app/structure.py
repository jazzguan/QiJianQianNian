"""Corroborate proposed structures against the source mask and the current mesh."""
import numpy as np

from .upload_topology import _handle_holes, photo_lip, registered_handle_passages


def paired_holes(surface, recipe):
    """A hole in a silhouette alone cannot establish the identity of an attachment."""
    if (surface is None or recipe.get('condition') == 'damaged'
            or recipe.get('attachmentType') not in ('open_ears', 'hanging_rings')):
        return []
    holes = _handle_holes(surface, photo_lip(surface))
    h, w = surface.mask.shape
    pairs = []
    for left in holes:
        for right in holes:
            yl, xl = left
            yr, xr = right
            if xl.mean() >= .45 * w or xr.mean() <= .55 * w:
                continue
            offset = abs(yl.mean() - yr.mean()) / h
            symmetry = abs(xl.mean() + xr.mean() - (w - 1)) / w
            if offset <= .055 and symmetry <= .10 and min(len(yl), len(yr)) >= .24 * max(len(yl), len(yr)):
                pairs.append((offset + symmetry, left, right))
    return list(min(pairs, key=lambda row: row[0])[1:]) if pairs else []


def part_types(recipe):
    if recipe.get('condition') == 'damaged':
        return ()
    return {
        'open_ears': ('pair_ears',), 'short_ears': ('pair_ears',), 'handles': ('handle',),
        'spout': ('spout',), 'lid_knob': ('lid_knob',),
    }.get(recipe.get('attachmentType'), ())


def attachment_evidence(mesh, surface, recipe):
    holes = paired_holes(surface, recipe)
    if not holes:
        return []
    h, w = surface.mask.shape
    records = []
    for (y, x), is_open in zip(holes, registered_handle_passages(mesh, surface, holes)):
        cx, cy = float(x.mean()) / w, float(y.mean()) / h
        dx = min(.17, max(.14, 4. * np.ptp(x) / w))
        up = min(.19, max(.10, 6. * np.ptp(y) / h))
        down = min(.10, max(.065, 2. * np.ptp(y) / h))
        records.append({
            'center': [round(cx, 3), round(cy, 3)], 'throughMesh': bool(is_open),
            'region': 'ear_left' if cx < .5 else 'ear_right',
            'bboxHint': [round(float(v), 3) for v in (max(0., cx - dx), max(0., cy - up),
                                                       min(1., cx + dx), min(1., cy + down))],
        })
    return records


def structure_state(mesh, surface, recipe, views, metadata, measures, can_open, *, can_split=False):
    state = {'partTypes': part_types(recipe), 'geometryIssues': {}, 'ringViews': []}
    issues = state['geometryIssues']
    damaged = recipe.get('condition') == 'damaged'
    if damaged:
        state['preserveDamage'] = True
        return state
    if can_open and recipe.get('mouthExpected') == 'open' and measures.get('mouthState') == 'sealed':
        issues['mouth_cavity'] = '实拍确认敞口，当前模型封口。检查 mouth_top 后用 open_mouth。'
    holes = attachment_evidence(mesh, surface, recipe)
    if holes:
        state['photoEarHoles'] = holes
    elif recipe.get('attachmentType') == 'open_ears':
        state['partTypes'] = ()
    if recipe.get('attachmentType') == 'hanging_rings':
        from .hanging_rings import independent_rings

        count = independent_rings(mesh)
        state['independentRings'] = count
        if count < 2:
            angles = [a for a in ('right', 'left') if a in views and metadata.get(a, {}).get('source') == 'real_photo'
                      and metadata[a].get('role') not in ('exclude', 'reference_only')]
            if (can_split and not recipe.get('flatProfile') and count == 0 and len(holes) == 2
                    and all(h['throughMesh'] for h in holes) and angles):
                state['ringViews'] = angles
                issues['attachments'] = f'未找到独立闭环。先核对 side_{angles[0]} 实拍，再用 separate_rings。'
            elif not can_split:
                issues['attachments'] = '独立垂环未核实。请保留原材质并使用本地白模复查分件。'
            else:
                issues['attachments'] = '独立垂环未核实，需补充能同时看清固定耳孔和垂环外缘的实拍，禁止焊死。'
    return state
