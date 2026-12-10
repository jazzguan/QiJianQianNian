"""Draw source-aware half-outline / half-section diagrams for SVG and CAD."""
from __future__ import annotations

from html import escape

from .profile_geometry import pairs


def _lines(profile):
    outer = pairs(profile['outerProfile'])
    inner = pairs(profile['innerProfile'])
    height = profile['measurements']['height']['value']
    radius = max(r for r, _ in outer)
    lines = [
        ('OUTLINE', [(-r, y) for r, y in outer]),
        ('OUTLINE', [(r, y) for r, y in outer]),
        ('AXIS', [(0, -height * .08), (0, height * 1.06)]),
    ]
    if inner:
        lines.append(('INFERRED', [(0, inner[0][1]), *inner, outer[-1]]))
    return lines, height, radius


def _scale(length):
    from math import floor, log10

    unit = 10 ** floor(log10(length))
    return max(step * unit for step in (.5, 1, 2, 5, 10) if step * unit <= length)


def export_diagram(profile, title='陶瓷形制线图'):
    lines, height, radius = _lines(profile)
    scale = min(310 / height, 168 / radius)
    axis_x = 210
    bottom_y = 371

    def project(path):
        return ' '.join(f'{axis_x + x * scale:.3f},{bottom_y - y * scale:.3f}' for x, y in path)

    cal = profile['unit'] == 'mm'
    legend = '馆方尺寸或实物参照定标，轮廓为照片估计' if cal else '归一化高度，刻度为器高比例'
    bar = _scale(height * .26) if cal else .25
    bar_label = f'{bar:g} mm' if cal else '25% 器高'
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="420" height="475" viewBox="0 0 420 475" role="img">',
           '<rect width="420" height="475" fill="#fffdf8"/>',
           f'<title>{escape(title)}</title>',
           f'<text x="24" y="28" font-family="sans-serif" font-size="16" fill="#20342e">{escape(title[:28])}</text>',
           '<g fill="none" stroke-linejoin="round" stroke-linecap="round">']
    if profile['innerProfile']:
        outside = pairs(profile['outerProfile'])
        inside = pairs(profile['innerProfile'])
        polygon = project([(0, 0), *outside, *reversed(inside), (0, inside[0][1])])
        svg.extend(['<defs><pattern id="section" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">',
                    '<path d="M0 0v6" stroke="#c8ad85" stroke-width="1"/></pattern></defs>',
                    f'<polygon points="{polygon}" fill="url(#section)"/>'])
    for layer, path in lines:
        color, dash = ('#6f7971', '5 5') if layer == 'AXIS' else ('#a96324', '3 4') if layer == 'INFERRED' else ('#20342e', '')
        svg.append(f'<polyline points="{project(path)}" stroke="{color}" stroke-width="{1.4 if not dash else 1.1}" stroke-dasharray="{dash}"/>')
    end = 24 + bar * scale
    svg.extend([f'<path d="M24 427v10m0 -5H{end:.2f}m0 -5v10" stroke="#20342e" stroke-width="1.2"/>', '</g>',
                f'<text x="{end + 9:.2f}" y="436" font-family="sans-serif" font-size="11">{bar_label}</text>',
                f'<text x="24" y="455" font-family="sans-serif" font-size="11" fill="#58645d">{legend}{" · 虚线内壁为示意" if profile["innerProfile"] else ""}</text>', '</svg>'])

    entity_fields = []
    for layer, path in lines:
        for (x1, y1), (x2, y2) in zip(path, path[1:]):
            entity_fields.extend((0, 'LINE', 8, layer, 10, x1, 20, y1, 30, 0, 11, x2, 21, y2, 31, 0))
    entity_fields.extend((0, 'LINE', 8, 'SCALE', 10, 0, 20, -height * .15, 30, 0,
                          11, bar, 21, -height * .15, 31, 0))
    dxf = [0, 'SECTION', 2, 'HEADER', 9, '$ACADVER', 1, 'AC1015', 9, '$INSUNITS', 70, 4 if cal else 0,
           0, 'ENDSEC', 0, 'SECTION', 2, 'ENTITIES', *entity_fields, 0, 'ENDSEC', 0, 'EOF']
    return {'svg': '\n'.join(svg), 'dxf': '\n'.join(map(str, dxf)) + '\n'}
