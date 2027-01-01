#!/usr/bin/env python3
"""
HTML report / dashboard from the trade journal.

Usage
  python3 report.py --journal trades.csv --out report.html
  python3 report.py --journal trades.csv --out report.html --title "Weekly review" --last 30
  python3 report.py --journal trades.csv --positions positions.json --out dashboard.html

Output: one self-contained HTML file (no external assets):
  KPI cards (trades, win rate, avg R, profit factor, total R, max DD),
  equity curve (inline SVG), R-multiple histogram, stats by strategy / by symbol,
  and the last trades table.
"""

import argparse
import csv
import html
import json
import math
import os
import statistics
from datetime import datetime


def num(x, d=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def load(path):
    if not path or not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def compute_stats(rows):
    closed = [r for r in rows if num(r.get("result_r")) is not None]
    rs = [num(r["result_r"]) for r in closed]
    if not rs:
        return {"n": 0}
    wins = [x for x in rs if x > 0]
    losses = [x for x in rs if x < 0]
    eq, peak, mdd = 0.0, 0.0, 0.0
    curve = [0.0]
    for x in rs:
        eq += x; peak = max(peak, eq); mdd = max(mdd, peak - eq); curve.append(eq)
    gp, gl = sum(wins), abs(sum(losses))
    return {"n": len(rs), "win_rate": 100 * len(wins) / len(rs), "avg_r": statistics.mean(rs), "total_r": sum(rs),
            "pf": (gp / gl) if gl else None, "max_dd": mdd, "curve": curve, "best": max(rs), "worst": min(rs)}


def svg_curve(curve, w=720, h=200):
    if len(curve) < 2:
        return "<p>No closed trades yet.</p>"
    lo, hi = min(curve), max(curve)
    rng = (hi - lo) or 1.0
    pts = []
    for i, v in enumerate(curve):
        x = i / (len(curve) - 1) * (w - 20) + 10
        y = h - 15 - (v - lo) / rng * (h - 30)
        pts.append("%.1f,%.1f" % (x, y))
    zero_y = h - 15 - (0 - lo) / rng * (h - 30)
    return ('<svg viewBox="0 0 %d %d" width="100%%" height="%d" preserveAspectRatio="none">'
            '<line x1="0" y1="%.1f" x2="%d" y2="%.1f" stroke="#334155" stroke-dasharray="4 4"/>'
            '<polyline fill="none" stroke="#22c55e" stroke-width="2.5" points="%s"/></svg>') % (
        w, h, h, zero_y, w, zero_y, " ".join(pts))


def svg_hist(rs, w=720, h=180):
    if not rs:
        return "<p>No trades.</p>"
    bins = {k: 0 for k in ("<-2", "-2..-1", "-1..0", "0..1", "1..2", "2..3", ">3")}
    for x in rs:
        if x < -2: bins["<-2"] += 1
        elif x < -1: bins["-2..-1"] += 1
        elif x < 0: bins["-1..0"] += 1
        elif x < 1: bins["0..1"] += 1
        elif x < 2: bins["1..2"] += 1
        elif x < 3: bins["2..3"] += 1
        else: bins[">3"] += 1
    mx = max(bins.values()) or 1
    bw = (w - 40) / len(bins)
    parts = []
    for i, (k, v) in enumerate(bins.items()):
        bh = v / mx * (h - 40)
        x = 30 + i * bw
        col = "#ef4444" if k.startswith("-") or k == "<-2" else "#22c55e"
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s"/>' % (x, h - 25 - bh, bw - 8, bh, col))
        parts.append('<text x="%.1f" y="%d" fill="#94a3b8" font-size="11" text-anchor="middle">%s (%d)</text>' % (
            x + (bw - 8) / 2, h - 8, k, v))
    return '<svg viewBox="0 0 %d %d" width="100%%" height="%d">%s</svg>' % (w, h, h, "".join(parts))


def table_by(rows, key):
    groups = {}
    for r in rows:
        v = num(r.get("result_r"))
        if v is None:
            continue
        groups.setdefault(r.get(key) or "-", []).append(v)
    out = []
    for k, vals in sorted(groups.items(), key=lambda kv: -sum(kv[1])):
        w = sum(1 for x in vals if x > 0)
        out.append((k, len(vals), 100 * w / len(vals), statistics.mean(vals), sum(vals)))
    return out


def page(title, stats, rows, last, positions):
    closed = [r for r in rows if num(r.get("result_r")) is not None]
    rs = [num(r["result_r"]) for r in closed]
    kpis = ""
    if stats.get("n"):
        kpis = """<div class="kpis">
        <div class="kpi"><b>%d</b><span>trades</span></div>
        <div class="kpi"><b>%.1f%%</b><span>win rate</span></div>
        <div class="kpi"><b>%+.2fR</b><span>avg R</span></div>
        <div class="kpi"><b>%+.2fR</b><span>total R</span></div>
        <div class="kpi"><b>%s</b><span>profit factor</span></div>
        <div class="kpi"><b>%.2fR</b><span>max DD</span></div>
        </div>""" % (stats["n"], stats["win_rate"], stats["avg_r"], stats["total_r"],
                     ("%.2f" % stats["pf"]) if stats["pf"] else "∞", stats["max_dd"])

    def tbl(name, rows2):
        head = "<tr><th>%s</th><th>trades</th><th>win %%</th><th>avg R</th><th>total R</th></tr>" % name
        body = "".join("<tr><td>%s</td><td>%d</td><td>%.1f%%</td><td>%+.2f</td><td>%+.2f</td></tr>" % (
            html.escape(str(k)), n, wr, av, tt) for k, n, wr, av, tt in rows2)
        return "<table>%s%s</table>" % (head, body)

    pos_html = ""
    if positions:
        pos_html = "<h2>Open positions</h2><table><tr><th>symbol</th><th>side</th><th>volume</th><th>entry</th><th>sl</th><th>tp</th></tr>"
        for p in positions:
            pos_html += "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                html.escape(str(p.get("symbol"))), html.escape(str(p.get("side"))), p.get("volume"),
                p.get("entry"), p.get("sl"), p.get("tp"))
        pos_html += "</table>"

    trades_html = "<tr><th>date</th><th>symbol</th><th>side</th><th>strategy</th><th>entry</th><th>stop</th><th>result R</th><th>note</th></tr>"
    for r in (closed[-last:] if last else closed):
        trades_html += "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class='%s'>%s</td><td>%s</td></tr>" % (
            html.escape(str(r.get("date", ""))), html.escape(str(r.get("symbol", ""))), html.escape(str(r.get("side", ""))),
            html.escape(str(r.get("strategy", ""))), html.escape(str(r.get("entry", ""))), html.escape(str(r.get("stop", ""))),
            "pos" if (num(r.get("result_r")) or 0) > 0 else "neg", r.get("result_r"), html.escape(str(r.get("note", ""))[:60]))

    return """<!doctype html><html><head><meta charset="utf-8"><title>%s</title>
<style>
body{font-family:system-ui,Segoe UI,Arial;background:#0f172a;color:#e2e8f0;margin:24px;max-width:1000px}
h1{font-size:22px} h2{font-size:16px;margin-top:28px;color:#94a3b8;text-transform:uppercase;letter-spacing:.06em}
.kpis{display:flex;flex-wrap:wrap;gap:12px}.kpi{background:#1e293b;border-radius:10px;padding:12px 18px;min-width:110px}
.kpi b{display:block;font-size:22px}.kpi span{color:#94a3b8;font-size:12px}
table{border-collapse:collapse;width:100%%;font-size:13px;margin-top:8px}
th,td{border-bottom:1px solid #1e293b;padding:6px 8px;text-align:left} th{color:#94a3b8;font-weight:500}
.pos{color:#22c55e}.neg{color:#ef4444}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.card{background:#111c33;border-radius:12px;padding:14px}
small{color:#64748b}
</style></head><body>
<h1>%s</h1><small>generated %s — trading-chart-scanner report. Not financial advice.</small>
%s
<h2>Equity curve (R)</h2><div class="card">%s</div>
<div class="grid"><div><h2>R distribution</h2><div class="card">%s</div></div>
<div><h2>By strategy</h2>%s</div></div>
<h2>By symbol</h2>%s
%s
<h2>Last trades</h2><table>%s</table>
</body></html>""" % (
        html.escape(title), html.escape(title), datetime.now().strftime("%Y-%m-%d %H:%M"), kpis,
        svg_curve(stats.get("curve", [])), svg_hist(rs),
        tbl("strategy", table_by(rows, "strategy")), tbl("symbol", table_by(rows, "symbol")),
        pos_html, trades_html)


def main():
    ap = argparse.ArgumentParser(description="Build an HTML report/dashboard from the journal")
    ap.add_argument("--journal", default="trades.csv")
    ap.add_argument("--positions", help="positions JSON (list of open positions)")
    ap.add_argument("--out", default="report.html")
    ap.add_argument("--title", default="Trading journal report")
    ap.add_argument("--last", type=int, default=20)
    a = ap.parse_args()

    rows = load(a.journal)
    stats = compute_stats(rows)
    positions = None
    if a.positions and os.path.exists(a.positions):
        with open(a.positions, encoding="utf-8") as fh:
            positions = json.load(fh)
    html_doc = page(a.title, stats, rows, a.last, positions)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(html_doc)
    print("report written:", a.out, "(%d closed trades)" % stats.get("n", 0))


if __name__ == "__main__":
    main()
