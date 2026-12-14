"""Size preview of the full-body avatar inside the real Pepper's Ghost box.

    python tools/avatar_e2e.py docs/avatar_screens        # renders + measurements first
    python tools/avatar_box_preview.py docs/avatar_screens

Outputs: front view with dimensions, side section, 3D box from the viewer's position,
mirroring chain (tablet -> acrylic -> viewer), and AVATAR_SIZE_REPORT.md.
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import sys
import threading
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hologram import box_geometry as geo  # noqa: E402

S = 4  # px per mm in the drawings
BG, MDF, LINE, CYAN, AMBER, WHITE, DIM = (14, 18, 26), (40, 40, 44), (120, 128, 140), (34, 211, 238), (245, 181, 68), (230, 240, 250), (140, 150, 165)


def font(size: int) -> ImageFont.FreeTypeFont:
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


F, FB, FS = font(26), font(32), font(21)


def dim_v(d: ImageDraw.ImageDraw, x: float, y0: float, y1: float, text: str, color=AMBER, right=True) -> None:
    d.line([(x, y0), (x, y1)], fill=color, width=3)
    for y in (y0, y1):
        d.line([(x - 10, y), (x + 10, y)], fill=color, width=3)
    tx = x + 16 if right else x - 16
    d.text((tx, (y0 + y1) / 2), text, fill=color, font=F, anchor="lm" if right else "rm")


def front_view(viewer_png: Path, rep: dict, out: Path) -> dict:
    bb = rep["notes"]["bbox_mm"]
    top_h, bot_h = 73 + bb["top"], 73 + bb["bottom"]          # design y -> mm above the inner base
    m = 60
    W, H = int(284 * S + 2 * m + 700), int(170 * S + 2 * m + 120)
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    ox, oy = m, m + 60                                          # outer top-left of the box front
    X = lambda mm_x: ox + (mm_x + 142) * S                       # noqa: E731  x: -142..142
    Y = lambda mm_up: oy + (170 - mm_up) * S                     # noqa: E731  mm above the table
    base = 6
    d.rectangle([X(-142), Y(170), X(142), Y(0)], fill=MDF)       # whole front silhouette
    d.rectangle([X(-136), Y(base + 146), X(136), Y(base)], fill=(0, 0, 0))  # open front 272 x 146
    # virtual image area + the rendered avatar (viewer view = design space, 226.8 x 136.1 mm)
    img = Image.open(viewer_png).convert("RGB").resize((int(226.8 * S), int(136.1 * S)), Image.LANCZOS)
    ix0, iy0 = int(X(-113.4)), int(Y(base + 141))
    im.paste(img, (ix0, iy0))
    d.rectangle([ix0, iy0, ix0 + img.width, iy0 + img.height], outline=(60, 110, 130), width=2)
    d.text((ix0 + img.width - 10, iy0 + img.height - 30), "hologram area 226.8 × 136.1 mm", fill=(90, 150, 170),
           font=FS, anchor="ra")
    # dimensions
    xr = X(142) + 40
    dim_v(d, xr, Y(base + 146), Y(base), "inside 146 mm", DIM)
    xa = X(bb["right"]) + 60
    dim_v(d, xa, Y(base + top_h), Y(base + bot_h), f"avatar {bb['height']:.0f} mm", CYAN)
    xg = X(-142) - 14
    dim_v(d, X(bb["left"]) - 60, Y(base + 146), Y(base + top_h), f"{146 - top_h:.0f} mm", AMBER, right=False)
    dim_v(d, X(bb["left"]) - 60, Y(base + bot_h), Y(base), f"{bot_h:.0f} mm", AMBER, right=False)
    d.line([(X(-136), Y(base + top_h)), (X(136), Y(base + top_h))], fill=(70, 80, 95), width=1)
    d.line([(X(-136), Y(base + bot_h)), (X(136), Y(base + bot_h))], fill=(70, 80, 95), width=1)
    d.text((X(0), 24), "Front view — full-body avatar inside the box (to scale)", fill=WHITE, font=FB, anchor="mm")
    d.text((X(0), Y(0) + 40), "box 284 mm wide · front opening 272 × 146 mm", fill=DIM, font=F, anchor="mm")
    # legend
    lx = X(142) + 300
    lines = [
        ("Avatar height", f"{bb['height']:.1f} mm (uniform scale)"),
        ("Avatar width", f"{bb['width']:.1f} mm"),
        ("Head top", f"{top_h:.1f} mm above floor"),
        ("Feet", f"{bot_h:.1f} mm above floor"),
        ("Space above head", f"{146 - top_h:.1f} mm to box top"),
        ("", f"{141 - top_h:.1f} mm to image top"),
        ("Space below feet", f"{bot_h:.1f} mm to box floor"),
        ("", f"{bot_h - 5:.1f} mm to image bottom"),
        ("Head size", f"≈ {rep['head_mm']:.1f} mm"),
        ("On the tablet", f"avatar ≈ {bb['height'] * geo.PX_PER_MM:.0f} px tall"),
    ]
    yy = Y(162)
    for k, v in lines:
        if k:
            yy += 12
            d.text((lx, yy), k, fill=DIM, font=FS)
            yy += 26
        d.text((lx, yy), v, fill=WHITE, font=F)
        yy += 34
    im.save(out)
    return {"top_h": top_h, "bot_h": bot_h}


def side_section(rep: dict, pos: dict, out: Path) -> None:
    m = 70
    W, H = int(215 * S + 2 * m + 420), int(170 * S + 2 * m + 60)
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    ox, oy = m + 40, m + 40
    X = lambda depth: ox + (depth + 6) * S                      # noqa: E731  depth from the inner back face
    Y = lambda up: oy + (170 - up) * S                          # noqa: E731  mm above the table
    b = 6
    d.rectangle([X(-6), Y(b), X(209), Y(0)], fill=MDF)          # base
    d.rectangle([X(-6), Y(b + 146), X(0), Y(b)], fill=MDF)      # back
    d.rectangle([X(-6), Y(b + 152), X(49), Y(b + 146)], fill=MDF)        # top plate (behind window)
    d.rectangle([X(189), Y(b + 152), X(209), Y(b + 146)], fill=MDF)
    d.rectangle([X(51), Y(b + 152 + 7), X(187), Y(b + 152)], fill=(60, 64, 72))  # tablet, screen down
    d.text((X(119), Y(b + 152 + 7) - 18), "tablet (screen down)", fill=DIM, font=FS, anchor="mm")
    d.line([(X(49), Y(b + 143)), (X(190), Y(b + 2))], fill=(90, 160, 220), width=5)  # acrylic 45°
    d.text((X(150), Y(b + 70)), "acrylic 45°", fill=(90, 160, 220), font=FS)
    # virtual image plane and the avatar on it
    vx = X(geo.virtual_image_distance_from_back())
    d.line([(vx, Y(b + 5)), (vx, Y(b + 141))], fill=(80, 90, 110), width=2)
    d.line([(vx, Y(b + pos["bot_h"])), (vx, Y(b + pos["top_h"]))], fill=CYAN, width=9)
    d.text((vx - 12, Y(b + 73)), "avatar (virtual image)", fill=CYAN, font=FS, anchor="rm")
    # rays head/feet -> eye
    eye = (X(215) + 330, Y(b + 85))
    for hgt in (pos["top_h"], pos["bot_h"]):
        depth = 192 - hgt                                   # where that height reflects on the acrylic
        d.line([(X(depth), Y(b + 152)), (X(depth), Y(b + hgt))], fill=(245, 181, 68), width=2)
        d.line([(X(depth), Y(b + hgt)), eye], fill=(245, 181, 68), width=2)
        d.line([(vx, Y(b + hgt)), (X(depth), Y(b + hgt))], fill=(245, 181, 68, 120), width=1)
    d.ellipse([eye[0] - 10, eye[1] - 10, eye[0] + 10, eye[1] + 10], fill=WHITE)
    d.text((eye[0], eye[1] + 26), "viewer", fill=WHITE, font=F, anchor="mm")
    d.text((W // 2, 30), "Side section — where the full-body avatar appears", fill=WHITE, font=FB, anchor="mm")
    d.text((X(103), Y(0) + 34), "BACK                    215 mm deep                    FRONT", fill=DIM, font=FS, anchor="mm")
    d.text((vx + 10, Y(b + pos["top_h"]) - 22), f"head {pos['top_h']:.0f} mm", fill=CYAN, font=FS)
    d.text((vx - 12, Y(b + pos["bot_h"]) + 4), f"feet {pos['bot_h']:.0f} mm", fill=CYAN, font=FS, anchor="rm")
    d.text((vx - 8, Y(b + 141) - 26), f"{geo.virtual_image_distance_from_back():.0f} mm from back", fill=DIM, font=FS, anchor="rm")
    im.save(out)


def render_3d(out_dir: Path) -> None:
    from playwright.sync_api import sync_playwright

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    rel = out_dir.resolve().relative_to(ROOT)
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    with sync_playwright() as p:
        b = p.chromium.launch(env=env, args=["--no-proxy-server", "--use-gl=swiftshader", "--ignore-gpu-blocklist"])
        pg = b.new_page(viewport={"width": 1600, "height": 1000})
        for view, name in (("front", "32_box_from_viewer_position"), ("angle", "33_box_three_quarter")):
            pg.goto(f"http://127.0.0.1:{port}/tools/box_preview/box3d.html?view={view}&img=/{rel}/25_viewer_view.png")
            pg.wait_for_function("window.__done === true", timeout=60000)
            pg.screenshot(path=str(out_dir / f"{name}.png"))
        b.close()
    srv.shutdown()


def mirror_chain(out_dir: Path, out: Path) -> None:
    tab = Image.open(out_dir / "24_tablet_screen_mirrored.png").convert("RGB").resize((600, 360))
    refl = ImageOps.mirror(tab)
    view = Image.open(out_dir / "25_viewer_view.png").convert("RGB").resize((600, 360))
    W, H = 3 * 600 + 4 * 30, 360 + 150
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    for i, (pic, title, sub) in enumerate(((tab, "1 · Tablet screen", "drawn mirrored (calibration: Mirror ↔)"),
                                           (refl, "2 · After the 45° acrylic", "one reflection flips left ↔ right"),
                                           (view, "3 · Viewer view in the app", "must equal image 2"))):
        x = 30 + i * 630
        im.paste(pic, (x, 90))
        d.rectangle([x, 90, x + 600, 450], outline=(60, 70, 85), width=2)
        d.text((x + 300, 30), title, fill=WHITE, font=F, anchor="mm")
        d.text((x + 300, 62), sub, fill=DIM, font=FS, anchor="mm")
    d.text((W // 2, H - 30), "Automatic check: silhouette IoU(reflected tablet, viewer view) = "
           f"{json.loads((out_dir / 'avatar_e2e_report.json').read_text())['notes']['mirror_iou']}",
           fill=CYAN, font=FS, anchor="mm")
    im.save(out)


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "avatar_screens"
    rep = json.loads((out_dir / "avatar_e2e_report.json").read_text(encoding="utf-8"))
    bb = rep["notes"]["bbox_mm"]
    rep["head_mm"] = (bb["top"] - rep["notes"]["head_bone_y_mm"]) * 1.3   # crown->head bone, plus chin
    pos = front_view(out_dir / "25_viewer_view.png", rep, out_dir / "30_front_view_dimensions.png")
    side_section(rep, pos, out_dir / "31_side_section.png")
    render_3d(out_dir)
    mirror_chain(out_dir, out_dir / "34_mirror_chain.png")
    print(json.dumps({"bbox_mm": bb, "head_top_mm": round(pos["top_h"], 1), "feet_mm": round(pos["bot_h"], 1),
                      "head_mm": round(rep["head_mm"], 1)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
