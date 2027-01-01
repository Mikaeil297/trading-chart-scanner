# Drawing zones on a chart

`scripts/draw_zones.py` takes a chart image (screenshot) and a JSON spec, and writes an annotated copy.
Requires Pillow (`pip install pillow` — already present in most environments).

```bash
python3 scripts/draw_zones.py --image chart.png --spec zones.json --out chart_annotated.png
```

## Coordinates

- Default `"coord": "norm"` → every coordinate is a **fraction 0..1** of the image: `0,0` = top-left, `1,1` = bottom-right. This is the easy way to mark a screenshot: estimate the fraction from the image.
- `"coord": "px"` → pixel coordinates (also used automatically for any value > 1).
- To convert a **price** to a y-fraction: `y = (price_high − price) / (price_high − price_low)` where `price_high`/`price_low` are the top and bottom of the visible price axis. Get them from the axis labels on the right.

## Spec reference

```json
{
  "title": "BTCUSDT 1h - LONG",
  "coord": "norm",
  "legend": true,
  "font_size": 16,
  "zones": [
    {"type": "demand", "x1": 0.02, "x2": 0.98, "y1": 0.64, "y2": 0.69, "label": "Demand 63,500-63,800", "alpha": 0.22}
  ],
  "lines": [
    {"from": [0.05, 0.80], "to": [0.95, 0.55], "color": "#f59e0b", "width": 2, "label": "Trendline"},
    {"y": 0.30, "color": "#ef4444", "label": "Resistance"}
  ],
  "markers": [
    {"x": 0.70, "y": 0.66, "label": "Entry", "type": "dot"},
    {"x": 0.70, "y": 0.76, "label": "SL", "type": "cross"},
    {"x": 0.70, "y": 0.42, "label": "TP1", "type": "arrow_down"}
  ]
}
```

### Zone types and default colours

| type | colour | use for |
|---|---|---|
| `demand`, `support` | green | buy zone |
| `supply`, `resistance` | red | sell zone |
| `fvg` | blue | fair value gap |
| `ob`, `orderblock` | purple | order block |
| `entry` | yellow | entry zone |
| `stop` | red (dashed border) | stop loss |
| `target`, `tp` | teal | take-profit zone |
| `range`, `neutral` | grey | anything else |

Any zone accepts `"color": "#rrggbb"` to override, `"alpha"` (fill opacity 0..1, default 0.20), `"width"` (border px), `"dashed": true`, `"legend": false`.

### Lines

- `{"y": 0.30, ...}` → horizontal line across the full width (optional `x1`, `x2`).
- `{"from": [x1, y1], "to": [x2, y2], ...}` → segment (trendline / channel).

### Markers

`"type"`: `dot` (default), `cross`, `arrow_up`, `arrow_down`. Optional `"r"` (radius in px), `"color"`, `"label"`.

## Practical workflow for a screenshot

1. Read the image. Note the visible price range (top label and bottom label on the price axis).
2. For each level, convert price → y fraction (formula above). If the level is a zone, give its low and high.
3. x range: for zones that extend to the current candle use `x1: 0.02, x2: 0.98`; for historical zones use the actual candle positions (estimate the fraction along the time axis).
4. Draw: support/demand (green), resistance/supply (red), entry (yellow), stop (red dashed), targets (teal), trendline (orange).
5. Always give labels with real numbers: `Demand 63,500–63,800`, `SL 62,900`, `TP1 64,800`.
6. Show the annotated image to the user and mention what each colour means (the legend box does this automatically at the bottom-left).

## Notes

- Labels are rendered with DejaVuSans (Latin). Use English labels and ASCII digits inside the image; write the Persian explanation in the chat message.
- `--no-legend` hides the colour legend box.
- Output is saved as PNG/JPG depending on the `--out` extension.
