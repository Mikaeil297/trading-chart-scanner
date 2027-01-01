#!/usr/bin/env python3
"""
Market scanner / signal helper for the trading-chart-scanner skill.

Pure standard library (no numpy / pandas needed).

Input : an OHLCV file (CSV or JSON, see --help) for ONE symbol/timeframe.
Output: a text signal card, or JSON with --json.

What it does
  - Computes EMA(9,20,50,200), RSI(14), MACD(12,26,9), ATR(14), ADX(14),
    Bollinger(20,2), Stochastic(14,3), OBV, volume average.
  - Finds swing highs/lows (fractals) and clusters them into support /
    resistance zones.
  - Detects Fair Value Gaps (3-candle imbalance).
  - Detects simple order blocks (last opposite candle before a break of structure).
  - Scores a LONG / SHORT bias (0..10) and builds a trade plan
    (entry zone, stop loss, TP1/TP2/TP3, R:R).

Usage
  python3 scan.py data.csv --symbol BTCUSDT --timeframe 1h
  python3 scan.py data.json --json
  python3 scan.py --dir ./data --top 20        # batch: rank many CSV files
  python3 scan.py --demo                       # synthetic data self-test

CSV columns (case-insensitive, any common alias):
  time/date/datetime/timestamp, open/o, high/h, low/l, close/c, volume/v
  If there is no time column the bar index is used.
"""

import argparse
import csv
import json
import math
import os
import random
import sys

# --------------------------------------------------------------------------- #
#  Helpers
# --------------------------------------------------------------------------- #

def _f(x, default=None):
    try:
        v = float(x)
        if math.isnan(v) or math.isinf(v):
            return default
        return v
    except (TypeError, ValueError):
        return default


def pct(a, b):
    """(a-b)/b*100, safe."""
    if b in (0, None):
        return None
    return (a - b) / b * 100.0


# --------------------------------------------------------------------------- #
#  Indicators (pure python)
# --------------------------------------------------------------------------- #

def sma(vals, n):
    out = [None] * len(vals)
    s = 0.0
    for i, v in enumerate(vals):
        s += v
        if i >= n:
            s -= vals[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def ema(vals, n):
    out = [None] * len(vals)
    if len(vals) < n:
        return out
    k = 2.0 / (n + 1)
    prev = sum(vals[:n]) / n
    out[n - 1] = prev
    for i in range(n, len(vals)):
        prev = (vals[i] - prev) * k + prev
        out[i] = prev
    return out


def stdev(vals, n, mean_series):
    out = [None] * len(vals)
    for i in range(n - 1, len(vals)):
        m = mean_series[i]
        if m is None:
            continue
        s = 0.0
        for j in range(i - n + 1, i + 1):
            d = vals[j] - m
            s += d * d
        out[i] = math.sqrt(s / n)
    return out


def rsi(closes, n=14):
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains, losses = 0.0, 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    ag, al = gains / n, losses / n
    out[n] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0.0)) / n
        al = (al * (n - 1) + max(-d, 0.0)) / n
        out[i] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    return out


def macd(closes, fast=12, slow=26, sig=9):
    ef, es = ema(closes, fast), ema(closes, slow)
    line = [None] * len(closes)
    for i in range(len(closes)):
        if ef[i] is not None and es[i] is not None:
            line[i] = ef[i] - es[i]
    first = next((i for i, v in enumerate(line) if v is not None), None)
    signal = [None] * len(closes)
    hist = [None] * len(closes)
    if first is not None and len(closes) - first >= sig:
        sub = line[first:]
        s = ema(sub, sig)
        for k, v in enumerate(s):
            signal[first + k] = v
        for i in range(len(closes)):
            if line[i] is not None and signal[i] is not None:
                hist[i] = line[i] - signal[i]
    return line, signal, hist


def true_range(h, l, c):
    out = [None] * len(c)
    for i in range(1, len(c)):
        out[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    return out


def atr(h, l, c, n=14):
    tr = true_range(h, l, c)
    out = [None] * len(c)
    if len(c) <= n:
        return out
    first = [t for t in tr[1:n + 1] if t is not None]
    if len(first) < n:
        return out
    prev = sum(first) / n
    out[n] = prev
    for i in range(n + 1, len(c)):
        prev = (prev * (n - 1) + tr[i]) / n
        out[i] = prev
    return out


def adx(h, l, c, n=14):
    """Wilder ADX. Returns (adx_series, plus_di, minus_di)."""
    size = len(c)
    adx_s = [None] * size
    pdi = [None] * size
    mdi = [None] * size
    if size < 2 * n + 1:
        return adx_s, pdi, mdi
    tr, pdm, ndm = [0.0] * size, [0.0] * size, [0.0] * size
    for i in range(1, size):
        up = h[i] - h[i - 1]
        dn = l[i - 1] - l[i]
        pdm[i] = up if (up > dn and up > 0) else 0.0
        ndm[i] = dn if (dn > up and dn > 0) else 0.0
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    atr_s = sum(tr[1:n + 1])
    p_s = sum(pdm[1:n + 1])
    m_s = sum(ndm[1:n + 1])
    dx_list = []
    for i in range(n + 1, size):
        atr_s = atr_s - atr_s / n + tr[i]
        p_s = p_s - p_s / n + pdm[i]
        m_s = m_s - m_s / n + ndm[i]
        if atr_s == 0:
            continue
        p = 100.0 * p_s / atr_s
        m = 100.0 * m_s / atr_s
        pdi[i], mdi[i] = p, m
        dx = 0.0 if (p + m) == 0 else 100.0 * abs(p - m) / (p + m)
        dx_list.append((i, dx))
    if len(dx_list) < n:
        return adx_s, pdi, mdi
    prev = sum(d for _, d in dx_list[:n]) / n
    adx_s[dx_list[n - 1][0]] = prev
    for k in range(n, len(dx_list)):
        i, dx = dx_list[k]
        prev = (prev * (n - 1) + dx) / n
        adx_s[i] = prev
    return adx_s, pdi, mdi


def stoch(h, l, c, n=14, d=3):
    k_s = [None] * len(c)
    for i in range(n - 1, len(c)):
        hh = max(h[i - n + 1:i + 1])
        ll = min(l[i - n + 1:i + 1])
        k_s[i] = 50.0 if hh == ll else 100.0 * (c[i] - ll) / (hh - ll)
    first = next((i for i, v in enumerate(k_s) if v is not None), None)
    d_s = [None] * len(c)
    if first is not None:
        for i in range(first + d - 1, len(c)):
            seg = [x for x in k_s[i - d + 1:i + 1] if x is not None]
            if len(seg) == d:
                d_s[i] = sum(seg) / d
    return k_s, d_s


def obv(c, v):
    out = [0.0] * len(c)
    for i in range(1, len(c)):
        if c[i] > c[i - 1]:
            out[i] = out[i - 1] + v[i]
        elif c[i] < c[i - 1]:
            out[i] = out[i - 1] - v[i]
        else:
            out[i] = out[i - 1]
    return out


# --------------------------------------------------------------------------- #
#  Structure: swings, zones, FVG, order blocks
# --------------------------------------------------------------------------- #

def swings(h, l, k=2):
    """Fractal swing highs/lows. Returns lists of (index, price)."""
    sh, sl = [], []
    for i in range(k, len(h) - k):
        seg_h = h[i - k:i + k + 1]
        seg_l = l[i - k:i + k + 1]
        if h[i] == max(seg_h) and h[i] > h[i - 1] and (i + 1 >= len(h) or h[i] > h[i + 1]):
            sh.append((i, h[i]))
        if l[i] == min(seg_l) and l[i] < l[i - 1] and (i + 1 >= len(l) or l[i] < l[i + 1]):
            sl.append((i, l[i]))
    return sh, sl


def cluster_zones(levels, tol):
    """Cluster price levels (list of (price, idx)) into zones."""
    if not levels:
        return []
    levels = sorted(levels)
    clusters = [[levels[0]]]
    for lv in levels[1:]:
        if lv[0] - clusters[-1][-1][0] <= tol:
            clusters[-1].append(lv)
        else:
            clusters.append([lv])
    zones = []
    for cl in clusters:
        prices = [p for p, _ in cl]
        zones.append({
            "low": min(prices) - tol * 0.25,
            "high": max(prices) + tol * 0.25,
            "touches": len(cl),
            "last_idx": max(i for _, i in cl),
            "mid": sum(prices) / len(prices),
        })
    return zones


def find_fvg(h, l, lookback=60):
    out = []
    n = len(h)
    start = max(2, n - lookback)
    for i in range(start, n):
        # bullish gap: low[i] > high[i-2]
        if l[i] > h[i - 2]:
            out.append({"dir": "bull", "low": h[i - 2], "high": l[i], "idx": i})
        # bearish gap: high[i] < low[i-2]
        if h[i] < l[i - 2]:
            out.append({"dir": "bear", "low": h[i], "high": l[i - 2], "idx": i})
    return out


def find_order_blocks(o, h, l, c, sh, sl, lookback=80):
    """Simple OB: last opposite-colour candle before a break of structure."""
    obs = []
    n = len(c)
    start = max(1, n - lookback)
    # bullish BOS: close above a swing high that was formed before
    for i in range(start, n):
        for (si, sp) in sh:
            if si < i and c[i] > sp and c[i - 1] <= sp:
                # find last bearish candle before i (within 10 bars)
                for j in range(i - 1, max(0, i - 12), -1):
                    if c[j] < o[j]:
                        obs.append({"dir": "bull", "low": l[j], "high": max(o[j], c[j]), "idx": j})
                        break
                break
    for i in range(start, n):
        for (si, sp) in sl:
            if si < i and c[i] < sp and c[i - 1] >= sp:
                for j in range(i - 1, max(0, i - 12), -1):
                    if c[j] > o[j]:
                        obs.append({"dir": "bear", "low": min(o[j], c[j]), "high": h[j], "idx": j})
                        break
                break
    # keep most recent per direction
    res = {}
    for ob in obs:
        key = (ob["dir"], round(ob["low"], 6), round(ob["high"], 6))
        if key not in res or ob["idx"] > res[key]["idx"]:
            res[key] = ob
    return list(res.values())


# --------------------------------------------------------------------------- #
#  Data loading
# --------------------------------------------------------------------------- #

ALIASES = {
    "time": ["time", "date", "datetime", "timestamp", "open_time", "t"],
    "open": ["open", "o"],
    "high": ["high", "h"],
    "low": ["low", "l"],
    "close": ["close", "c", "price"],
    "volume": ["volume", "v", "vol", "quote_volume", "base_volume"],
}


def _pick(row, names):
    for n in names:
        for k in row:
            if k.strip().lower() == n:
                return row[k]
    return None


def load_csv(path):
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            rows.append(r)
    return rows


def rows_to_ohlcv(rows):
    o, h, l, c, v, t = [], [], [], [], [], []
    for i, r in enumerate(rows):
        ro = _f(_pick(r, ALIASES["open"]))
        rh = _f(_pick(r, ALIASES["high"]))
        rl = _f(_pick(r, ALIASES["low"]))
        rc = _f(_pick(r, ALIASES["close"]))
        rv = _f(_pick(r, ALIASES["volume"]), 0.0)
        if None in (ro, rh, rl, rc):
            continue
        o.append(ro); h.append(rh); l.append(rl); c.append(rc); v.append(rv or 0.0)
        rt = _pick(r, ALIASES["time"])
        t.append(rt if rt is not None else str(i))
    return t, o, h, l, c, v


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict):
        data = data.get("data") or data.get("klines") or data.get("bars") or data.get("candles") or []
    rows = []
    for r in data:
        if isinstance(r, dict):
            rows.append({k.lower(): v for k, v in r.items()})
        elif isinstance(r, (list, tuple)) and len(r) >= 5:
            # [time, open, high, low, close, volume]
            if len(r) >= 6:
                rows.append({"time": r[0], "open": r[1], "high": r[2], "low": r[3], "close": r[4], "volume": r[5]})
            else:
                rows.append({"open": r[0], "high": r[1], "low": r[2], "close": r[3], "volume": r[4]})
    return rows


def load_any(path):
    if path.lower().endswith(".json"):
        return rows_to_ohlcv(load_json(path))
    return rows_to_ohlcv(load_csv(path))


# --------------------------------------------------------------------------- #
#  Analysis
# --------------------------------------------------------------------------- #

def analyze(symbol, tf, t, o, h, l, c, v, style="swing", min_rr=2.0):
    n = len(c)
    if n < 60:
        raise SystemExit("Need at least 60 candles, got %d" % n)

    e9, e20, e50, e200 = ema(c, 9), ema(c, 20), ema(c, 50), ema(c, 200)
    rsi_s = rsi(c, 14)
    macd_l, macd_s, macd_h = macd(c)
    atr_s = atr(h, l, c, 14)
    adx_s, pdi, mdi = adx(h, l, c, 14)
    bb_mid = sma(c, 20)
    bb_sd = stdev(c, 20, bb_mid)
    k_s, d_s = stoch(h, l, c, 14, 3)
    obv_s = obv(c, v)
    vol_avg = sma(v, 20)

    last = n - 1
    price = c[last]
    A = atr_s[last] or (max(h[-14:]) - min(l[-14:])) / 14.0 or (price * 0.01)

    def g(series, i=last):
        return series[i] if i < len(series) else None

    # ---- trend ----------------------------------------------------------
    trend = "RANGE"
    if e50[last] is not None and e200[last] is not None:
        if e20[last] > e50[last] > e200[last]:
            trend = "UP"
        elif e20[last] < e50[last] < e200[last]:
            trend = "DOWN"
    elif e20[last] is not None and e50[last] is not None:
        trend = "UP" if e20[last] > e50[last] else "DOWN"

    # ---- structure ------------------------------------------------------
    sh, sl = swings(h, l, k=2)
    recent_sh = sh[-4:]
    recent_sl = sl[-4:]
    struct = "mixed"
    if len(recent_sh) >= 2 and len(recent_sl) >= 2:
        hh = recent_sh[-1][1] > recent_sh[-2][1]
        hl = recent_sl[-1][1] > recent_sl[-2][1]
        lh = recent_sh[-1][1] < recent_sh[-2][1]
        ll = recent_sl[-1][1] < recent_sl[-2][1]
        if hh and hl:
            struct = "bullish (HH/HL)"
        elif lh and ll:
            struct = "bearish (LH/LL)"
        elif hh or hl:
            struct = "turning bullish"
        elif lh or ll:
            struct = "turning bearish"

    # ---- zones ----------------------------------------------------------
    tol = A * 0.7
    res_levels = [(p, i) for i, p in sh]
    sup_levels = [(p, i) for i, p in sl]
    res_zones = [z for z in cluster_zones(res_levels, tol) if z["low"] >= price - A * 0.5]
    sup_zones = [z for z in cluster_zones(sup_levels, tol) if z["high"] <= price + A * 0.5]
    res_zones.sort(key=lambda z: z["low"])
    sup_zones.sort(key=lambda z: -z["high"])
    res_zones = res_zones[:4]
    sup_zones = sup_zones[:4]

    def in_zone(px, z, pad=0.35):
        return (z["low"] - pad * A) <= px <= (z["high"] + pad * A)

    fvgs = find_fvg(h, l, lookback=60)
    # keep only unfilled FVGs (price has not fully traded back through)
    opens = []
    for f in fvgs:
        if f["dir"] == "bull":
            if min(l[f["idx"]:]) > f["low"]:      # not filled
                opens.append(f)
        else:
            if max(h[f["idx"]:]) < f["high"]:
                opens.append(f)
    obs = find_order_blocks(o, h, l, c, sh, sl, lookback=80)

    # ---- scoring --------------------------------------------------------
    long_score, short_score = 0.0, 0.0
    notes_long, notes_short = [], []
    flags = []

    # 1. trend (0-2)
    if trend == "UP":
        long_score += 2; short_score -= 2; notes_long.append("EMA stack UP (+2)")
    elif trend == "DOWN":
        short_score += 2; long_score -= 2; notes_short.append("EMA stack DOWN (+2)")
    else:
        flags.append("No clear EMA trend")

    # 2. structure (0-2)
    if struct.startswith("bullish"):
        long_score += 2; short_score -= 1; notes_long.append("HH/HL structure (+2)")
    elif struct.startswith("bearish"):
        short_score += 2; long_score -= 1; notes_short.append("LH/LL structure (+2)")

    # 3. location: near support/demand or resistance/supply (0-2)
    near_sup = next((z for z in sup_zones if in_zone(price, z)), None)
    near_res = next((z for z in res_zones if in_zone(price, z)), None)
    if near_sup:
        long_score += 2; notes_long.append("Price at support %.2f-%.2f (+2)" % (near_sup["low"], near_sup["high"]))
    if near_res:
        short_score += 2; notes_short.append("Price at resistance %.2f-%.2f (+2)" % (near_res["low"], near_res["high"]))
    if near_sup and near_res:
        flags.append("Price inside a range between support and resistance")

    # 4. RSI (0-1, penalty if extreme against direction)
    r = rsi_s[last]
    if r is not None:
        if 45 <= r <= 70:
            long_score += 1; notes_long.append("RSI %0.1f healthy (+1)" % r)
        if 30 <= r <= 55:
            short_score += 1; notes_short.append("RSI %0.1f healthy (+1)" % r)
        if r >= 75:
            long_score -= 1; flags.append("RSI overbought (%.1f)" % r)
        if r <= 25:
            short_score -= 1; flags.append("RSI oversold (%.1f)" % r)

    # 5. MACD histogram direction (0-1)
    if macd_h[last] is not None and n > 2 and macd_h[last - 1] is not None:
        if macd_h[last] > 0 and macd_h[last] > macd_h[last - 1]:
            long_score += 1; notes_long.append("MACD hist rising (+1)")
        if macd_h[last] < 0 and macd_h[last] < macd_h[last - 1]:
            short_score += 1; notes_short.append("MACD hist falling (+1)")

    # 6. ADX trend strength (0-1)
    adxv = adx_s[last]
    if adxv is not None and adxv >= 20:
        if pdi[last] and mdi[last] and pdi[last] > mdi[last]:
            long_score += 1; notes_long.append("ADX %0.1f, +DI>−DI (+1)" % adxv)
        elif pdi[last] and mdi[last] and mdi[last] > pdi[last]:
            short_score += 1; notes_short.append("ADX %0.1f, −DI>+DI (+1)" % adxv)
    if adxv is not None and adxv < 18:
        flags.append("ADX below 18: weak trend / chop")

    # 7. volume confirmation (0-1)
    vratio = (v[last] / vol_avg[last]) if vol_avg[last] else None
    if vratio is not None and vratio >= 1.3:
        bias_now = "LONG" if long_score >= short_score else "SHORT"
        if bias_now == "LONG":
            long_score += 1; notes_long.append("Volume %.1fx avg (+1)" % vratio)
        else:
            short_score += 1; notes_short.append("Volume %.1fx avg (+1)" % vratio)
    elif vratio is not None and vratio < 0.5:
        flags.append("Volume very low (%.1fx avg)" % vratio)

    # 8. FVG / OB confluence (0-1)
    bull_fvg = [f for f in opens if f["dir"] == "bull" and in_zone(price, f)]
    bear_fvg = [f for f in opens if f["dir"] == "bear" and in_zone(price, f)]
    bull_ob = [b for b in obs if b["dir"] == "bull" and in_zone(price, b)]
    bear_ob = [b for b in obs if b["dir"] == "bear" and in_zone(price, b)]
    if bull_fvg or bull_ob:
        long_score += 1; notes_long.append("Inside bullish FVG/OB (+1)")
    if bear_fvg or bear_ob:
        short_score += 1; notes_short.append("Inside bearish FVG/OB (+1)")

    # clamp to 0..10
    long_score = max(0.0, min(10.0, long_score))
    short_score = max(0.0, min(10.0, short_score))

    # ---- decision -------------------------------------------------------
    bias = "NEUTRAL"
    score = 0.0
    if long_score >= 5.0 and long_score - short_score >= 1.5:
        bias, score = "LONG", long_score
    elif short_score >= 5.0 and short_score - long_score >= 1.5:
        bias, score = "SHORT", short_score

    # ---- trade plan (built for R:R quality, v4.2) -------------------------
    # Rules:
    #   * entry sits inside the zone, 35 % of the way from the proximal edge
    #     (better price than the zone middle -> smaller risk, higher R:R)
    #   * the first target is the first OPPOSING zone that is at least min_rr
    #     away. A nearer opposing zone that would cap the trade below min_rr
    #     blocks the trade (status POOR R:R) instead of giving a 1:1 trade.
    #   * TP2 / TP3 come from further zones or from min_rr multiples.
    plan = None
    rr_check = None
    if bias in ("LONG", "SHORT"):
        buf = 0.5 * A if style == "swing" else 0.3 * A
        min_rr = max(1.0, float(min_rr))
        if bias == "LONG":
            ez = near_sup or {"low": price - 0.3 * A, "high": price + 0.05 * A}
            stop = ez["low"] - buf
            depth = ez["high"] - ez["low"]
            entry_ref = ez["high"] - 0.35 * depth            # 35 % into the zone from the top
            risk = max(entry_ref - stop, A * 0.25)
            # opposing zones above the entry, sorted by distance
            candidates = sorted([(z["mid"], z) for z in res_zones if z["mid"] > entry_ref + 0.1 * risk],
                                key=lambda t: t[0])
            first_r = ((candidates[0][0] - entry_ref) / risk) if candidates else None
            if first_r is not None and first_r < min_rr:
                # an opposing zone sits in the way closer than min_rr -> no quality trade
                tps = []
                rrs = []
                status_rr = "POOR R:R"
                rr_note = ("nearest resistance %.4g gives only %.2fR (< %.1fR) — price has to cross it first"
                           % (candidates[0][0], first_r, min_rr))
            else:
                tps = [round(c[0], 6) for c in candidates if (c[0] - entry_ref) / risk <= 6.0][:3]
                mults = [min_rr, min_rr * 1.6, min_rr * 2.6]
                while len(tps) < 3:
                    tps.append(round(entry_ref + risk * mults[len(tps)], 6))
                tps = sorted(set(tps))[:3]
                rrs = [round((tp - entry_ref) / risk, 2) for tp in tps]
                status_rr = None
                rr_note = None
        else:
            ez = near_res or {"low": price - 0.05 * A, "high": price + 0.3 * A}
            stop = ez["high"] + buf
            depth = ez["high"] - ez["low"]
            entry_ref = ez["low"] + 0.35 * depth             # 35 % into the zone from the bottom
            risk = max(stop - entry_ref, A * 0.25)
            candidates = sorted([(z["mid"], z) for z in sup_zones if z["mid"] < entry_ref - 0.1 * risk],
                                key=lambda t: -t[0])
            first_r = ((entry_ref - candidates[0][0]) / risk) if candidates else None
            if first_r is not None and first_r < min_rr:
                tps = []
                rrs = []
                status_rr = "POOR R:R"
                rr_note = ("nearest support %.4g gives only %.2fR (< %.1fR) — price has to cross it first"
                           % (candidates[0][0], first_r, min_rr))
            else:
                tps = [round(c[0], 6) for c in candidates if (entry_ref - c[0]) / risk <= 6.0][:3]
                mults = [min_rr, min_rr * 1.6, min_rr * 2.6]
                while len(tps) < 3:
                    tps.append(round(entry_ref - risk * mults[len(tps)], 6))
                tps = sorted(set(tps), reverse=True)[:3]
                rrs = [round((entry_ref - tp) / risk, 2) for tp in tps]
                status_rr = None
                rr_note = None

        dist_atr = abs(price - entry_ref) / A
        plan = {
            "entry_low": round(ez["low"], 6),
            "entry_high": round(ez["high"], 6),
            "entry_ref": round(entry_ref, 6),
            "stop": round(stop, 6),
            "risk_per_unit": round(risk, 6),
            "tp": tps,
            "rr": rrs,
            "min_rr": round(min_rr, 2),
            "rr1": rrs[0] if rrs else None,
            "pass_rr": bool(rrs and rrs[0] >= min_rr),
            "distance_to_entry_atr": round(dist_atr, 2),
            "status": status_rr or ("AT ENTRY ZONE" if dist_atr <= 0.6 else "WAIT FOR PULLBACK"),
        }
        if rr_note:
            plan["rr_note"] = rr_note
            flags.append(rr_note)
        if dist_atr > 2.0:
            flags.append("Price is %.1f ATR away from the entry zone — do not chase" % dist_atr)
        rr_check = {"min_rr": plan["min_rr"], "rr1": plan["rr1"], "pass": plan["pass_rr"]}

    def zone_out(z, kind):
        return {"kind": kind, "low": round(z["low"], 6), "high": round(z["high"], 6),
                "touches": z["touches"], "valid": z["high"] >= price if kind in ("resistance", "supply") else z["low"] <= price}

    supports = [zone_out(z, "support") for z in sup_zones]
    resistances = [zone_out(z, "resistance") for z in res_zones]
    fvg_out = [{"dir": f["dir"], "low": round(f["low"], 6), "high": round(f["high"], 6), "bar": f["idx"]} for f in opens[-6:]]
    ob_out = [{"dir": b["dir"], "low": round(b["low"], 6), "high": round(b["high"], 6), "bar": b["idx"]} for b in obs[-4:]]

    result = {
        "symbol": symbol, "timeframe": tf, "style": style,
        "candles": n,
        "last_time": t[-1] if t else None,
        "price": price,
        "trend": trend,
        "structure": struct,
        "indicators": {
            "ema9": round(e9[last], 6) if e9[last] else None,
            "ema20": round(e20[last], 6) if e20[last] else None,
            "ema50": round(e50[last], 6) if e50[last] else None,
            "ema200": round(e200[last], 6) if e200[last] else None,
            "rsi14": round(r, 2) if r is not None else None,
            "macd": round(macd_l[last], 6) if macd_l[last] is not None else None,
            "macd_signal": round(macd_s[last], 6) if macd_s[last] is not None else None,
            "macd_hist": round(macd_h[last], 6) if macd_h[last] is not None else None,
            "atr14": round(A, 6),
            "adx14": round(adxv, 2) if adxv is not None else None,
            "plus_di": round(pdi[last], 2) if pdi[last] is not None else None,
            "minus_di": round(mdi[last], 2) if mdi[last] is not None else None,
            "bb_upper": round(bb_mid[last] + 2 * bb_sd[last], 6) if bb_mid[last] and bb_sd[last] else None,
            "bb_lower": round(bb_mid[last] - 2 * bb_sd[last], 6) if bb_mid[last] and bb_sd[last] else None,
            "stoch_k": round(k_s[last], 2) if k_s[last] is not None else None,
            "stoch_d": round(d_s[last], 2) if d_s[last] is not None else None,
            "vol_last": v[last],
            "vol_avg20": round(vol_avg[last], 2) if vol_avg[last] else None,
            "vol_ratio": round(vratio, 2) if vratio else None,
            "obv_slope20": _slope(obv_s, 20),
        },
        "support_zones": supports,
        "resistance_zones": resistances,
        "fvg": fvg_out,
        "order_blocks": ob_out,
        "score_long": round(long_score, 1),
        "score_short": round(short_score, 1),
        "bias": bias,
        "confidence": round(score, 1),
        "plan": plan,
        "rr_check": rr_check,
        "notes_long": notes_long,
        "notes_short": notes_short,
        "flags": flags,
    }
    try:
        from extras import technical_extras
        result["extra"] = technical_extras(o, h, l, c, v)
    except Exception as e:  # noqa: BLE001
        result["extra"] = {"error": str(e)}
    return result


def _slope(series, n=20, i=None):
    """Simple slope: (last - value n bars ago) / |value n bars ago| in percent."""
    i = len(series) - 1 if i is None else i
    j = max(0, i - n)
    if series[j] == 0:
        return None
    return round((series[i] - series[j]) / abs(series[j]) * 100.0, 2)


# --------------------------------------------------------------------------- #
#  Report
# --------------------------------------------------------------------------- #

def fmt(x, nd=6):
    if x is None:
        return "—"
    s = ("%%.%df" % nd) % x
    return s.rstrip("0").rstrip(".") if "." in s else s


def report_text(r):
    ind = r["indicators"]
    L = []
    L.append("=" * 62)
    L.append("%s  %s   price %s   [%s]" % (r["symbol"], r["timeframe"], fmt(r["price"]), r["style"]))
    L.append("=" * 62)
    L.append("Trend: %s | Structure: %s | ADX %s (+DI %s / -DI %s)" % (
        r["trend"], r["structure"], fmt(ind["adx14"], 1), fmt(ind["plus_di"], 1), fmt(ind["minus_di"], 1)))
    L.append("EMA 9/20/50/200: %s / %s / %s / %s" % (
        fmt(ind["ema9"], 4), fmt(ind["ema20"], 4), fmt(ind["ema50"], 4), fmt(ind["ema200"], 4)))
    L.append("RSI %s | MACD hist %s | Stoch %s/%s | ATR %s | BB %s-%s" % (
        fmt(ind["rsi14"], 1), fmt(ind["macd_hist"], 4), fmt(ind["stoch_k"], 1), fmt(ind["stoch_d"], 1),
        fmt(ind["atr14"], 4), fmt(ind["bb_lower"], 4), fmt(ind["bb_upper"], 4)))
    L.append("Volume: last %s vs avg20 %s (%.2fx)" % (
        fmt(ind["vol_last"], 0), fmt(ind["vol_avg20"], 0), ind["vol_ratio"] or 0))
    L.append("")
    L.append("Support zones   : " + (", ".join("%s-%s (%dt)" % (fmt(z["low"], 4), fmt(z["high"], 4), z["touches"]) for z in r["support_zones"]) or "—"))
    L.append("Resistance zones: " + (", ".join("%s-%s (%dt)" % (fmt(z["low"], 4), fmt(z["high"], 4), z["touches"]) for z in r["resistance_zones"]) or "—"))
    L.append("Open FVG        : " + (", ".join("%s %s-%s" % (f["dir"], fmt(f["low"], 4), fmt(f["high"], 4)) for f in r["fvg"]) or "—"))
    L.append("Order blocks    : " + (", ".join("%s %s-%s" % (b["dir"], fmt(b["low"], 4), fmt(b["high"], 4)) for b in r["order_blocks"]) or "—"))
    ex = r.get("extra") or {}
    if ex and "error" not in ex:
        vp = ex.get("volume_profile") or {}
        fib = ex.get("fib") or {}
        don = ex.get("donchian") or {}
        L.append("VWAP(96) %s (dist %s ATR) | z-score %s | POC %s  VA %s-%s" % (
            fmt(ex.get("vwap96"), 4), fmt(ex.get("dist_vwap_atr"), 2), fmt(ex.get("zscore20"), 2),
            fmt(vp.get("poc"), 4), fmt(vp.get("val"), 4), fmt(vp.get("vah"), 4)))
        fz = fib.get("zone_0382_0618") or [None, None]
        L.append("Fib %s leg %s-%s | 0.382-0.618 zone %s-%s | Donchian20 %s / %s (brk %s)" % (
            fib.get("direction"), fmt(fib.get("swing_low"), 4), fmt(fib.get("swing_high"), 4),
            fmt(fz[0], 4), fmt(fz[1], 4), fmt(don.get("high20"), 4), fmt(don.get("low20"), 4),
            "UP" if don.get("breakout_up") else ("DOWN" if don.get("breakout_down") else "no")))
        div = ex.get("divergence") or []
        L.append("Candles: %s | Divergence: %s" % (", ".join(ex.get("candles") or []) or "—",
                                                   "; ".join(d["type"] for d in div) or "—"))
    L.append("")
    L.append("SCORE  LONG %s / 10   SHORT %s / 10   ->  %s%s" % (
        fmt(r["score_long"], 1), fmt(r["score_short"], 1), r["bias"],
        ("  (confidence %s)" % fmt(r["confidence"], 1)) if r["bias"] != "NEUTRAL" else ""))
    if r["notes_long"]:
        L.append("  LONG reasons : " + "; ".join(r["notes_long"]))
    if r["notes_short"]:
        L.append("  SHORT reasons: " + "; ".join(r["notes_short"]))
    p = r["plan"]
    if p:
        L.append("")
        L.append("PLAN (%s) — %s (price is %s ATR from entry)" % (r["bias"], p["status"], fmt(p["distance_to_entry_atr"], 2)))
        L.append("  Entry zone : %s – %s   (ref %s)" % (fmt(p["entry_low"], 4), fmt(p["entry_high"], 4), fmt(p["entry_ref"], 4)))
        L.append("  Stop loss  : %s   (risk %s)" % (fmt(p["stop"], 4), fmt(p["risk_per_unit"], 4)))
        if p.get("tp"):
            L.append("  Targets    : " + " | ".join("TP%d %s (1:%s)" % (i + 1, fmt(tp, 4), fmt(rr, 2) if rr else "—") for i, (tp, rr) in enumerate(zip(p["tp"], p["rr"]))))
        else:
            L.append("  Targets    : — (blocked by the R:R gate)")
        if p.get("rr_note"):
            L.append("  R:R gate   : " + p["rr_note"])
        elif p.get("pass_rr") is not None:
            L.append("  R:R gate   : %s (min %.1fR)" % ("PASS" if p["pass_rr"] else "FAIL", p.get("min_rr", 0)))
    else:
        L.append("")
        L.append("PLAN: NO TRADE — no edge; wait for price to reach a marked zone with confirmation.")
    if r["flags"]:
        L.append("")
        L.append("Warnings: " + "; ".join(r["flags"]))
    L.append("")
    L.append("Not financial advice. Check news/economic calendar; use a stop always.")
    return "\n".join(L)


# --------------------------------------------------------------------------- #
#  Batch / demo
# --------------------------------------------------------------------------- #

def run_file(path, symbol, tf, style, min_rr=2.0):
    t, o, h, l, c, v = load_any(path)
    sym = symbol or os.path.splitext(os.path.basename(path))[0]
    return analyze(sym, tf, t, o, h, l, c, v, style, min_rr)


def demo_data(n=400):
    random.seed(7)
    price, rows = 100.0, []
    for i in range(n):
        drift = 0.0006 if i < n * 0.65 else -0.0003
        chg = (random.gauss(drift, 0.012))
        op = price
        cl = max(1.0, op * (1 + chg))
        hi = max(op, cl) * (1 + abs(random.gauss(0, 0.004)))
        lo = min(op, cl) * (1 - abs(random.gauss(0, 0.004)))
        vol = random.uniform(500, 1500) * (1.8 if abs(chg) > 0.02 else 1.0)
        rows.append({"time": "2026-01-01 %04d" % i, "open": round(op, 4), "high": round(hi, 4),
                     "low": round(lo, 4), "close": round(cl, 4), "volume": round(vol, 1)})
        price = cl
    return rows_to_ohlcv(rows)


def main():
    ap = argparse.ArgumentParser(description="Scan one OHLCV file (or a folder) and print a signal card.")
    ap.add_argument("file", nargs="?", help="OHLCV csv/json file")
    ap.add_argument("--dir", help="batch mode: folder with csv/json files")
    ap.add_argument("--top", type=int, default=15, help="batch: show top N by confidence")
    ap.add_argument("--symbol", default=None)
    ap.add_argument("--timeframe", default="1h")
    ap.add_argument("--style", choices=["swing", "scalp"], default="swing")
    ap.add_argument("--min-rr", type=float, default=2.0,
                    help="minimum reward:risk for a valid plan (default 2.0; plans below it are POOR R:R)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of the text card")
    ap.add_argument("--out", help="also save the JSON result to this file")
    ap.add_argument("--demo", action="store_true", help="run on synthetic data (self-test)")
    a = ap.parse_args()

    if a.demo:
        t, o, h, l, c, v = demo_data()
        r = analyze("DEMO", a.timeframe, t, o, h, l, c, v, a.style, a.min_rr)
    elif a.dir:
        files = sorted(f for f in os.listdir(a.dir) if f.lower().endswith((".csv", ".json")))
        res = []
        for f in files:
            try:
                r = run_file(os.path.join(a.dir, f), None, a.timeframe, a.style, a.min_rr)
                res.append(r)
            except Exception as e:  # noqa: BLE001
                print("skip %s: %s" % (f, e), file=sys.stderr)
        res.sort(key=lambda x: x["confidence"], reverse=True)
        if a.json:
            print(json.dumps(res[:a.top], indent=1, ensure_ascii=False))
        else:
            print("BATCH SCAN  (%d files, timeframe %s, style %s)" % (len(res), a.timeframe, a.style))
            print("%-16s %-8s %-6s %-5s %-8s %s" % ("SYMBOL", "BIAS", "CONF", "L/S", "TREND", "PLAN"))
            for r in res[:a.top]:
                p = r["plan"]
                plan = ("entry %s-%s SL %s TP1 %s RR %s" % (fmt(p["entry_low"], 4), fmt(p["entry_high"], 4), fmt(p["stop"], 4),
                                                            fmt(p["tp"][0], 4) if p.get("tp") else "-",
                                                            fmt(p.get("rr1"), 2))) if p else "-"
                print("%-16s %-8s %-6s %-5s %-8s %-6s %s" % (r["symbol"][:16], r["bias"], fmt(r["confidence"], 1),
                                                             "%s/%s" % (fmt(r["score_long"], 0), fmt(r["score_short"], 0)),
                                                             r["trend"], (p.get("status") if p else "-"), plan))
        return
    elif a.file:
        r = run_file(a.file, a.symbol, a.timeframe, a.style, a.min_rr)
    else:
        ap.print_help()
        return

    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=1, ensure_ascii=False)
    if a.json:
        print(json.dumps(r, indent=1, ensure_ascii=False))
    else:
        print(report_text(r))


if __name__ == "__main__":
    main()
