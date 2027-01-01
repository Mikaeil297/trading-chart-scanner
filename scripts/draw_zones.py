#!/usr/bin/env python3
"""
Draw trading zones / levels / markers on a chart screenshot.

Usage
  python3 draw_zones.py --image chart.png --spec zones.json --out chart_annotated.png

Spec (JSON) — coordinates are fractions 0..1 of the image (default),
or pixels when "coord": "px" (or any value > 1).

{
  "title": "BTCUSDT 1h - LONG setup",
  "coord": "norm",
  "legend": true,
  "zones": [
    {"type": "demand",  "x1": 0.05, "x2": 0.97, "y1": 0.62, "y2": 0.67, "label": "Demand 63.5k-63.8k"},
    {"type": "supply",  "x1": 0.05, "x2": 0.97, "y1": 0.28, "y2": 0.33, "label": "Supply 66.0k-66.3k"},
    {"type": "fvg",     "x1": 0.60, "x2": 0.97, "y1": 0.50, "y2": 0.53, "label": "FVG"},
    {"type": "entry",   "x1": 0.05, "x2": 0.97, "y1": 0.62, "y2": 0.64, "label": "Entry"}
  ],
  "lines": [
    {"y": 0.28, "color": "#ef4444", "label": "Resistance"},
    {"from": [0.10, 0.80], "to": [0.90, 0.55], "color": "#f59e0b", "width": 2, "label": "Trendline"}
  ],
  "markers": [
    {"x": 0.50, "y": 0.70, "label": "Entry", "type": "dot"},
    {"x": 0.50, "y": 0.78, "label": "SL",    "type": "cross"},
    {"x": 0.80, "y": 0.35, "label": "TP1",   "type": "arrow_up"}
  ]
}

Zone types and colours (override with "color"):
  demand / support   green      supply / resistance  red
  fvg                blue       ob                    purple
  entry              yellow     stop                  red (dashed)
  target             teal       range / neutral       grey
"""

import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

COLORS = {
    "demand": "#16a34a",
    "support": "#16a34a",
    "supply": "#dc2626",
    "resistance": "#dc2626",
    "fvg": "#2563eb",
    "ob": "#7c3aed",
    "orderblock": "#7c3aed",
    "entry": "#eab308",
    "stop": "#dc2626",
    "target": "#0d9488",
    "tp": "#0d9488",
    "range": "#6b7280",
    "neutral": "#6b7280",
}

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def load_font(size):
    for p in FONT_CANDIDATES:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def hex_rgb(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def is_norm(spec, *vals):
    if str(spec.get("coord", "norm")).lower() == "px":
        return False
    return all(isinstance(v, (int, float)) and v <= 1.0 for v in vals)


def text_size(draw, txt, font):
    b = draw.textbbox((0, 0), txt, font=font)
    return b[2] - b[0], b[3] - b[1]


def chip(draw, x, y, txt, font, fg=(255, 255, 255), bg=(0, 0, 0), pad=4, max_x=None, max_y=None):
    w, h = text_size(draw, txt, font)
    if max_x is not None and x + w + 2 * pad > max_x:
        x = max(0, max_x - w - 2 * pad)
    if max_y is not None and y + h + 2 * pad > max_y:
        y = max(0, y - h - 2 * pad)
    draw.rectangle([x, y, x + w + 2 * pad, y + h + 2 * pad], fill=bg)
    draw.text((x + pad, y + pad), txt, font=font, fill=fg)
    return w + 2 * pad, h + 2 * pad


def main():
    ap = argparse.ArgumentParser(description="Draw zones on a chart image from a JSON spec.")
    ap.add_argument("--image", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-legend", action="store_true")
    args = ap.parse_args()

    base = Image.open(args.image).convert("RGBA")
    W, H = base.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    with open(args.spec, encoding="utf-8") as fh:
        spec = json.load(fh)

    fs = spec.get("font_size") or max(11, W // 70)
    fnt = load_font(fs)
    fnt_big = load_font(int(fs * 1.35))
    fnt_small = load_font(int(fs * 0.85))

    def xy(x, y, norm):
        return (int(x * W), int(y * H)) if norm else (int(x), int(y))

    # ---- zones -----------------------------------------------------------
    legend_items = []
    for z in spec.get("zones", []):
        n = is_norm(z, z.get("x1", 0), z.get("x2", 1), z.get("y1", 0), z.get("y2", 0))
        x1, y1 = xy(z.get("x1", 0), z.get("y1", 0), n)
        x2, y2 = xy(z.get("x2", 1), z.get("y2", 1), n)
        x1, x2 = sorted((x1, x2)); y1, y2 = sorted((y1, y2))
        ztype = str(z.get("type", "neutral")).lower()
        col = hex_rgb(z.get("color") or COLORS.get(ztype, COLORS["neutral"]))
        alpha = int(255 * float(z.get("alpha", 0.20)))
        draw.rectangle([x1, y1, x2, y2], fill=col + (alpha,))
        dash = ztype in ("stop", "stop_loss") or z.get("dashed")
        lw = int(z.get("width", 2))
        if dash:
            step = 14
            for yy in (y1, y2):
                x = x1
                while x < x2:
                    draw.line([x, yy, min(x + step * 0.6, x2), yy], fill=col + (255,), width=lw)
                    x += step
        else:
            draw.rectangle([x1, y1, x2, y2], outline=col + (255,), width=lw)
        label = z.get("label") or ztype.upper()
        if label:
            chip(draw, x1 + 4, y1 + 2, label, fnt_small, fg=(255, 255, 255), bg=(15, 15, 15, 235),
                 max_x=x2, max_y=H)
        if z.get("legend", True) and (ztype, label) not in [(a, b) for a, _, b in legend_items]:
            legend_items.append((ztype, col, label))

    # ---- lines -----------------------------------------------------------
    for ln in spec.get("lines", []):
        col = hex_rgb(ln.get("color") or COLORS.get(str(ln.get("style", "neutral")).lower(), "#111827"))
        lw = int(ln.get("width", 2))
        if "y" in ln:
            n = is_norm(ln, ln["y"])
            y = int(ln["y"] * H) if n else int(ln["y"])
            xa, xb = 0, W
            if "x1" in ln and "x2" in ln:
                n2 = is_norm(ln, ln["x1"], ln["x2"]) if n else False
                xa = int(ln["x1"] * W) if n2 else int(ln["x1"])
                xb = int(ln["x2"] * W) if n2 else int(ln["x2"])
            draw.line([xa, y, xb, y], fill=col + (255,), width=lw)
            if ln.get("label"):
                chip(draw, xa + 6, y - fs - 8, ln["label"], fnt_small, bg=col + (235,))
        elif "from" in ln and "to" in ln:
            n = is_norm(ln, *ln["from"], *ln["to"])
            p1 = xy(*ln["from"], n); p2 = xy(*ln["to"], n)
            draw.line([p1, p2], fill=col + (255,), width=lw)
            if ln.get("label"):
                mx, my = (p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2
                chip(draw, mx, my - fs - 6, ln["label"], fnt_small, bg=col + (235,))

    # ---- markers ---------------------------------------------------------
    for mk in spec.get("markers", []):
        n = is_norm(mk, mk.get("x", 0), mk.get("y", 0))
        x, y = xy(mk["x"], mk["y"], n)
        col = hex_rgb(mk.get("color") or COLORS.get(str(mk.get("type", "dot")).lower(), "#eab308")
                      if str(mk.get("type", "")).lower() in COLORS else "#eab308")
        kind = mk.get("type", "dot").lower()
        r = int(mk.get("r", max(6, W // 160)))
        if kind in ("dot", "entry", "target"):
            draw.ellipse([x - r, y - r, x + r, y + r], fill=col + (255,), outline=(0, 0, 0, 255), width=2)
        elif kind in ("cross", "x", "stop"):
            draw.line([x - r, y - r, x + r, y + r], fill=col + (255,), width=3)
            draw.line([x - r, y + r, x + r, y - r], fill=col + (255,), width=3)
        elif kind in ("arrow_up", "arrow_down"):
            d = 1 if kind == "arrow_up" else -1
            pts = [(x, y), (x - r, y + d * 2 * r), (x + r, y + d * 2 * r)]
            draw.polygon(pts, fill=col + (255,), outline=(0, 0, 0, 255))
        if mk.get("label"):
            ly = y + r + 4 if kind != "arrow_down" else y - 3 * r
            chip(draw, x - text_size(draw, mk["label"], fnt_small)[0] // 2, ly, mk["label"], fnt_small,
                 bg=(15, 15, 15, 235), max_x=W, max_y=H)

    # ---- title -----------------------------------------------------------
    title = spec.get("title")
    if title:
        tw, th = text_size(draw, title, fnt_big)
        draw.rectangle([0, 0, min(W, tw + 24), th + 18], fill=(12, 12, 12, 210))
        draw.text((12, 8), title, font=fnt_big, fill=(255, 255, 255, 255))

    # ---- legend ----------------------------------------------------------
    if legend_items and spec.get("legend", True) and not args.no_legend:
        x0, y0 = 10, H - 12 - (len(legend_items) * (fs + 6)) - 10
        lw = max(text_size(draw, t, fnt_small)[0] for _, _, t in legend_items) + 46
        draw.rectangle([x0, y0, x0 + lw, H - 6], fill=(12, 12, 12, 200))
        for i, (_, col, label) in enumerate(legend_items):
            yy = y0 + 6 + i * (fs + 6)
            draw.rectangle([x0 + 8, yy + 2, x0 + 24, yy + fs - 2], fill=col + (255,))
            draw.text((x0 + 32, yy), label, font=fnt_small, fill=(255, 255, 255, 255))

    out_img = Image.alpha_composite(base, overlay).convert("RGB")
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    out_img.save(args.out)
    print("saved:", args.out, out_img.size)


if __name__ == "__main__":
    main()
