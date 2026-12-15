"""Wrap photographed motifs around estimated sides without averaging whole motifs."""
import io

import numpy as np
import trimesh
from PIL import Image
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter, gaussian_filter1d, map_coordinates

from .catalog_mouths import (CATALOG_FEET, CATALOG_FOOT_RECESSES, CATALOG_RIBS, calibrated_rim,
                             exterior_source_rows, foot_section,
                             interior_floor, interior_radius, mouth_sections, rim_section)
from .config import DISPLAY_HEIGHT
from .photo_surface import apply_photo_texture, attach_photo_texture


CATALOG_HD_SIZE = 4096
_CHART_PAD = 16

# Mesh-height rows and the corresponding curves in the resized source photo.
# Empty curves pin the warp to the original projection outside the bands.
_HORIZONTAL_BANDS = {
    'cma-93946': (
        (
            # The gold lip is an arc in the photograph. Trace the front face
            # in photo coordinates and follow the same band around the rim.
            (139, ((227, 134.6), (247, 137.1), (275, 138.5), (315, 139.4), (337, 140),
                   (375, 140.2), (415, 139.3), (441, 137.8), (454, 136.1))),
            (142.5, ((232, 138), (247, 140.1), (275, 141.1), (315, 142.3), (337, 142.8),
                     (375, 142.9), (415, 141.8), (441, 140.1), (450, 139))),
            (146, ((238, 143.8), (250, 144.4), (280, 145.3), (320, 146), (340, 146.5),
                   (378, 146.4), (413, 145.8), (435, 145), (443, 144.2))),
            (154, ()), (165, ()),
        ),
        (
            # Sample the molded foot at several heights inside its front
            # contours. Exclude the contact shadow immediately under its base.
            (750, ()), (775, ()),
            (797, ((243, 795), (254, 799), (275, 806), (300, 813), (338, 817),
                   (372, 816), (396, 811), (419, 803), (431, 797))),
            (805, ((245, 801), (255, 806), (275, 814), (300, 820), (338, 824),
                   (372, 823), (396, 819), (419, 812), (430, 804))),
            (820, ((246, 810), (257, 815), (275, 822), (300, 828), (338, 830),
                   (372, 830), (396, 825), (416, 819), (426, 812))),
            (841, ((247, 812), (257, 818), (275, 825), (300, 831), (338, 835),
                   (372, 834), (396, 828), (416, 821), (425, 814))),
        ),
    ),
    'cma-111799': (
        (
            # Preserve the two exposed-clay colors. Their photographic arcs
            # belong at the same height around the foot, above the contact shadow.
            (726, ()), (738, ()),
            (767, ((295, 752), (320, 759), (350, 765), (380, 767), (409, 767.5),
                   (440, 766), (470, 762), (498, 756), (516, 751))),
            (793, ((298, 778), (323, 784), (350, 791), (379, 795), (409, 797),
                   (440, 796.5), (470, 793), (498, 786), (515, 779))),
            (819, ((306, 798), (326, 805), (350, 811), (379, 814), (409, 815.5),
                   (440, 815), (470, 812), (496, 805), (510, 799))),
        ),
    ),
    'cma-84460': (
        (
            # Brown lip and the thin blue scroll band immediately under it.
            (207, ((260, 201), (281, 205), (313, 209), (351, 211),
                   (391, 209), (420, 205), (438, 199))),
            (215, ((265, 208), (282, 213), (313, 217), (351, 219),
                   (390, 217), (420, 213), (436, 207))),
            (225, ((276, 225), (298, 229), (326, 232), (354, 234),
                   (390, 232.5), (417, 229), (430, 225))),
            (245, ()), (252, ()),
        ),
        (
            (728, ()), (738, ()),
            (774, ((247, 763), (269, 769), (298, 774), (326, 776), (352, 776.5),
                   (389, 775), (418, 770), (440, 764), (453, 758))),
            (795, ((245, 785), (269, 791), (298, 796), (326, 798), (352, 799),
                   (389, 797), (419, 793), (443, 787), (455, 781))),
            (814, ((253, 795), (275, 804), (299, 808), (326, 811), (351, 811.8),
                   (389, 811), (417, 807), (444, 798), (451, 791))),
        ),
    ),
    'cma-149955': (
        (
            (761, ()), (772, ()),
            (805, ((190, 793), (222, 799), (262, 804), (302, 808), (345, 809),
                   (381, 809.5), (413, 806), (445, 799), (459, 795))),
            (817, ((193, 804), (220, 809), (263, 813), (305, 815), (345, 817),
                   (380, 818), (412, 816), (444, 809), (459, 804))),
            (851, ((194, 832), (222, 840), (263, 844), (303, 846), (345, 847),
                   (380, 847), (414, 843), (443, 837), (457, 831))),
        ),
    ),
    'cma-140187': (
        (
            (166.5, ((258, 163), (281, 165.5), (311, 168), (345, 169), (382, 168),
                     (412, 165), (430, 162))),
            (173, ((259, 168.5), (284, 172), (312, 175), (345, 176.5), (380, 174.5),
                   (412, 171), (428, 167.5))),
            (190, ()), (208, ()),
        ),
        (
            (775, ()), (785, ()),
            (811, ((283, 805), (307, 807), (331, 810), (355, 812), (381, 812),
                   (409, 810), (431, 804), (448, 796))),
            (821, ((287, 809), (308, 814), (330, 816), (357, 818), (380, 818),
                   (410, 815), (432, 809), (447, 801))),
        ),
    ),
    'cma-134979': (
        (
            (108, ((265, 104.5), (283, 106.5), (307, 107.5), (330, 108.5), (352, 107.5),
                   (375, 106), (394, 103.5))),
            (114, ((264, 110), (284, 111.5), (307, 114), (329, 115), (353, 114), (375, 112),
                   (395, 109.5))),
            (121, ()),
            (135, ()),
        ),
        (
            (145, ()),
            (151, ()),
            (173, ((188.6, 153.2), (220.6, 163.7), (253.9, 168.9), (291.4, 172.1), (327.5, 173.0),
                   (363.6, 172.1), (401.1, 169.3), (434.4, 164.1), (466.4, 153.7))),
            (190, ((165.9, 167.4), (203.0, 179.5), (241.8, 185.6), (285.5, 189.0), (327.5, 190.0),
                   (369.5, 188.9), (413.2, 185.4), (452.0, 179.3), (489.1, 167.1))),
            (220, ((143.2, 194.8), (186.2, 208.5), (231.0, 215.2), (281.4, 219.0), (330.0, 220.0),
                   (378.6, 218.7), (429.0, 214.6), (473.8, 207.7), (516.8, 193.8))),
            (240, ((133.8, 215.7), (179.2, 229.0), (226.5, 235.5), (279.7, 239.1), (331.0, 240.0),
                   (382.3, 238.6), (435.5, 234.5), (482.8, 227.6), (528.2, 213.9))),
            (260, ((127.2, 236.9), (174.1, 249.7), (223.0, 255.9), (278.0, 259.3), (331.0, 260.0),
                   (384.0, 258.5), (439.0, 254.3), (487.9, 247.3), (534.8, 233.7))),
            (278, ((123.4, 255.1), (171.1, 268.0), (221.0, 274.1), (277.0, 277.4), (331.0, 278.0),
                   (385.0, 276.4), (441.0, 272.0), (490.9, 264.9), (538.6, 251.1))),
            (304, ((119.5, 280.3), (167.8, 293.7), (218.2, 300.0), (274.9, 303.4), (329.5, 304.0),
                   (384.1, 302.3), (440.8, 297.7), (491.2, 290.3), (539.5, 276.0))),
            (325, ((119.5, 300.2), (167.7, 314.2), (218.0, 320.9), (274.5, 324.4), (329.0, 325.0),
                   (383.5, 323.2), (440.0, 318.4), (490.3, 310.6), (538.5, 295.5))),
            (345, ((120.5, 319.6), (168.5, 334.0), (218.7, 340.8), (275.2, 344.4), (329.5, 345.0),
                   (383.8, 343.1), (440.3, 338.1), (490.5, 330.1), (538.5, 314.6))),
            (367, ((123.3, 341.5), (170.6, 355.9), (220.0, 362.7), (275.5, 366.3), (329.0, 367.0),
                   (382.5, 365.1), (438.0, 360.2), (487.4, 352.3), (534.7, 336.8))),
            (393, ((128.0, 367.7), (174.4, 381.9), (222.7, 388.7), (277.1, 392.3), (329.5, 393.0),
                   (381.9, 391.2), (436.3, 386.5), (484.6, 378.7), (531.0, 363.5))),
            (412, ((130.8, 386.9), (176.3, 401.0), (223.7, 407.7), (277.1, 411.3), (328.5, 412.0),
                   (379.9, 410.3), (433.3, 405.6), (480.7, 397.9), (526.2, 383.0))),
            (432, ((135.6, 407.1), (180.0, 421.1), (226.3, 427.7), (278.3, 431.3), (328.5, 432.0),
                   (378.7, 430.2), (430.7, 425.5), (477.0, 417.9), (521.4, 403.0))),
            (456, ((141.2, 431.2), (184.2, 445.2), (229.0, 451.9), (279.4, 455.4), (328.0, 456.0),
                   (376.6, 454.2), (427.0, 449.4), (471.8, 441.6), (514.8, 426.6))),
            (478, ((147.9, 453.4), (189.3, 467.3), (232.5, 473.9), (281.2, 477.4), (328.0, 478.0),
                   (374.8, 476.1), (423.5, 471.3), (466.7, 463.5), (508.1, 448.4))),
            (496, ((153.6, 471.7), (193.7, 485.4), (235.6, 491.9), (282.6, 495.4), (328.0, 496.0),
                   (373.4, 494.2), (420.4, 489.5), (462.3, 481.8), (502.4, 467.0))),
            (514, ((158.3, 489.9), (197.2, 503.4), (237.8, 509.9), (283.5, 513.4), (327.5, 514.0),
                   (371.5, 512.3), (417.2, 507.7), (457.8, 500.2), (496.7, 485.7))),
            (534, ((164.0, 510.0), (201.6, 523.4), (240.8, 529.9), (285.0, 533.3), (327.5, 534.0),
                   (370.0, 532.3), (414.2, 527.8), (453.4, 520.5), (491.0, 506.1))),
            (555, ((169.6, 531.1), (205.8, 544.5), (243.6, 550.9), (286.1, 554.3), (327.0, 555.0),
                   (367.9, 553.3), (410.4, 548.9), (448.2, 541.6), (484.4, 527.3))),
            (570, ((174.4, 546.3), (209.5, 559.5), (246.1, 565.9), (287.3, 569.3), (327.0, 570.0),
                   (366.7, 568.4), (407.9, 564.0), (444.5, 556.8), (479.6, 542.8))),
            (594, ((181.0, 571.1), (214.6, 583.9), (249.6, 590.0), (289.0, 593.3), (327.0, 594.0),
                   (365.0, 592.5), (404.4, 588.3), (439.4, 581.4), (473.0, 567.9))),
            (612, ((186.7, 590.3), (218.8, 602.4), (252.4, 608.2), (290.1, 611.4), (326.5, 612.0),
                   (362.9, 610.5), (400.6, 606.6), (434.2, 600.0), (466.3, 587.2))),
            (634, ((192.4, 613.3), (223.2, 624.9), (255.4, 630.4), (291.6, 633.4), (326.5, 634.0),
                   (361.4, 632.6), (397.6, 628.7), (429.8, 622.4), (460.6, 610.1))),
            (659, ((198.1, 638.5), (227.7, 649.9), (258.7, 655.4), (293.5, 658.4), (327.0, 659.0),
                   (360.5, 657.6), (395.3, 653.9), (426.3, 647.8), (455.9, 635.7))),
            (682, ((202.8, 661.3), (231.4, 672.7), (261.2, 678.3), (294.7, 681.3), (327.0, 682.0),
                   (359.3, 680.7), (392.8, 677.1), (422.6, 671.0), (451.2, 659.0))),
            (701, ((205.7, 680.0), (233.6, 691.6), (262.7, 697.2), (295.5, 700.3), (327.0, 701.0),
                   (358.5, 699.7), (391.3, 696.1), (420.4, 690.0), (448.3, 678.0))),
            (723, ((207.5, 701.6), (234.9, 713.4), (263.4, 719.1), (295.6, 722.3), (326.5, 723.0),
                   (357.4, 721.7), (389.6, 717.9), (418.1, 711.7), (445.5, 699.4))),
            (747, ((209.4, 725.0), (236.3, 737.2), (264.4, 743.1), (296.1, 746.3), (326.5, 747.0),
                   (356.9, 745.6), (388.6, 741.6), (416.7, 735.1), (443.6, 722.3))),
            (771, ((209.4, 748.1), (236.3, 760.9), (264.4, 767.0), (296.1, 770.3), (326.5, 771.0),
                   (356.9, 769.5), (388.6, 765.3), (416.7, 758.5), (443.6, 745.1))),
            (798, ((210.3, 774.1), (236.9, 787.3), (264.7, 793.7), (295.9, 797.2), (326.0, 798.0),
                   (356.1, 796.5), (387.3, 792.3), (415.1, 785.2), (441.7, 771.4))),
            (812, ((205, 793), (231, 801), (261, 808), (292, 814), (326, 816), (360, 815),
                   (396, 810), (422, 803), (446, 796))),
            (824, ((208, 799), (232, 809), (261, 820), (292, 825), (326, 829), (360, 827.5),
                   (396, 822), (422, 813), (445, 803))),
            (832, ((211, 808), (234, 819), (261, 827), (292, 832), (326, 834.5), (360, 834),
                   (396, 830), (423, 821), (445, 811))),
            (841, ((214, 815), (236, 824), (261, 831), (294, 835), (326, 837.5), (360, 837),
                   (396, 832), (423, 825), (443, 817))),
        ),
    ),
    'cma-140168': (
        (
            (147, ((294, 144), (311, 146), (329, 147.5), (349, 148), (368, 147.5), (387, 146),
                   (403, 144))),
            (154, ((294, 150), (312, 152), (330, 154), (350, 155), (368, 154.5), (387, 152.5),
                   (401, 150))),
            (159, ()),
            (175, ()),
        ),
        (
            (752, ()),
            (772, ()),
            (806, ((233, 789), (249, 795), (275, 801), (307, 806), (351, 810), (391, 807.5),
                   (421, 801), (450, 795), (473, 790))),
            (821, ((234, 800), (249, 807), (278, 815), (312, 821), (351, 824), (391, 822),
                   (426, 815), (453, 807), (472, 800))),
            (832, ((234, 807), (250, 814), (280, 823), (314, 829), (353, 834), (393, 832),
                   (427, 824), (453, 816), (471, 807))),
            (843, ((235, 811), (251, 818), (279, 827), (314, 835), (354, 839), (394, 836),
                   (426, 828), (451, 820), (469, 812))),
        ),
    ),
    'cma-284746': (
        (
            (766, ()),
            (782, ()),
            (809, ((260, 794), (278, 800.5), (303, 805), (331, 808.5), (359, 809.8), (387, 809),
                   (416, 805.7), (444, 800.2), (462, 795))),
            (818, ((259, 801.4), (276, 806.1), (302, 811.3), (330, 814.8), (359, 816.5),
                   (386, 815.8), (414, 812.8), (443, 805.7), (463, 799.5))),
            (834, ((260, 809), (276, 818), (302, 825), (330, 831.5), (361, 833), (389, 831.7),
                   (416, 825.6), (443, 818), (462, 808.7))),
            (838, ((261, 811), (279, 822), (301, 828.0), (330, 833.5), (361, 836), (388, 834.5),
                   (418, 829), (444, 820.7), (461, 811))),
        ),
    ),
    'cma-311692': (
        (
            (726, ()), (735, ()),
            (755, ((256, 744), (276, 749), (305, 754), (334, 757), (363, 759),
                   (394, 757), (422, 754), (452, 747), (474, 740))),
            (787, ((255, 772), (275, 779), (301, 785), (330, 789), (363, 790.5),
                   (394, 790), (423, 786), (452, 780), (474, 772))),
            (795, ((256, 775), (276, 783), (301, 788), (330, 792), (363, 792.5),
                   (394, 792), (423, 789), (451, 783), (471, 777))),
        ),
    ),
    'cma-137198': (
        (
            (452, ()), (460, ()),
            (516, ((211, 493), (245, 499), (275, 505), (310, 509), (348, 513), (390, 515),
                   (449, 516), (490, 515), (530, 512), (570, 509.5), (610, 505.5), (650, 498.5), (696, 489))),
            (558, ()), (565, ()),
        ),
        (
            (611, ()), (619, ()),
            (661, ((277, 639), (300, 645), (330, 650), (370, 655), (412, 659), (455, 660.5),
                   (500, 658.5), (540, 654), (580, 648), (608, 642), (632, 633.5))),
            (687, ((287, 659), (309, 671), (336, 677), (370, 682), (404, 685), (452, 687),
                   (495, 686), (536, 682), (567, 677), (597, 670), (622, 659))),
            # Frame three complete panels, with the repeat landing between panels.
            (697, ((321, 681), (329, 684.5), (351, 689), (383, 693), (415, 696), (455, 696.5),
                   (495, 696), (533, 692), (563, 686.5), (574, 682.3))),
            (733, ((338, 720.1), (350, 723), (400, 730), (450, 733),
                   (500, 732), (539, 727.5), (564, 719.2))),
            (761, ((349, 749.7), (354, 751), (381, 756), (415, 760), (453, 760.8),
                   (488, 760), (520, 757.8), (559, 752))),
            (774, ((349, 754.6), (359, 758), (382, 762), (415, 766), (453, 769),
                   (488, 767.5), (520, 764.5), (559, 757.4))),
        ),
    ),
}


def _overlap_weight(first, second, entering, *, feather=7):
    """Follow a low-disagreement seam in each overlap and feather only its edge."""
    height, width = first.shape[:2]
    columns = np.arange(width)
    delta = np.mean(np.abs(first - second), axis=2)
    center = (columns - (width - 1) / 2) / width
    cost = gaussian_filter(delta, (2, 1)) + 38 * center**2
    backtrack = np.zeros((height, width), dtype=np.int8)
    score = cost[0]
    for row in range(1, height):
        candidates = np.stack([
            np.r_[np.inf, score[:-1] + 1.2],
            score,
            np.r_[score[1:] + 1.2, np.inf],
        ])
        step = candidates.argmin(axis=0)
        backtrack[row] = step - 1
        score = cost[row] + candidates[step, columns]
    seam = np.empty(height, dtype=int)
    seam[-1] = score.argmin()
    for row in range(height - 1, 0, -1):
        seam[row - 1] = seam[row] + backtrack[row, seam[row]]
    offset = columns[None, :] - seam[:, None]
    weight = np.clip(.5 + (offset if entering else -offset) / feather, 0, 1)
    weight[:, 0] = 0 if entering else 1
    weight[:, -1] = 1 if entering else 0
    return weight[:, :, None]


def _row_extents(surface, spec):
    mask = surface.mask
    _, top, _, _ = surface.projection['sourceBounds']
    rows, columns = np.where(mask)
    rows_present = np.unique(rows)
    left = np.full(mask.shape[0], mask.shape[1])
    right = np.full(mask.shape[0], -1)
    np.minimum.at(left, rows, columns)
    np.maximum.at(right, rows, columns)
    y = np.arange(mask.shape[0])
    left = np.interp(y, rows_present, left[rows_present])
    right = np.interp(y, rows_present, right[rows_present])
    if spec:
        origin = surface.projection['sourceBounds'][0]
        levels, body_left, body_right = np.asarray(spec['shoulder']).T
        covered = (y + top >= levels[0]) & (y + top <= levels[-1])
        left[covered] = np.interp(y[covered] + top, levels, body_left) - origin
        right[covered] = np.interp(y[covered] + top, levels, body_right) - origin
    return left, right


def _visible_body_extents(surface, spec, left, right):
    """Exclude foreground handles that are already sampled on their own chart."""
    from scipy.ndimage import maximum_filter1d

    from .catalog_handles import polygon_mask

    origin, top, _, _ = surface.projection['sourceBounds']
    center = (left + right) * .5
    trim = np.zeros((2, len(left)))
    for handle in spec['handles']:
        if not handle.mirrored:
            continue
        rows, columns = np.where(polygon_mask(handle.outline, surface.mask.shape, origin, top))
        if not len(rows):
            continue
        if np.median(columns - center[rows]) < 0:
            np.maximum.at(trim[0], rows, columns + 5 - left[rows])
        else:
            np.maximum.at(trim[1], rows, right[rows] - columns + 5)
    shift = gaussian_filter(maximum_filter1d(trim, size=7, axis=1), (0, 4))
    return np.minimum(left + shift[0], center - 4), np.maximum(right - shift[1], center + 4)


def angular_photo_atlas(surface, spec=None, size=1536, mouth=None, *,
                        side_slope=.0075, side_bounds=None, side_limit=.96):
    return _angular_photo(surface, spec, size, size, mouth, side_slope=side_slope,
                          side_bounds=side_bounds, side_limit=side_limit)


def _rectify_bands(row, fraction, center, radius, source_bounds, bands):
    """Pull each measured contour onto a level texture row without blurring the paint."""
    left, top, _, _ = source_bounds
    x = (center + radius * fraction).astype(np.float32)
    y = np.broadcast_to(row[:, None], x.shape).astype(np.float32)
    for band in bands:
        levels = np.array([level - top for level, _ in band])
        covered = (row >= levels[0]) & (row <= levels[-1])
        source_x = np.interp(levels, row, center[:, 0])[:, None]
        source_x = source_x + np.interp(levels, row, radius[:, 0])[:, None] * fraction
        source_y = np.broadcast_to(levels[:, None], source_x.shape).astype(np.float32)
        for i, (_, points) in enumerate(band):
            if points:
                px, py = np.asarray(points).T
                columns = px[0] + np.ptp(px) * (1 + fraction) / 2
                source_x[i] = columns - left
                source_y[i] = PchipInterpolator(px, py)(columns) - top
        x[covered] = PchipInterpolator(levels, source_x, axis=0)(row[covered])
        y[covered] = PchipInterpolator(levels, source_y, axis=0)(row[covered])
    return x, y


def _finish_underside(angular, *, level_foot=False):
    """Fade the unobserved base to the color of the adjacent photographed ceramic."""
    pixels = np.array(angular)
    if level_foot:
        # On these plain round feet, broad angular changes stretch into rays
        # under the vessel. Keep each foot band's color and its fine grain.
        foot_rows = max(2, round(len(pixels) * .052))
        foot = pixels[-foot_rows:].astype(np.float32)
        slow = gaussian_filter1d(foot, 12.5, axis=1, mode='wrap')
        tone = np.median(foot, axis=1, keepdims=True)
        weight = np.clip(np.linspace(0, 1 / .66, foot_rows, dtype=np.float32), 0, 1)[:, None, None]
        foot += (tone + np.clip(foot - slow, -7, 7) - foot) * weight**2 * (3 - 2 * weight)
        pixels[-foot_rows:] = np.rint(foot).clip(0, 255).astype(np.uint8)
    rows = max(2, round(len(pixels) * .014))
    band = pixels[-2 * rows:-(rows // 2)]
    color = np.median(band, axis=(0, 1)).astype(np.float32)
    weight = np.linspace(0, 1, rows, dtype=np.float32)[:, None, None]
    weight = weight**2 * (3 - 2 * weight)
    pixels[-rows:] = np.rint(pixels[-rows:] + (color - pixels[-rows:]) * weight).astype(np.uint8)
    pixels[:, -1] = pixels[:, 0]
    return Image.fromarray(pixels)


def _angular_photo(surface, spec, width, height, mouth, *, side_slope=.0075,
                   side_bounds=None, side_limit=.96, device='cpu', sharpen=False, albedo=None,
                   bands=(), source_extent=.85, blend_foot=False, front_projection=False, glaze_join=()):
    photo = albedo if albedo is not None else getattr(surface, 'texture_atlas', None) if sharpen else None
    pixels = np.asarray(surface.atlas if photo is None else photo, dtype=np.float32)
    photo_height, photo_width = surface.mask.shape
    pixel_height, pixel_width = pixels.shape[:2]
    left, right = _row_extents(surface, spec)
    if albedo is not None and spec and any(handle.mirrored for handle in spec['handles']):
        left, right = _visible_body_extents(surface, spec, left, right)
    depth = np.linspace(0, photo_height - 1, height)
    row = depth
    if mouth:
        top = surface.projection['sourceBounds'][1]
        row = exterior_source_rows(row + top, top, mouth) - top
    center = np.interp(row, np.arange(photo_height), (left + right) / 2)[:, None]
    radius = np.interp(row, np.arange(photo_height), (right - left) / 2)[:, None]
    if mouth and mouth.profile:
        # Top rows in the photo include the shoulder at either end of the lip.
        # Sample inside the measured neck width until the neck reaches the body.
        sections, neck_centers, neck_radii = mouth_sections(surface, mouth)
        weight = np.clip((42 - depth) / 27, 0, 1)[:, None]
        weight = weight**2 * (3 - 2 * weight)
        origin = surface.projection['sourceBounds'][0]
        lip_center = np.interp(depth + top, sections, neck_centers)[:, None] - origin
        lip_radius = np.interp(depth + top, sections, neck_radii)[:, None] * .97
        center += (lip_center - center) * weight
        radius += (np.minimum(lip_radius, radius) - radius) * weight
    use_cuda = str(device).startswith('cuda')
    if use_cuda:
        import torch
        from torch.nn.functional import grid_sample

        source = torch.from_numpy(np.ascontiguousarray(np.moveaxis(pixels, -1, 0)))
        source = source.unsqueeze(0).to(device)

    def sample(fraction, midpoint=center, half_width=radius):
        if bands:
            x, y = _rectify_bands(row, fraction, midpoint, half_width,
                                  surface.projection['sourceBounds'], bands)
        else:
            x = midpoint + half_width * fraction
            y = np.broadcast_to(row[:, None], x.shape)
        if use_cuda:
            coordinates = np.stack((x * (2 / (photo_width - 1)) - 1,
                                    y * (2 / (photo_height - 1)) - 1), axis=-1, dtype=np.float32)
            grid = torch.from_numpy(coordinates).unsqueeze(0).to(device)
            sampled = grid_sample(source, grid, mode='bicubic' if sharpen else 'bilinear',
                                  padding_mode='border', align_corners=True)
            return sampled[0].permute(1, 2, 0).cpu().numpy()
        x = x * ((pixel_width - 1) / (photo_width - 1))
        y = y * ((pixel_height - 1) / (photo_height - 1))
        if sharpen:
            import cv2

            return cv2.remap(pixels, x.astype(np.float32), y.astype(np.float32),
                             cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        return np.stack([
            map_coordinates(channel, [y, x], order=1, mode='nearest')
            for channel in np.moveaxis(pixels, -1, 0)
        ], axis=-1)

    if albedo is not None:
        return _periodic_albedo(sample, width, source_extent=source_extent, blend_foot=blend_foot,
                                front_projection=front_projection, glaze_join=glaze_join)

    angles = np.linspace(0, 360, width)
    atlas = sample(np.sin(np.radians(angles)))
    side_center, side_radius = center, radius
    if side_bounds is not None:
        inner_left, inner_right = [np.interp(row, np.arange(photo_height), edge)[:, None]
                                   for edge in side_bounds.T]
        side_center = (inner_left + inner_right) * .5
        side_radius = (inner_right - inner_left) * .5
    for middle, direction in ((90, 1), (270, -1)):
        offset = angles - middle
        side = np.flatnonzero(np.abs(offset) <= 43)
        front = offset[side] < -19
        rear = offset[side] > 19
        # One continuous photograph strip crosses each side. Its detail is
        # sampled at a steady rate, even at the point tangent to the camera.
        coordinates = .67 + side_slope * offset[side]
        patch = sample(direction * np.minimum(side_limit, coordinates), side_center, side_radius)
        original = atlas[:, side]
        if sharpen:
            original_low, patch_low = (_texture_tone(pixels) for pixels in (original, patch))
        else:
            original_low = gaussian_filter(original, (7, 10, 0))
            patch_low = gaussian_filter(patch, (7, 10, 0))
        for overlap, entering in ((front, True), (rear, False)):
            a, b = original[:, overlap], patch[:, overlap]
            if sharpen:
                a_detail = a - original_low[:, overlap]
                b_detail = b - patch_low[:, overlap]
                pattern_weight = _overlap_weight(a_detail, b_detail, entering,
                                                 feather=max(7, width // 200))
            else:
                pattern_weight = _overlap_weight(a, b, entering)
            tone_weight = np.linspace(0, 1, a.shape[1])[None, :, None]
            tone_weight = tone_weight**2 * (3 - 2 * tone_weight)
            if not entering:
                tone_weight = 1 - tone_weight
            a_low, b_low = original_low[:, overlap], patch_low[:, overlap]
            detail = a - a_low + (b - b_low - a + a_low) * pattern_weight
            patch[:, overlap] = a_low + (b_low - a_low) * tone_weight + detail
        atlas[:, side] = patch
    if sharpen:
        # Restore mild contrast lost while projecting the photographed motif.
        # Limit the correction so glaze transitions and existing seams stay soft.
        import cv2

        padded = np.pad(atlas, ((0, 0), (8, 8), (0, 0)), mode='wrap')
        local = cv2.GaussianBlur(padded, (0, 0), sigmaX=1.3)[:, 8:-8]
        atlas += np.clip((atlas - local) * .28, -3.5, 3.5)
        atlas[:, -1] = atlas[:, 0]
    return Image.fromarray(np.clip(np.rint(atlas), 0, 255).astype(np.uint8))


def _periodic_albedo(sample, width, *, source_extent=.85, blend_foot=False,
                     front_projection=False, glaze_join=()):
    """Repeat one sharp photo tile twice, with a narrow join at the two sides."""
    import cv2

    count = (width + 1) // 2
    phase = np.arange(count, dtype=np.float32) / count

    def position(turn):
        # Maintain enough horizontal sampling at glancing angles, where a
        # plain sinusoidal projection otherwise degenerates to one pixel.
        photo_position = np.sin(np.pi * turn / 2)
        coordinate = .92 * (.57 * photo_position + .43 * turn)
        side = np.clip((np.abs(turn) - .55) / .45, 0, 1)
        coordinate -= np.sign(turn) * (.92 - source_extent) * side**2 * (3 - 2 * side)
        if front_projection:
            # Keep the measured relief proportions near the front and back.
            # End the transition at 68° before cubic sampling and the side join.
            angle = 90 * np.abs(turn)
            weight = np.clip((68 - angle) / (68 - 24), 0, 1)
            coordinate += (photo_position - coordinate) * weight**2 * (3 - 2 * weight)
        return coordinate

    tile = sample(position(2 * phase - 1))
    overlap = max(2, round(count * .055))
    offset = np.arange(-overlap, overlap) / count
    x = 2 * offset
    from_end = sample(position(1 + x))
    from_start = sample(position(-1 + x))
    # Match just the two sides' low-frequency color difference. This
    # removes the visible jump on plain glaze while retaining sharp motifs.
    def seam_taper(distance):
        t = np.clip(1 - np.abs(distance) / .15, 0, 1)
        return (t**2 * (3 - 2 * t)).astype(np.float32)

    if blend_foot:
        # Keep the calibrated color transition on the turquoise vase.
        differences = from_end - from_start
        bias = np.median(differences, axis=1, keepdims=True)
        scatter = np.median(np.abs(differences - bias), axis=(1, 2), keepdims=True)
        uniform = np.clip((18 - scatter) / 13, 0, 1)
        bias = gaussian_filter((bias * uniform).clip(-18, 18), (max(2, len(tile) / 100), 0, 0)) * .5
        tile += bias * (seam_taper(phase) - seam_taper(phase - 1))[None, :, None]
        from_end -= bias * seam_taper(offset)[None, :, None]
        from_start += bias * seam_taper(offset)[None, :, None]
    else:
        luma = np.array([.2126, .7152, .0722], dtype=np.float32)
        end_light = np.log(np.maximum(from_end @ luma, 7))
        start_light = np.log(np.maximum(from_start @ luma, 7))
        delta = end_light - start_light
        bias = np.median(delta, axis=1, keepdims=True)
        scatter = np.median(np.abs(delta - bias), axis=1, keepdims=True)
        contrast = np.maximum(np.median(np.abs(end_light - np.median(end_light, axis=1, keepdims=True)), axis=1, keepdims=True),
                              np.median(np.abs(start_light - np.median(start_light, axis=1, keepdims=True)), axis=1, keepdims=True))
        # Only correct broad luminance disagreement on similar, low-contrast
        # material. Multiplicative exposure keeps the sampled glaze chroma.
        uniform = np.clip(1 - np.maximum(scatter, contrast) / .15, 0, 1)
        gain = (.5 * gaussian_filter(bias.clip(-.23, .23) * uniform, (4, 0)))[..., None]
        tile *= np.exp(gain * (seam_taper(phase) - seam_taper(phase - 1))[None, :, None])
        from_end *= np.exp(-gain * seam_taper(offset)[None, :, None])
        from_start *= np.exp(gain * seam_taper(offset)[None, :, None])
    # Use the same seam for both repeats. Only a few texels around the
    # lowest-mismatch path mix colors from different parts of the photo.
    weight = _overlap_weight(from_end, from_start, True, feather=max(5, width // 360))
    delta = from_start - from_end
    joined = from_end + delta * weight
    height = len(tile)
    if glaze_join:
        # Feather only the broad shade difference in the plain portions of the
        # join. The observed fine lines and iron color stay on the selected side.
        rows = np.linspace(0, 1, height, dtype=np.float32)[:, None, None]
        support = np.zeros_like(rows)
        for start, end in glaze_join:
            ramp = np.clip(np.minimum(rows - start, end - rows) / .035, 0, 1)
            support = np.maximum(support, ramp**2 * (3 - 2 * ramp))
        mix = np.linspace(0, 1, 2 * overlap, dtype=np.float32)[None, :, None]
        mix = mix**2 * (3 - 2 * mix)
        low = cv2.GaussianBlur(delta, (0, 0), sigmaX=9, sigmaY=9).clip(-12, 12)
        iron = np.maximum(from_end[..., 0] - from_end[..., 1], from_start[..., 0] - from_start[..., 1])
        support = support * (1 - np.clip((iron[..., None] - 7) / 24, 0, 1))
        joined += (mix - weight) * low * support
    if blend_foot:
        # The turquoise foot's narrow bands have little pigment variation.
        # Match the slow component over the whole overlap, keeping the local
        # texture on either side of the selected fine seam.
        depth = np.linspace(0, 1, height, dtype=np.float32)[:, None, None]
        foot = np.clip((depth - .93) / .035, 0, 1)
        transition = np.linspace(0, 1, 2 * overlap, dtype=np.float32)[None, :, None]
        transition = transition**2 * (3 - 2 * transition)
        low = cv2.GaussianBlur(delta, (0, 0), 6, sigmaY=4)
        joined += (transition - weight) * low * foot**2 * (3 - 2 * foot)
    tile[:, np.arange(-overlap, overlap) % count] = joined
    if blend_foot:
        # The underside is unobserved. Fade to the sampled foot glaze only
        # where the atlas collapses to the bottom of the model.
        underside = np.clip((depth - .989) / .011, 0, 1)
        color = np.median(tile[int(height * .987):int(height * .995)], axis=(0, 1))
        tile += (color - tile) * underside**2 * (3 - 2 * underside)
    columns = ((np.linspace(0, 1, width, dtype=np.float32) + .25) * 2 % 1) * count
    xmap = np.broadcast_to(columns[None, :], (height, width)).copy()
    ymap = np.broadcast_to(np.arange(height, dtype=np.float32)[:, None], (height, width)).copy()
    full = cv2.remap(tile, xmap, ymap, cv2.INTER_CUBIC, borderMode=cv2.BORDER_WRAP)
    full[:, -1] = full[:, 0]
    return Image.fromarray(np.rint(full).clip(0, 255).astype(np.uint8))


def _albedo_cavity(angular, width, height, *, open_mouth, glaze=None, rim_depth=None):
    """Transfer rim colors and use a constant glaze deeper in the interior."""
    if glaze is None:
        band = np.asarray(angular)[:max(6, angular.height // 45)]
        glaze = np.median(band, axis=(0, 1)).astype(np.float32)
    if rim_depth is None:
        rim_depth = .04 if open_mouth else 1 / 7
    rim = np.asarray(angular.crop((0, 0, angular.width, 6)).resize((width, 1), Image.Resampling.BOX))
    # This is a material transition near the rim. The inner wall has a
    # constant base color; the renderer supplies all illumination.
    t = np.linspace(0, 1, height, dtype=np.float32)[:, None, None]
    weight = np.clip(1 - t / rim_depth, 0, 1)
    color = glaze + (rim.astype(np.float32) - glaze) * weight**2 * (3 - 2 * weight)
    color[:, -1] = color[:, 0]
    return Image.fromarray(np.rint(color).clip(0, 255).astype(np.uint8))


def _texture_tone(pixels):
    """Match illumination separately from fine motifs around a chart overlap."""
    import cv2

    h, w = pixels.shape[:2]
    small = cv2.resize(pixels, (max(2, w // 4), max(2, h // 4)), interpolation=cv2.INTER_AREA)
    filtered = cv2.GaussianBlur(small, (0, 0), sigmaX=4, sigmaY=3)
    return cv2.resize(filtered, (w, h), interpolation=cv2.INTER_LINEAR)


def texture_catalog_mesh(mesh, surface, spec=None, *, size=1536, mouth=None):
    """Use separate texture charts for the exterior, attachments and inside."""
    atlas = catalog_atlas(surface, spec, size=size, mouth=mouth)
    if spec or mouth:
        mouth_start = size + size // 2 + (size // 2 if spec else 0)
        mesh = _texture_charts(mesh, surface, spec, mouth, atlas, size, size // 2, mouth_start)
    return attach_photo_texture(mesh, atlas, mesh.visual.uv)


def catalog_atlas(surface, spec=None, *, size=1536, mouth=None):
    angular = angular_photo_atlas(surface, spec, size, mouth)
    if not spec and not mouth:
        atlas = angular
    else:
        # Angular seam UVs can extend beyond one revolution on duplicated faces.
        # Repeat that part of the texture before starting the attachment chart.
        gutter = size // 2
        attachment_width = size // 2 if spec else 0
        mouth_strip = _mouth_texture(angular, mouth, surface) if mouth else None
        mouth_start = size + gutter + attachment_width
        atlas = Image.new('RGB', (mouth_start + (mouth_strip.width if mouth_strip else 0), size))
        atlas.paste(angular)
        atlas.paste(angular.crop((1, 0, gutter + 1, size)), (size, 0))
        if spec:
            inset = surface.atlas.resize((attachment_width, size), Image.Resampling.LANCZOS)
            atlas.paste(inset, (size + gutter, 0))
        if mouth_strip:
            atlas.paste(mouth_strip, (mouth_start, 0))
    buffer = io.BytesIO()
    atlas.save(buffer, format='JPEG', quality=95, subsampling=0)
    return Image.open(io.BytesIO(buffer.getvalue()))


def _mouth_texture(angular, mouth, surface, *, width=None, height=None, wrap=True):
    """Continue the photo's lip colors over the rim and shade the estimated cavity."""
    width = angular.height // 3 if width is None else width
    height = angular.height if height is None else height
    rim = np.asarray(angular.crop((0, 0, angular.width, 4)).resize((width, 1), Image.Resampling.BOX))[0]
    glaze = np.median(np.asarray(angular)[:max(4, angular.height // 140)], axis=(0, 1))
    left, top, _, bottom = surface.projection['sourceBounds']
    if mouth.inner_row:
        center = (mouth.left + mouth.right) // 2 - left
        span = mouth.opening // 6
        row = mouth.inner_row - top
        glaze = np.median(np.asarray(surface.atlas)[row:row + 2, center - span:center + span], axis=(0, 1))
    depth = np.linspace(0, 1, height)[:, None, None]
    if mouth.profile:
        depth *= interior_floor(top, bottom, mouth) - top
        lip = np.exp(-(np.maximum(depth - 2, 0) / 7)**1.5)
        shade = .44 + .56 * np.exp(-depth / 112)
        color = (glaze + (rim[None, :, :] - glaze) * lip) * shade
    elif mouth.opening:
        lip = np.exp(-depth * 45)
        shade = .14 + .86 * np.exp(-depth * (3.5 + .9 * (bottom - top) / mouth.opening))
        color = (glaze + (rim[None, :, :] - glaze) * lip) * shade
    else:
        color = np.broadcast_to(glaze, (height, width, 3)).copy()
    rng = np.random.default_rng(mouth.left)
    grain = gaussian_filter(rng.normal(0, 1, (height, width)), (.85, .85))
    color += grain[:, :, None] * (2.2 if mouth.opening else 5)
    image = np.clip(np.rint(color), 0, 255).astype(np.uint8)
    if not wrap:
        image[:, -1] = image[:, 0]
        return Image.fromarray(image)
    return Image.fromarray(np.concatenate([image, image[:, 1:width // 2 + 4]], axis=1))


def _project_charts(mesh, surface, spec, mouth, *, match_vessel=False, foot=None):
    from .catalog_handles import polygon_mask

    left, top, right, bottom = surface.projection['sourceBounds']
    width = right - left
    scale = (bottom - top) / DISPLAY_HEIGHT
    x, y, z = mesh.vertices.T
    px = x * scale + (left + right) / 2
    py = bottom - y * scale
    row_left, row_right = _row_extents(surface, spec)
    rows = np.arange(top, bottom + 1)
    if mouth and not spec and (mouth.profile or match_vessel):
        rows, centers, radii = mouth_sections(surface, mouth, foot=foot)
        row_left, row_right = centers - radii - left, centers + radii - left
    elif mouth:
        rim_left, rim_right = calibrated_rim(rows, row_left + left, row_right + left, top, mouth)
        centers, radii = (rim_left + rim_right) / 2, (rim_right - rim_left) / 2
        if mouth.profile:
            centers, radii = rim_section(rows, centers, radii, top, mouth)
        if foot:
            centers, radii = foot_section(rows, centers, radii, bottom, foot)
        row_left, row_right = centers - radii - left, centers + radii - left
    center = np.interp(py, rows, (row_left + row_right) / 2) + left

    face_x, face_y, face_z = np.column_stack([px, py, z * scale])[mesh.faces].mean(axis=1).T
    attachment = np.zeros(len(mesh.faces), dtype=bool)
    if spec:
        ix = np.clip(np.rint(face_x - left).astype(int), 0, width)
        iy = np.clip(np.rint(face_y - top).astype(int), 0, bottom - top)
        for handle in spec['handles']:
            footprint = polygon_mask(handle.outline, surface.mask.shape, left, top)
            ys, depth = np.asarray(handle.depth).T
            mid = np.interp(face_y, ys, depth)
            distance = np.abs((np.abs(face_z) if handle.mirrored else face_z) - mid)
            attachment |= footprint[iy, ix] & (distance <= handle.thickness + 2)

    interior = np.zeros(len(mesh.faces), dtype=bool)
    if mouth:
        face_center = np.interp(face_y, rows, (row_left + row_right) / 2) + left
        radial_x = face_x - face_center
        radial = np.hypot(radial_x, face_z)
        normal = mesh.face_normals
        outward = (normal[:, 0] * radial_x + normal[:, 2] * face_z) / np.maximum(radial, .01)
        exterior_radius = np.interp(face_y, rows, (row_right - row_left) / 2)
        floor = interior_floor(top, bottom, mouth)
        rim = (face_y < top + max(2.7, scale * .16)) & (normal[:, 1] > .45)
        inner_radius = interior_radius(np.maximum(face_y - top, 0), exterior_radius, mouth)
        inner_wall = (face_y <= floor + 3) & (radial < exterior_radius + 3) & (outward < -.06)
        inner_base = (np.abs(face_y - floor) <= scale * .43) & (normal[:, 1] > .32) & (
            radial < inner_radius + scale * .18
        )
        if mouth.profile and spec:
            # The ears' projected footprints can overlap the inner wall in the
            # photograph. The actual cavity remains a separate texture chart.
            cavity = radial <= inner_radius + max(1.8, scale * .09)
            attachment &= ~(cavity & (inner_wall | inner_base))
        interior = (rim | ((inner_wall | inner_base) if mouth.opening else False)) & ~attachment
    return px, center, attachment, interior


def _texture_charts(mesh, surface, spec, mouth, atlas, size, gutter, mouth_start):
    left, top, right, bottom = surface.projection['sourceBounds']
    width = right - left
    scale = (bottom - top) / DISPLAY_HEIGHT
    px, center, attachment, select = _project_charts(mesh, surface, spec, mouth)
    body = apply_photo_texture(mesh, atlas, center_x=(center - (left + right) / 2) / scale)

    # Duplicate only the vertices whose faces move to a different chart.
    faces = body.faces.copy()
    uv = body.visual.uv.copy()
    uv[:, 0] = (uv[:, 0] * (size - 1) + .5) / atlas.width
    uv[:, 1] = (uv[:, 1] * (atlas.height - 1) + .5) / atlas.height
    indices, inverse = np.unique(mesh.faces[attachment], return_inverse=True)
    faces[attachment] = len(body.vertices) + inverse.reshape(-1, 3)
    u = np.clip((px[indices] - left) / width, 0, 1)
    v = np.clip(mesh.vertices[indices, 1] / DISPLAY_HEIGHT, 0, 1)
    direct = np.column_stack([
        (size + gutter + .5 + u * (size // 2 - 1)) / atlas.width,
        (.5 + v * (atlas.height - 1)) / atlas.height,
    ])
    normals = mesh.vertex_normals
    vertices = [body.vertices, mesh.vertices[indices]]
    chart_uvs = [uv, direct]
    chart_normals = [body.vertex_normals, normals[indices]]

    if mouth:
        floor = interior_floor(top, bottom, mouth)
        inner_vertices, reverse = np.unique(body.faces[select], return_inverse=True)
        faces[select] = len(body.vertices) + len(indices) + reverse.reshape(-1, 3)
        strip_u = body.visual.uv[inner_vertices, 0]
        strip_v = np.clip((body.vertices[inner_vertices, 1] * scale - (bottom - floor))
                          / (floor - top), 0, 1)
        chart_uvs.append(np.column_stack([
            (mouth_start + .5 + strip_u * (size // 3 - 1)) / atlas.width,
            (.5 + strip_v * (size - 1)) / atlas.height,
        ]))
        vertices.append(body.vertices[inner_vertices])
        chart_normals.append(body.vertex_normals[inner_vertices])

    textured = trimesh.Trimesh(vertices=np.vstack(vertices), faces=faces, process=False)
    textured.remove_unreferenced_vertices()
    # UV splits retain smooth ceramic normals even where the texture chart changes.
    used = np.unique(faces)
    textured.vertex_normals = np.vstack(chart_normals)[used]
    return attach_photo_texture(textured, atlas, np.vstack(chart_uvs)[used])


def texture_catalog_hd(mesh, surface, spec=None, *, mouth=None, device='cpu', albedo=None,
                       artifact_id=None):
    """Pack exterior and independent detail charts in one padded texture."""
    left, top, right, bottom = surface.projection['sourceBounds']
    scale = (bottom - top) / DISPLAY_HEIGHT
    px, center, attachment, interior = _project_charts(
        mesh, surface, spec, mouth, match_vessel=True, foot=CATALOG_FEET.get(artifact_id),
    )
    y, z = mesh.vertices[:, 1:].T
    radial_x, radial_z = px - center, z * scale
    u = np.mod(np.arctan2(radial_x, radial_z) / (2 * np.pi), 1)
    pole = np.hypot(radial_x, radial_z) < 1e-5
    lo, hi = mesh.bounds[:, 1]
    base = np.zeros(len(mesh.faces), dtype=bool)
    if artifact_id in CATALOG_FEET:
        depth = CATALOG_FOOT_RECESSES.get(artifact_id, (0, 0))[1]
        low = np.max(y[mesh.faces], axis=1) < lo + max(4.5, depth + .9) / scale
        base = low & (mesh.face_normals[:, 1] < -.32) & ~(attachment | interior)
    body = ~(attachment | interior | base)
    v = (y - lo) / (hi - lo)
    charts = {'body': (body, *_wrapped_chart(mesh.faces[body], u, v, pole))}
    if spec:
        indices, faces = np.unique(mesh.faces[attachment], return_inverse=True)
        uv = np.column_stack(((px[indices] - left) / (right - left), y[indices] / DISPLAY_HEIGHT))
        charts['attachment'] = attachment, indices, faces.reshape(-1, 3), np.clip(uv, 0, 1)
    if mouth:
        floor = interior_floor(top, bottom, mouth)
        v = np.clip((y * scale - (bottom - floor)) / (floor - top), 0, 1)
        charts['interior'] = interior, *_wrapped_chart(mesh.faces[interior], u, v, pole)
    if base.any():
        indices, faces = np.unique(mesh.faces[base], return_inverse=True)
        points = mesh.vertices[indices][:, (0, 2)]
        center = (points.min(axis=0) + points.max(axis=0)) * .5
        points -= center
        radius = np.linalg.norm(points, axis=1).max()
        uv = .5 + .5 * points / radius
        charts['base'] = base, indices, faces.reshape(-1, 3), uv

    layout = _catalog_hd_layout(charts)
    atlas = catalog_atlas_hd(surface, spec, mouth=mouth, layout=layout, device=device, albedo=albedo,
                            artifact_id=artifact_id)
    return pack_photo_charts(mesh, charts, layout, atlas)


def pack_photo_charts(mesh, charts, layout, atlas):
    """Copy every triangle and its normals into the packed UV charts."""
    faces = np.empty_like(mesh.faces)
    vertex_indices = []
    texture_coordinates = []
    offset = 0
    for name, (selected, indices, chart_faces, uv) in charts.items():
        x, y_top, width, height, _, _ = layout[name]
        uv[:, 0] = (x + .5 + uv[:, 0] * (width - 1)) / atlas.width
        uv[:, 1] = 1 - (y_top + .5 + (1 - uv[:, 1]) * (height - 1)) / atlas.height
        faces[selected] = chart_faces + offset
        vertex_indices.append(indices)
        texture_coordinates.append(uv)
        offset += len(indices)

    indices = np.concatenate(vertex_indices)
    textured = trimesh.Trimesh(vertices=mesh.vertices[indices], faces=faces,
                                vertex_normals=mesh.vertex_normals[indices], process=False)
    return attach_photo_texture(textured, atlas, np.vstack(texture_coordinates))


def _wrapped_chart(faces, u, v, pole):
    """Unwrap each seam triangle and give axis vertices the local face angle."""
    indices, remapped = np.unique(faces, return_inverse=True)
    remapped = remapped.reshape(-1, 3)
    uv = np.column_stack((u[indices], v[indices]))
    if not len(remapped):
        return indices, remapped, uv

    angles = u[faces]
    poles = pole[faces]
    first = np.argmax(~poles, axis=1)
    angles = np.where(poles, angles[np.arange(len(first)), first, None], angles)
    crossed = np.ptp(angles, axis=1) > .5
    lower = angles[crossed] < .5
    upper_angle = np.max(np.where(lower, angles[crossed], 0), axis=1)
    lower_angle = np.max(np.where(lower, 0, 1 - angles[crossed]), axis=1)
    use_right = upper_angle <= lower_angle
    turn = np.zeros(faces.shape, dtype=np.int8)
    turn[crossed] = (lower & use_right[:, None]).astype(np.int8) - (~lower & ~use_right[:, None])
    angles += turn
    count = np.maximum((~poles).sum(axis=1), 1)
    pole_angles = np.where(poles, 0, angles).sum(axis=1) / count

    source = [indices]
    coordinates = [uv]
    offset = len(indices)
    for shift in (-1, 1):
        corners = (turn == shift) & ~poles
        moved, reverse = np.unique(faces[corners], return_inverse=True)
        remapped[corners] = offset + reverse
        source.append(moved)
        coordinates.append(np.column_stack((u[moved] + shift, v[moved])))
        offset += len(moved)
    pole_faces, pole_corners = np.where(poles)
    moved = faces[pole_faces, pole_corners]
    remapped[poles] = offset + np.arange(len(moved))
    source.append(moved)
    coordinates.append(np.column_stack((pole_angles[pole_faces], v[moved])))

    all_indices = np.concatenate(source)
    all_uv = np.vstack(coordinates)
    used, compact = np.unique(remapped, return_inverse=True)
    return all_indices[used], compact.reshape(-1, 3), all_uv[used]


def _catalog_hd_layout(charts, *, size=CATALOG_HD_SIZE):
    detail_top = size * 85 // 128
    detail_height = size - detail_top - _CHART_PAD
    layout = {'body': _angular_chart_rect(charts['body'][3], 0, size, _CHART_PAD,
                                          detail_top - 3 * _CHART_PAD)}
    if 'attachment' in charts:
        layout['attachment'] = (_CHART_PAD, detail_top, size * 3 // 8, detail_height, 0, 1)
    base_width = size * 3 // 16 if 'base' in charts else 0
    if 'interior' in charts:
        start = size * 25 // 64 if 'attachment' in charts else 0
        layout['interior'] = _angular_chart_rect(charts['interior'][3], start,
                                                 size - start - base_width, detail_top, detail_height)
    if base_width:
        side = base_width - 2 * _CHART_PAD
        layout['base'] = (size - base_width + _CHART_PAD, detail_top, side, side, 0, 1)
    return layout


def catalog_body_chart(surface, spec, width, height, mouth, *, device='cpu', image=None, artifact_id=None):
    """Use the same photograph coordinates for the body color and surface maps."""
    return _angular_photo(surface, spec, width, height, mouth, device=device, sharpen=True, albedo=image,
                          bands=_HORIZONTAL_BANDS.get(artifact_id, ()),
                          source_extent={'cma-93946': .81, 'cma-137198': .92}.get(artifact_id, .85),
                          blend_foot=artifact_id == 'cma-93946', front_projection=artifact_id == 'cma-119577',
                          glaze_join=((.025, .21), (.62, .94)) if artifact_id == 'cma-140187' else ())


def _reduce_rib_shading(angular, top, bottom, ribs):
    """Transfer the broad shading of the ribs to their mesh relief."""
    from .catalog_albedo import _LINEAR_RGB, _LUMINANCE, _srgb_image

    rgb = _LINEAR_RGB[np.asarray(angular)]
    rows = np.linspace(top, bottom, len(rgb), dtype=np.float32)
    brightness = np.median(np.log(rgb @ _LUMINANCE + .006), axis=1)
    smooth = gaussian_filter1d(brightness, 9 * (len(rows) - 1) / (bottom - top))
    weight = np.clip(np.minimum(rows - ribs[0][0], ribs[-1][0] - rows) / 30, 0, 1)
    correction = -.72 * np.clip(brightness - smooth, -.12, .12) * weight**2 * (3 - 2 * weight)
    return _srgb_image((rgb * np.exp(correction[:, None, None])).clip(0, 1))


def catalog_atlas_hd(surface, spec=None, *, mouth=None, layout, device='cpu', albedo=None,
                     artifact_id=None):
    """Rebuild the texture while keeping existing normalized UV coordinates."""
    atlas = Image.new('RGB', (CATALOG_HD_SIZE, CATALOG_HD_SIZE))
    _, _, width, height, _, _ = layout['body']
    turquoise_vase = artifact_id == 'cma-93946'
    angular = catalog_body_chart(surface, spec, width, height, mouth, device=device, image=albedo,
                                 artifact_id=artifact_id)
    if albedo is not None and not turquoise_vase:
        ribs = CATALOG_RIBS.get(artifact_id)
        if ribs:
            _, top, _, bottom = surface.projection['sourceBounds']
            angular = _reduce_rib_shading(angular, top, bottom, ribs)
        level_foot = artifact_id in CATALOG_FEET and artifact_id != 'cma-140187'
        angular = _finish_underside(angular, level_foot=level_foot)
    _paste_chart(atlas, angular, layout['body'], periodic=True)
    if 'attachment' in layout:
        _, _, width, height, _, _ = layout['attachment']
        photo = albedo if albedo is not None else getattr(surface, 'texture_atlas', surface.atlas)
        _paste_chart(atlas, photo.resize((width, height), Image.Resampling.LANCZOS), layout['attachment'])
    if 'interior' in layout:
        _, _, width, height, _, _ = layout['interior']
        if albedo is None:
            interior = _mouth_texture(angular, mouth, surface, width=width, height=height, wrap=False)
        elif mouth.inner_row is not None and (mouth.profile or artifact_id == 'cma-84460'):
            # Sample the observed inner glaze separately from the colored lip.
            # The short transition keeps the lip color on its thin edge.
            left, top, right, bottom = surface.projection['sourceBounds']
            sx = (albedo.width - 1) / (right - left)
            sy = (albedo.height - 1) / (bottom - top)
            center = (mouth.left + mouth.right) / 2 - left
            row = mouth.inner_row - top
            margin = mouth.opening / 5
            sample = albedo.crop((round((center - margin) * sx), round((row - 1) * sy),
                                  round((center + margin) * sx) + 1, round((row + 1) * sy) + 1))
            glaze = np.median(np.asarray(sample), axis=(0, 1)).astype(np.float32)
            rim_depth = .009 if turquoise_vase else .012
            interior = _albedo_cavity(angular, width, height, open_mouth=True, glaze=glaze, rim_depth=rim_depth)
        else:
            rim_depth = .009 if mouth.profile else None
            interior = _albedo_cavity(angular, width, height, open_mouth=bool(mouth.opening), rim_depth=rim_depth)
        _paste_chart(atlas, interior, layout['interior'], periodic=True)
    if 'base' in layout:
        rect = layout['base']
        _paste_chart(atlas, _base_color_chart(angular, rect, artifact_id), rect)
    atlas.info['catalog_hd_layout'] = layout
    return atlas


# Representative material colors from museum underside views. Exclude labels and shadows.
_BASE_COLORS = {
    'cma-134979': ((143, 165, 166), (153, 125, 109)),
    'cma-140168': ((199, 195, 180), (195, 186, 166)),
    'cma-311692': ((198, 175, 137), (145, 114, 80)),
}


def _base_radius(width, height):
    return np.hypot(np.linspace(-1, 1, height, dtype=np.float32)[:, None],
                    np.linspace(-1, 1, width, dtype=np.float32))


def _base_contact(radial, artifact_id):
    ratio = CATALOG_FOOT_RECESSES[artifact_id][0]
    turn = np.clip((radial - ratio + .018) / .036, 0, 1)
    return turn**2 * (3 - 2 * turn)


def _base_color_chart(angular, rect, artifact_id):
    _, _, width, height, _, _ = rect
    adjacent = np.median(np.asarray(angular)[-5:], axis=(0, 1)).astype(np.float32)
    palette = _BASE_COLORS.get(artifact_id)
    if not palette:
        return Image.new('RGB', (width, height), tuple(np.rint(adjacent).astype(int)))
    center, ring = np.asarray(palette, dtype=np.float32)
    radial = _base_radius(width, height)
    contact = _base_contact(radial, artifact_id)[..., None]
    pixels = center + (ring - center) * contact
    edge = np.clip((radial - .963) / .037, 0, 1)[..., None]
    pixels += (adjacent - pixels) * edge**2 * (3 - 2 * edge)
    return Image.fromarray(np.rint(pixels).astype(np.uint8))


def catalog_cavity_occlusion(layout, mouth, bounds):
    """Attenuate ambient light by the aperture of the recessed interior."""
    if not mouth or not mouth.profile or not mouth.opening or 'interior' not in layout:
        return None
    _, top, _, bottom = bounds
    rect = layout['interior']
    _, _, width, height, _, _ = rect
    depth = np.linspace(0, interior_floor(top, bottom, mouth) - top, height, dtype=np.float32)
    aperture = mouth.opening * .40
    visibility = .23 + .77 / (1 + (depth / aperture)**2)
    pixels = np.rint(255 * visibility).astype(np.uint8)
    chart = Image.fromarray(np.broadcast_to(pixels[:, None], (height, width)).copy()).convert('RGB')
    atlas = Image.new('RGB', (CATALOG_HD_SIZE, CATALOG_HD_SIZE), (255, 255, 255))
    _paste_chart(atlas, chart, rect, periodic=True)
    return atlas


# Foot finish begins at the observed material boundary. Some feet retain glaze.
_FOOT_FINISH = {
    'cma-111799': (.917, .968, .75, .06),
    'cma-134979': (.980, .995, .75, .12),
    'cma-140168': (.978, .998, .70, .25),
    'cma-140187': (.974, .994, .73, .10),
    'cma-284746': (.989, .999, .74, .08),
    'cma-311692': (.988, .999, .79, .04),
    'cma-93946': (.947, .993, .49, .79),
}


def catalog_glaze_map(atlas, layout, artifact_id, glaze):
    """Pack clearcoat coverage and roughness for the observed glaze and dry foot."""
    import cv2

    finish = _FOOT_FINISH.get(artifact_id)
    if finish is None:
        return None
    start, end, foot_roughness, foot_coat = finish
    result = Image.new('RGB', atlas.size, (255, round(255 * glaze), 0))
    for name, rect in layout.items():
        x, y, width, height, _, _ = rect
        if name == 'interior':
            chart = Image.new('RGB', (width, height), (255, round(255 * (glaze + .07)), 0))
        elif name == 'base':
            if artifact_id == 'cma-134979':
                contact = _base_contact(_base_radius(width, height), artifact_id)
                rough = (glaze + .05) * (1 - contact) + foot_roughness * contact
                coat = .84 * (1 - contact) + foot_coat * contact
                channels = np.stack((coat, rough, np.zeros_like(rough)), axis=2)
                chart = Image.fromarray(np.rint(255 * channels).astype(np.uint8))
            else:
                chart = Image.new('RGB', (width, height), (round(255 * foot_coat), round(255 * foot_roughness), 0))
        else:
            rgb = np.asarray(atlas.crop((x, y, x + width, y + height)), dtype=np.float32)
            warm = np.clip((rgb[..., 0] - rgb[..., 1] - 5) / 21, 0, 1)
            grain = cv2.GaussianBlur(warm, (0, 0), 1.8)
            rows = np.linspace(0, 1, height, dtype=np.float32)[:, None]
            foot = np.clip((rows - start) / (end - start), 0, 1)
            foot = foot**2 * (3 - 2 * foot)
            if name == 'attachment':
                # The same atlas region stores the complete source rectangle,
                # although only the ring UVs use it.
                foot.fill(0)
            iron = (.052 if artifact_id == 'cma-140187' else .022) * grain
            roughness = (glaze + iron) * (1 - foot) + foot_roughness * foot
            coat = np.broadcast_to(1 - (1 - foot_coat) * foot, roughness.shape)
            packed = np.stack((coat, roughness, np.zeros_like(roughness)), axis=2)
            packed = np.rint(255 * packed).astype(np.uint8)
            if name == 'body':
                packed[:, -1] = packed[:, 0]
            chart = Image.fromarray(packed)
        _paste_chart(result, chart, rect, periodic=name in {'body', 'interior'})
    return result


def _angular_chart_rect(uv, left, available, top, height):
    low = min(-1 / 32, float(np.floor(uv[:, 0].min(initial=0) * 16)) / 16)
    high = max(1 + 1 / 32, float(np.ceil(uv[:, 0].max(initial=1) * 16)) / 16)
    width = int((available - 2 * _CHART_PAD - 2) / (high - low)) + 1
    x = left + _CHART_PAD + int(np.ceil(-low * (width - 1)))
    return x, top, width, height, low, high


def _paste_chart(atlas, chart, rect, *, periodic=False):
    x, y, width, height, low, high = rect
    left = int(np.ceil(-low * (width - 1))) + _CHART_PAD
    right = int(np.ceil((high - 1) * (width - 1))) + _CHART_PAD
    columns = np.arange(-left, width + right)
    columns = columns % (width - 1) if periodic else np.clip(columns, 0, width - 1)
    rows = np.clip(np.arange(-_CHART_PAD, height + _CHART_PAD), 0, height - 1)
    atlas.paste(Image.fromarray(np.asarray(chart)[rows[:, None], columns[None, :]]),
                (x - left, y - _CHART_PAD))
