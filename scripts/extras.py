#!/usr/bin/env python3
"""Extra technical tools used by scan.py / strategies.py (pure standard library)."""

import math

from scan import swings, rsi, sma, stdev, ema


# --------------------------------------------------------------------------- #
#  VWAP
# --------------------------------------------------------------------------- #

def rolling_vwap(h, l, c, v, n=96):
    """VWAP over the last n bars (anchored window)."""
    size = len(c)
    if size == 0:
        return None
    s = max(0, size - n)
    pv = 0.0
    vv = 0.0
    for i in range(s, size):
        tp = (h[i] + l[i] + c[i]) / 3.0
        pv += tp * v[i]
        vv += v[i]
    if vv == 0:
        return (h[-1] + l[-1] + c[-1]) / 3.0
    return pv / vv


def vwap_series(h, l, c, v, n=96):
    """Rolling VWAP for every bar."""
    out = [None] * len(c)
    for i in range(len(c)):
        s = max(0, i - n + 1)
        pv = 0.0
        vv = 0.0
        for j in range(s, i + 1):
            tp = (h[j] + l[j] + c[j]) / 3.0
            pv += tp * v[j]
            vv += v[j]
        out[i] = pv / vv if vv else (h[i] + l[i] + c[i]) / 3.0
    return out


# --------------------------------------------------------------------------- #
#  Volume profile (approximation from candles)
# --------------------------------------------------------------------------- #

def volume_profile(h, l, c, v, bins=30, lookback=200):
    size = len(c)
    if size < 10:
        return None
    s = max(0, size - lookback)
    lo = min(l[s:])
    hi = max(h[s:])
    if hi <= lo:
        return None
    step = (hi - lo) / bins
    vol = [0.0] * bins
    for i in range(s, size):
        b1 = int((l[i] - lo) / step)
        b2 = int((h[i] - lo) / step)
        b1 = max(0, min(bins - 1, b1))
        b2 = max(0, min(bins - 1, b2))
        w = v[i] / (b2 - b1 + 1)
        for b in range(b1, b2 + 1):
            vol[b] += w
    total = sum(vol)
    if total <= 0:
        return None
    poc = max(range(bins), key=lambda i: vol[i])
    lo_i = hi_i = poc
    acc = vol[poc]
    while acc < 0.70 * total:
        cand = []
        if lo_i - 1 >= 0:
            cand.append(lo_i - 1)
        if hi_i + 1 < bins:
            cand.append(hi_i + 1)
        if not cand:
            break
        nxt = max(cand, key=lambda i: vol[i])
        acc += vol[nxt]
        lo_i = min(lo_i, nxt)
        hi_i = max(hi_i, nxt)
    return {
        "poc": round(lo + (poc + 0.5) * step, 6),
        "val": round(lo + lo_i * step, 6),
        "vah": round(lo + (hi_i + 1) * step, 6),
        "bin_low": round(lo, 6),
        "bin_high": round(hi, 6),
    }


# --------------------------------------------------------------------------- #
#  Fibonacci retracement of the last swing leg
# --------------------------------------------------------------------------- #

FIB_RATIOS = (0.236, 0.382, 0.5, 0.618, 0.786)


def fib_levels(h, l, lookback=120):
    size = len(l)
    s = max(0, size - lookback)
    hi_i = max(range(s, size), key=lambda i: h[i])
    lo_i = min(range(s, size), key=lambda i: l[i])
    hi_p, lo_p = h[hi_i], l[lo_i]
    if hi_i > lo_i:
        direction = "up"          # low came first, then high -> retracement down from the high
        levels = {str(r): round(hi_p - (hi_p - lo_p) * r, 6) for r in FIB_RATIOS}
    else:
        direction = "down"        # high came first, then low -> retracement up from the low
        levels = {str(r): round(lo_p + (hi_p - lo_p) * r, 6) for r in FIB_RATIOS}
    return {
        "direction": direction,
        "swing_low": round(lo_p, 6),
        "swing_high": round(hi_p, 6),
        "levels": levels,
        "zone_0382_0618": [min(levels["0.382"], levels["0.618"]), max(levels["0.382"], levels["0.618"])],
    }


# --------------------------------------------------------------------------- #
#  Divergence (price vs RSI)
# --------------------------------------------------------------------------- #

def divergence(h, l, c, k=2, lookback_swings=6):
    r = rsi(c, 14)
    sh, sl = swings(h, l, k)
    out = []
    if len(sh) >= 2:
        (i1, p1), (i2, p2) = sh[-2], sh[-1]
        if p2 > p1 and r[i1] is not None and r[i2] is not None and r[i2] < r[i1] - 2.0:
            out.append({"type": "bearish_divergence", "note": "price higher high, RSI lower high (%.1f -> %.1f)" % (r[i1], r[i2])})
    if len(sl) >= 2:
        (i1, p1), (i2, p2) = sl[-2], sl[-1]
        if p2 < p1 and r[i1] is not None and r[i2] is not None and r[i2] > r[i1] + 2.0:
            out.append({"type": "bullish_divergence", "note": "price lower low, RSI higher low (%.1f -> %.1f)" % (r[i1], r[i2])})
    return out


# --------------------------------------------------------------------------- #
#  Candlestick patterns on the last bar
# --------------------------------------------------------------------------- #

def candle_patterns(o, h, l, c):
    pats = []
    i = len(c) - 1
    if i < 1:
        return pats
    body = abs(c[i] - o[i])
    rng = h[i] - l[i]
    if rng <= 0:
        return pats
    upper = h[i] - max(o[i], c[i])
    lower = min(o[i], c[i]) - l[i]
    if body <= 0.10 * rng:
        pats.append("doji")
    if lower >= 2.0 * body and upper <= body:
        pats.append("hammer")
    if upper >= 2.0 * body and lower <= body:
        pats.append("shooting_star")
    if (lower >= 2.0 * body and upper >= 2.0 * body):
        pats.append("pin_bar")
    if c[i] > o[i] and c[i - 1] < o[i - 1] and c[i] >= o[i - 1] and o[i] <= c[i - 1]:
        pats.append("bullish_engulfing")
    if c[i] < o[i] and c[i - 1] > o[i - 1] and c[i] <= o[i - 1] and o[i] >= c[i - 1]:
        pats.append("bearish_engulfing")
    if h[i] <= h[i - 1] and l[i] >= l[i - 1]:
        pats.append("inside_bar")
    if body >= 0.85 * rng and c[i] > o[i]:
        pats.append("bullish_marubozu")
    if body >= 0.85 * rng and c[i] < o[i]:
        pats.append("bearish_marubozu")
    return pats


# --------------------------------------------------------------------------- #
#  Donchian channel (breakout) and z-score (mean reversion)
# --------------------------------------------------------------------------- #

def donchian(h, l, n=20):
    size = len(h)
    if size < n + 1:
        return None, None
    dh = max(h[size - n - 1:size - 1])   # previous n bars, excluding the last
    dl = min(l[size - n - 1:size - 1])
    return dh, dl


def zscore(c, n=20):
    m = sma(c, n)[-1]
    sd = stdev(c, n, sma(c, n))[-1]
    if m is None or sd in (None, 0):
        return None
    return round((c[-1] - m) / sd, 2)


# --------------------------------------------------------------------------- #
#  Everything at once
# --------------------------------------------------------------------------- #

def technical_extras(o, h, l, c, v):
    A = None
    atr14 = None
    try:
        from scan import atr as _atr
        atr14 = _atr(h, l, c, 14)[-1]
    except Exception:  # noqa: BLE001
        pass
    A = atr14 or ((max(h[-14:]) - min(l[-14:])) / 14.0 or (c[-1] * 0.01))

    vw = rolling_vwap(h, l, c, v, 96)
    dh, dl = donchian(h, l, 20)
    don = {
        "high20": round(dh, 6) if dh is not None else None,
        "low20": round(dl, 6) if dl is not None else None,
        "breakout_up": (dh is not None and c[-1] > dh),
        "breakout_down": (dl is not None and c[-1] < dl),
    }
    z = zscore(c, 20)
    e20 = ema(c, 20)[-1] or c[-1]
    return {
        "vwap96": round(vw, 6) if vw else None,
        "dist_vwap_atr": round((c[-1] - vw) / A, 2) if vw else None,
        "volume_profile": volume_profile(h, l, c, v, 30, 200),
        "fib": fib_levels(h, l, 120),
        "divergence": divergence(h, l, c),
        "candles": candle_patterns(o, h, l, c),
        "donchian": don,
        "zscore20": z,
        "dist_ema20_atr": round((c[-1] - e20) / A, 2),
        "atr14": round(A, 6),
    }
