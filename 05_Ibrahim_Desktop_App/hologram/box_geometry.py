"""Physical geometry of the SMART EYE Pepper's Ghost box (hologram_box_drawing.pdf).

All lengths in millimetres. Side-section coordinates:
    x = distance from the inner face of the BACK panel (towards the viewer)
    y = height above the base's top surface
"""

from __future__ import annotations

import math

# ---- box (from the drawing) ---------------------------------------------------
BOX_OUTER_MM = (284.0, 215.0, 170.0)      # width, depth, height
INNER_HEIGHT_MM = 146.0
TOP_PLATE_MM = 6.0
WINDOW_START_X = 49.0                      # window begins 49 mm from the back
WINDOW_DEPTH_MM = 140.0
WINDOW_WIDTH_MM = 230.0
MIRROR_A = (49.0, 143.0)                   # high edge, towards the back
MIRROR_B = (190.0, 2.0)                    # low edge, towards the front
ACRYLIC_MM = 2.0
ACRYLIC_INDEX = 1.49

# ---- tablet: Samsung Galaxy Tab A7 10.4 (2020) ---------------------------------
SCREEN_PX = (2000, 1200)                   # long side across the box width
SCREEN_PPI = 224.0
MM_PER_PX = 25.4 / SCREEN_PPI              # 0.1134 mm
PX_PER_MM = SCREEN_PPI / 25.4              # 8.819 px
SCREEN_MM = (SCREEN_PX[0] * MM_PER_PX, SCREEN_PX[1] * MM_PER_PX)   # 226.8 x 136.1
SCREEN_SURFACE_Y = INNER_HEIGHT_MM + TOP_PLATE_MM                  # 152 (screen rests on the top plate)

SAFE_MARGIN_MM = 5.0
MIN_STROKE_MM = 3.0
MIN_TEXT_MM = 8.0


def mirror_slope_deg() -> float:
    (xa, ya), (xb, yb) = MIRROR_A, MIRROR_B
    return math.degrees(math.atan2(ya - yb, xb - xa))


def mirror_height_at(x: float) -> float:
    """Height of the acrylic surface at depth ``x`` (line through A and B)."""
    (xa, ya), (xb, yb) = MIRROR_A, MIRROR_B
    return ya + (yb - ya) * (x - xa) / (xb - xa)


def mirror_constant() -> float:
    """For a 45° sheet the line is x + y = c."""
    return MIRROR_A[0] + MIRROR_A[1]


def virtual_image_distance_from_back() -> float:
    """Reflecting the screen plane y = S across x + y = c gives the vertical plane x = c - S."""
    return mirror_constant() - SCREEN_SURFACE_Y


def screen_back_edge_x() -> float:
    """Depth of the screen edge nearest the back, with the screen centred in the window."""
    return WINDOW_START_X + (WINDOW_DEPTH_MM - SCREEN_MM[1]) / 2


def row_to_image_height(row: float) -> float:
    """Screen row (0 = edge towards the back) -> height of that row in the virtual image."""
    x = screen_back_edge_x() + row * MM_PER_PX
    return mirror_height_at(x)


def image_height_to_row(height_mm: float) -> float:
    x = mirror_constant() - height_mm
    return (x - screen_back_edge_x()) / MM_PER_PX


def double_image_offset_mm(thickness: float = ACRYLIC_MM, n: float = ACRYLIC_INDEX, incidence_deg: float = 45.0) -> float:
    """Separation of the front- and back-surface reflections of the acrylic sheet."""
    i = math.radians(incidence_deg)
    r = math.asin(math.sin(i) / n)
    return 2 * thickness * math.tan(r) * math.cos(i)


def mm_to_px(mm: float) -> float:
    return mm * PX_PER_MM


def summary() -> dict[str, float]:
    return {
        "mirror_slope_deg": round(mirror_slope_deg(), 2),
        "virtual_image_from_back_mm": round(virtual_image_distance_from_back(), 2),
        "screen_mm_w": round(SCREEN_MM[0], 1),
        "screen_mm_h": round(SCREEN_MM[1], 1),
        "image_top_mm": round(row_to_image_height(0), 1),
        "image_bottom_mm": round(row_to_image_height(SCREEN_PX[1]), 1),
        "double_image_offset_mm": round(double_image_offset_mm(), 2),
        "px_per_mm": round(PX_PER_MM, 3),
    }
