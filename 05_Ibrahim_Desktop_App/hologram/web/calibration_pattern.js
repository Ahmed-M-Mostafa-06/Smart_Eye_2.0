// Calibration pattern drawn in DESIGN space (exactly what the viewer should see).
// 2000 x 1200 px = 226.8 x 136.1 mm of virtual image (Tab A7 10.4, 224 ppi).
export const W = 2000, H = 1200;
export const PX_PER_MM = W / 226.8;
const mm = (v) => v * PX_PER_MM;
const CYAN = "#22d3ee", TEAL = "#2dd4bf", AMBER = "#f5b544", WHITE = "#e6fbff";

function text(ctx, str, x, y, heightMm, color, weight = 800, align = "center") {
  ctx.font = `${weight} ${Math.round(mm(heightMm) * 1.35)}px Inter, Roboto, system-ui, sans-serif`;
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.textBaseline = "middle";
  ctx.fillText(str, x, y);
}

export function drawPattern(ctx, cal) {
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, W, H);
  const cx = W / 2, cy = H / 2;

  // 10 mm grid, centred
  ctx.lineWidth = 3;
  ctx.strokeStyle = "rgba(34,211,238,0.22)";
  for (let d = 0; d <= 120; d += 10) {
    for (const s of d ? [-1, 1] : [1]) {
      const x = cx + s * mm(d), y = cy + s * mm(d);
      if (x >= 0 && x <= W) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
      if (y >= 0 && y <= H) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
    }
  }
  // centre cross
  ctx.strokeStyle = CYAN; ctx.lineWidth = 8;
  ctx.beginPath(); ctx.moveTo(cx - mm(12), cy); ctx.lineTo(cx + mm(12), cy);
  ctx.moveTo(cx, cy - mm(12)); ctx.lineTo(cx, cy + mm(12)); ctx.stroke();

  // safe area (5 mm margin)
  if (!cal || cal.show_safe_area) {
    ctx.strokeStyle = AMBER; ctx.lineWidth = 10; ctx.setLineDash([48, 28]);
    ctx.strokeRect(mm(5), mm(5), W - 2 * mm(5), H - 2 * mm(5));
    ctx.setLineDash([]);
  }
  // corner markers (must all be visible through the window)
  ctx.strokeStyle = WHITE; ctx.lineWidth = 12;
  for (const [x, y, sx, sy] of [[0, 0, 1, 1], [W, 0, -1, 1], [0, H, 1, -1], [W, H, -1, -1]]) {
    ctx.beginPath(); ctx.moveTo(x + sx * 6, y + sy * mm(15)); ctx.lineTo(x + sx * 6, y + sy * 6);
    ctx.lineTo(x + sx * mm(15), y + sy * 6); ctx.stroke();
  }

  // TOP arrow
  ctx.fillStyle = TEAL;
  ctx.beginPath(); ctx.moveTo(cx, mm(10)); ctx.lineTo(cx - mm(9), mm(21)); ctx.lineTo(cx + mm(9), mm(21));
  ctx.closePath(); ctx.fill();
  text(ctx, "TOP", cx, mm(29), 8, TEAL);

  // readable title => mirroring is correct
  text(ctx, "SMART EYE 2.0", cx, cy - mm(20), 15, CYAN, 900);
  text(ctx, "readable = mirror OK", cx, cy + mm(9), 8, WHITE, 700);

  // left / right from the viewer's side
  text(ctx, "LEFT", mm(10), cy, 9, AMBER, 800, "left");
  text(ctx, "RIGHT", W - mm(10), cy, 9, AMBER, 800, "right");

  // 100 mm scale bar
  const by = cy + mm(30), bx = cx - mm(50);
  ctx.strokeStyle = WHITE; ctx.lineWidth = 8;
  ctx.beginPath(); ctx.moveTo(bx, by); ctx.lineTo(bx + mm(100), by); ctx.stroke();
  for (let i = 0; i <= 10; i++) {
    const h = i % 5 === 0 ? mm(5) : mm(3);
    ctx.beginPath(); ctx.moveTo(bx + mm(i * 10), by - h); ctx.lineTo(bx + mm(i * 10), by); ctx.stroke();
  }
  text(ctx, "100 mm", cx, by + mm(10), 8, WHITE, 700);

  // brightness steps 20..100 %
  const sq = mm(10), gap = mm(3), sx0 = mm(12), sy0 = H - mm(22);
  for (let i = 0; i < 5; i++) {
    const v = Math.round(255 * (0.2 + 0.2 * i));
    ctx.fillStyle = `rgb(${v},${v},${v})`;
    ctx.fillRect(sx0 + i * (sq + gap), sy0, sq, sq);
  }
  ctx.restore();
}
