#!/usr/bin/env python3
"""
Pattern engine: zigzag pivots, Fibonacci-harmonic patterns (Gartley, Bat, Butterfly,
Cypher), classical chart patterns (double top/bottom, head & shoulders, triangles,
channels, flags) and a zigzag-based Elliott-style structure read.

Usage
  python3 patterns.py data.csv --symbol BTCUSDT --timeframe 1h
  python3 patterns.py data.csv --json
  python3 patterns.py data.csv --zigzag-pct 3.0
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402


# --------------------------------------------------------------------------- #
#  Zigzag
# --------------------------------------------------------------------------- #

def zigzag(h, l, pct=3.0):
    """Percentage-reversal zigzag. Returns [(index, price, 'H'|'L'), ...]."""
    n = len(h)
    if n < 3 or pct <= 0:
        return []
    piv = []
    trend = 0  # 1 up, -1 down
    hi_i, hi_p = 0, h[0]
    lo_i, lo_p = 0, l[0]
    ext_i, ext_p = 0, h[0]
    for i in range(1, n):
        if trend == 0:
            if h[i] > hi_p:
                hi_i, hi_p = i, h[i]
            if l[i] < lo_p:
                lo_i, lo_p = i, l[i]
            if lo_p > 0 and (hi_p - lo_p) / lo_p * 100.0 >= pct:
                if hi_i > lo_i:       # low came first -> uptrend started at the low
                    piv.append((lo_i, lo_p, "L"))
                    trend, ext_i, ext_p = 1, hi_i, hi_p
                else:                 # high came first -> downtrend started at the high
                    piv.append((hi_i, hi_p, "H"))
                    trend, ext_i, ext_p = -1, lo_i, lo_p
            continue
        if trend == 1:
            if h[i] > ext_p:
                ext_i, ext_p = i, h[i]
            elif ext_p > 0 and (ext_p - l[i]) / ext_p * 100.0 >= pct:
                piv.append((ext_i, ext_p, "H"))
                trend, ext_i, ext_p = -1, i, l[i]
        else:
            if l[i] < ext_p:
                ext_i, ext_p = i, l[i]
            elif ext_p > 0 and (h[i] - ext_p) / ext_p * 100.0 >= pct:
                piv.append((ext_i, ext_p, "L"))
                trend, ext_i, ext_p = 1, i, h[i]
    if trend != 0:
        piv.append((ext_i, ext_p, "H" if trend == 1 else "L"))
    return piv


# --------------------------------------------------------------------------- #
#  Harmonics
# --------------------------------------------------------------------------- #

HARMONICS = {
    # name: (B retrace XA range, D retrace XA range)
    "Gartley": ((0.56, 0.68), (0.74, 0.83)),
    "Bat": ((0.36, 0.52), (0.84, 0.92)),
    "Butterfly": ((0.73, 0.82), (1.23, 1.33)),
    "Cypher": ((0.36, 0.68), (0.74, 0.83)),
}


def _in(x, rng):
    return rng[0] <= x <= rng[1]


def harmonics(pivots):
    out = []
    if len(pivots) < 5:
        return out
    for k in range(len(pivots) - 5, max(-1, len(pivots) - 8), -1):
        X, A, B, C, D = pivots[k:k + 5]
        xa = abs(A[1] - X[1])
        if xa == 0:
            continue
        ab = abs(B[1] - A[1]); bc = abs(C[1] - B[1]); cd = abs(D[1] - C[1])
        if ab == 0 or bc == 0:
            continue
        b_ret = ab / xa
        d_ret = abs(D[1] - A[1]) / xa
        c_ret = bc / ab
        for name, (br, dr) in HARMONICS.items():
            if _in(b_ret, br) and _in(d_ret, dr) and 0.35 <= c_ret <= 0.9:
                # direction: X->A up means the pattern completes at D (potential long if D is a low)
                direction = "bullish" if (A[1] < X[1] and D[1] < C[1]) else "bearish"
                if direction == "bullish" and D[2] == "L" or direction == "bearish" and D[2] == "H":
                    out.append({"pattern": name, "direction": direction, "B_retrace": round(b_ret, 3),
                                "D_retrace": round(d_ret, 3), "PRZ": [round(D[1] * (1.02 if direction == "bearish" else 0.98), 6), round(D[1], 6)],
                                "D_index": D[0], "D_price": D[1]})
                break
    return out


# --------------------------------------------------------------------------- #
#  Classical chart patterns (heuristic candidates)
# --------------------------------------------------------------------------- #

def double_top_bottom(pivots, tol=0.02):
    out = []
    hl = [p for p in pivots if p[2] == "H"]
    ll = [p for p in pivots if p[2] == "L"]
    if len(hl) >= 2:
        a, b = hl[-2], hl[-1]
        if abs(a[1] - b[1]) / max(a[1], 1e-9) <= tol and b[0] - a[0] >= 5:
            trough = min(p[1] for p in pivots if a[0] < p[0] < b[0]) if any(a[0] < p[0] < b[0] for p in pivots) else None
            out.append({"pattern": "double_top", "peaks": [a[1], b[1]], "neckline": trough,
                        "invalidation": round(max(a[1], b[1]) * 1.01, 6)})
    if len(ll) >= 2:
        a, b = ll[-2], ll[-1]
        if abs(a[1] - b[1]) / max(a[1], 1e-9) <= tol and b[0] - a[0] >= 5:
            peak = max(p[1] for p in pivots if a[0] < p[0] < b[0]) if any(a[0] < p[0] < b[0] for p in pivots) else None
            out.append({"pattern": "double_bottom", "troughs": [a[1], b[1]], "neckline": peak,
                        "invalidation": round(min(a[1], b[1]) * 0.99, 6)})
    return out


def head_shoulders(pivots, tol=0.05, h=None, l=None):
    hl = [p for p in pivots if p[2] == "H"]
    ll = [p for p in pivots if p[2] == "L"]
    out = []
    for k in range(len(hl) - 3, -1, -1):
        ls, hd, rs = hl[k], hl[k + 1], hl[k + 2]
        if h is not None and rs[0] + 1 < len(h) and max(h[rs[0] + 1:]) > hd[1]:
            continue  # invalidated: price traded above the head after the pattern
        if hd[1] > ls[1] and hd[1] > rs[1] and abs(ls[1] - rs[1]) / max(ls[1], 1e-9) <= tol and hd[0] > ls[0] and rs[0] > hd[0]:
            lows = [p[1] for p in ll if ls[0] < p[0] < rs[0]]
            out.append({"pattern": "head_and_shoulders", "head": hd[1], "shoulders": [ls[1], rs[1]],
                        "neckline": min(lows) if lows else None})
            break
    low = [p for p in pivots if p[2] == "L"]
    hi = [p for p in pivots if p[2] == "H"]
    for k in range(len(low) - 3, -1, -1):
        ls, hd, rs = low[k], low[k + 1], low[k + 2]
        if l is not None and rs[0] + 1 < len(l) and min(l[rs[0] + 1:]) < hd[1]:
            continue  # invalidated: price traded below the head after the pattern
        if hd[1] < ls[1] and hd[1] < rs[1] and abs(ls[1] - rs[1]) / max(ls[1], 1e-9) <= tol:
            high = [p[1] for p in hi if ls[0] < p[0] < rs[0]]
            out.append({"pattern": "inverse_head_and_shoulders", "head": hd[1], "shoulders": [ls[1], rs[1]],
                        "neckline": max(high) if high else None})
            break
    return out


def _slope(points):
    """Least-squares slope of price vs bar index."""
    n = len(points)
    sx = sum(p[0] for p in points); sy = sum(p[1] for p in points)
    sxx = sum(p[0] * p[0] for p in points); sxy = sum(p[0] * p[1] for p in points)
    den = n * sxx - sx * sx
    return (n * sxy - sx * sy) / den if den else 0.0


def triangle_channel(pivots, min_pts=3):
    hl = [p for p in pivots if p[2] == "H"][-4:]
    ll = [p for p in pivots if p[2] == "L"][-4:]
    out = []
    if len(hl) >= min_pts and len(ll) >= min_pts:
        sh, sl = _slope(hl), _slope(ll)
        if sh < 0 and sl > 0:
            out.append({"pattern": "triangle_symmetrical", "upper_slope": round(sh, 4), "lower_slope": round(sl, 4)})
        elif abs(sh) < abs(sl) * 0.25 and abs(sh) < 1e-9 + abs(sl) * 0.5 and sh > 0 and sl > 0:
            out.append({"pattern": "ascending_triangle", "upper_slope": round(sh, 4), "lower_slope": round(sl, 4)})
        elif abs(sl) < abs(sh) * 0.25 and sh < 0 and sl < 0:
            out.append({"pattern": "descending_triangle", "upper_slope": round(sh, 4), "lower_slope": round(sl, 4)})
        elif sh * sl > 0 and abs(sh - sl) < abs(sh) * 0.3:
            out.append({"pattern": "channel_" + ("up" if sh > 0 else "down"),
                        "slope": round((sh + sl) / 2, 4)})
    return out


def flag_pattern(c, look=10, impulse_pct=4.0):
    """Impulse followed by a tight consolidation (flag / pennant candidate)."""
    n = len(c)
    if n < look * 3:
        return []
    cons = c[-look:]
    before = c[-look * 2:-look]
    imp = (before[-1] / before[0] - 1) * 100 if before[0] else 0
    cons_range = (max(cons) - min(cons)) / (min(cons) or 1) * 100
    out = []
    if abs(imp) >= impulse_pct and cons_range <= abs(imp) * 0.5:
        out.append({"pattern": "bull_flag" if imp > 0 else "bear_flag", "impulse_pct": round(imp, 2),
                    "consolidation_range_pct": round(cons_range, 2)})
    return out


# --------------------------------------------------------------------------- #
#  Elliott-style read from the zigzag
# --------------------------------------------------------------------------- #

def elliott_read(pivots):
    if len(pivots) < 4:
        return {"note": "not enough pivots"}
    last = pivots[-4:]
    lows = [p[1] for p in last if p[2] == "L"]
    highs = [p[1] for p in last if p[2] == "H"]
    if len(lows) >= 2 and len(highs) >= 2:
        wave_up = lows[-1] > lows[0] and highs[-1] > highs[0]
        wave_dn = lows[-1] < lows[0] and highs[-1] < highs[0]
        if wave_up:
            return {"count": "impulse up (1-2-3-4-5 / 3rd or 5th wave in progress)", "note": "subjective — invalidation below the last higher low %.4g" % lows[-1]}
        if wave_dn:
            return {"count": "impulse down (corrective bounce possible)", "note": "subjective — invalidation above the last lower high %.4g" % highs[-1]}
    return {"count": "unclear / corrective", "note": "wave counts are subjective — trade only with confirmation"}


# --------------------------------------------------------------------------- #
#  Wyckoff-ish phase heuristic
# --------------------------------------------------------------------------- #

def wyckoff_phase(c, h, l, v, look=60):
    if len(c) < look:
        return None
    seg_c = c[-look:]; seg_h = h[-look:]; seg_l = l[-look:]; seg_v = v[-look:]
    rng = (max(seg_h) - min(seg_l)) / (min(seg_l) or 1) * 100
    vol_first = sum(seg_v[:look // 2]); vol_second = sum(seg_v[look // 2:]) or 1
    vol_trend = vol_second / vol_first
    if rng < 8 and vol_trend < 1.1:
        return "range / accumulation-distribution (wide range %.1f%%, volume stable)" % rng
    if seg_c[-1] > seg_c[0] and vol_trend > 1.1:
        return "markup (price up %.1f%% with rising volume)" % ((seg_c[-1] / seg_c[0] - 1) * 100)
    if seg_c[-1] < seg_c[0] and vol_trend > 1.1:
        return "markdown (price down %.1f%% with rising volume)" % ((seg_c[-1] / seg_c[0] - 1) * 100)
    return "transition (range %.1f%%, volume trend %.2f)" % (rng, vol_trend)


def analyse(o, h, l, c, v, pct=0.0):
    if not pct or pct <= 0:
        a = scan.atr(h, l, c, 14)[-1] or (c[-1] * 0.01)
        pct = max(0.5, min(8.0, round(2.5 * a / c[-1] * 100.0, 2)))
    piv = zigzag(h, l, pct)
    return {
        "zigzag_pct": round(pct, 2),
        "pivots": [{"idx": i, "price": p, "kind": k} for i, p, k in piv[-12:]],
        "harmonics": harmonics(piv),
        "double_top_bottom": double_top_bottom(piv),
        "head_shoulders": head_shoulders(piv, h=h, l=l),
        "triangles_channels": triangle_channel(piv),
        "flags": flag_pattern(c),
        "elliott": elliott_read(piv),
        "wyckoff": wyckoff_phase(c, h, l, v),
    }


def main():
    ap = argparse.ArgumentParser(description="Pattern engine (zigzag, harmonics, chart patterns)")
    ap.add_argument("file"); ap.add_argument("--symbol"); ap.add_argument("--timeframe", default="1h")
    ap.add_argument("--zigzag-pct", type=float, default=0.0, help="reversal %% for the zigzag (0 = auto from ATR)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    t, o, h, l, c, v = scan.load_any(a.file)
    sym = a.symbol or os.path.splitext(os.path.basename(a.file))[0]
    res = analyse(o, h, l, c, v, a.zigzag_pct)
    res["symbol"] = sym
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
        return
    print("PATTERNS  %s  %s   price %s   zigzag %s%%   pivots %d" % (sym, a.timeframe, c[-1], res["zigzag_pct"], len(res["pivots"])))
    print("\nHarmonics:")
    if res["harmonics"]:
        for x in res["harmonics"]:
            print("  %s %s  B %.3f  D %.3f  PRZ %s" % (x["pattern"], x["direction"], x["B_retrace"], x["D_retrace"], x["PRZ"]))
    else:
        print("  no harmonic pattern in the last pivots")
    print("\nChart patterns:")
    items = res["double_top_bottom"] + res["head_shoulders"] + res["triangles_channels"] + res["flags"]
    if items:
        for x in items:
            print("  " + json.dumps(x, ensure_ascii=False))
    else:
        print("  none detected")
    print("\nElliott (subjective): %s" % res["elliott"].get("count"))
    print("Wyckoff (heuristic): %s" % res["wyckoff"])
    print("\nLast pivots: " + ", ".join("%s@%.4g" % (p["kind"], p["price"]) for p in res["pivots"][-6:]))
    print("\nPattern candidates from an algorithm — confirm on the chart before acting. Not financial advice.")


if __name__ == "__main__":
    main()
