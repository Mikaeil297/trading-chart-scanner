#!/usr/bin/env python3
"""
4-agent analysis — four analyst personas analyse the same chart, debate each
other, flag wrong claims, score what survives and hand the user ONE final verdict.

Agents
  1. trend_momentum   — EMA stack, ADX/DI, MACD, RSI, market structure
  2. structure_smc    — order blocks, FVG, liquidity sweeps, S/R zones, BOS/CHoCH
  3. mean_reversion   — RSI extremes, Bollinger/z-score, VWAP distance, Fibonacci
  4. volume_risk      — volume/OBV, volatility, reward:risk feasibility, risk flags

How it works
  round 1  each agent gives an independent verdict (bias, confidence 0-10, plan, claims)
  round 2  cross-examination: every agent can challenge the others (wrong side of the
           trend, chasing, overbought into a long, no volume, bad stop, R:R < 1.5, ...)
  round 3  challenged agents lose confidence (or are disqualified); the judge scores the
           surviving verdicts, picks the best one, and if two strong verdicts conflict the
           result is NEUTRAL (no trade) instead of forcing a trade.

Two ways to use it
  A) Deterministic local agents (no LLM needed):
       python3 agents.py run data.csv --symbol BTCUSDT --timeframe 1h
       python3 agents.py run data.csv --json
  B) LLM sub-agents (e.g. four sub-agents in QwenWork / Claude, each reading the chart):
       python3 agents.py prompts data.csv --symbol BTCUSDT --timeframe 1h --out agent_briefs
       # … the 4 sub-agents write verdict_*.json into agent_briefs/ …
       python3 agents.py vote --dir agent_briefs
       python3 agents.py vote --dir agent_briefs --json
"""

import argparse
import glob
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402
import strategies as st  # noqa: E402
import preset as pst  # noqa: E402

AGENT_META = {
    "trend_momentum": ("Trend & Momentum Analyst",
                       "Reads EMA stack, ADX/DI, MACD, RSI and market structure; wants to trade with the trend."),
    "structure_smc": ("Structure / SMC Analyst",
                      "Reads order blocks, FVG, liquidity sweeps, S/R zones and BOS/CHoCH; trades location."),
    "mean_reversion": ("Mean-Reversion Analyst",
                       "Reads RSI extremes, Bollinger/z-score, VWAP distance and Fibonacci; fades stretched moves."),
    "volume_risk": ("Volume & Risk Analyst",
                    "Reads volume, OBV, volatility and R:R feasibility; checks whether the trade is worth its risk."),
}

VERDICT_SCHEMA = {
    "agent": "one of trend_momentum | structure_smc | mean_reversion | volume_risk",
    "bias": "LONG | SHORT | NEUTRAL",
    "confidence": "number 0-10",
    "plan": {"entry": "number", "stop": "number", "targets": ["number", "number"], "rr": "number"},
    "claims": ["short reason 1", "short reason 2"],
    "warnings": ["risk 1"],
}


# --------------------------------------------------------------------------- #
#  Context
# --------------------------------------------------------------------------- #

def build_ctx(t, o, h, l, c, v, symbol, tf):
    r = scan.analyze(symbol, tf, t, o, h, l, c, v, "swing")
    S = st.build_series(o, h, l, c, v)
    i = len(c) - 1
    ex = r.get("extra") or {}
    A = r["indicators"]["atr14"] or (c[i] * 0.01)
    return {"scan": r, "S": S, "i": i, "price": c[i], "atr": A, "extras": ex, "symbol": symbol, "tf": tf}


def _plan_from_scan(ctx, bias):
    r = ctx["scan"]
    p = r.get("plan")
    if p and p.get("tp") and ((bias == "LONG" and r.get("bias") == "LONG") or (bias == "SHORT" and r.get("bias") == "SHORT")):
        return {"entry": round((p["entry_low"] + p["entry_high"]) / 2, 6), "stop": p["stop"],
                "targets": p["tp"][:2], "rr": p["rr"][0] if p["rr"] else None}
    price, A = ctx["price"], ctx["atr"]
    d = 1 if bias == "LONG" else -1
    stop = price - d * 1.5 * A
    t1 = price + d * 2.0 * 1.5 * A          # 2.0R
    t2 = price + d * 3.2 * 1.5 * A          # 3.2R
    return {"entry": round(price, 6), "stop": round(stop, 6), "targets": [round(t1, 6), round(t2, 6)],
            "rr": 2.0}


# --------------------------------------------------------------------------- #
#  The four analyst personas (deterministic)
# --------------------------------------------------------------------------- #

def agent_trend_momentum(ctx):
    r = ctx["scan"]; ind = r["indicators"]; S = ctx["S"]; i = ctx["i"]
    pts_long = pts_short = 0
    claims_long, claims_short, warn = [], [], []

    e20, e50, e200 = ind["ema20"], ind["ema50"], ind["ema200"]
    if e20 and e50 and e200:
        if e20 > e50 > e200:
            pts_long += 2; claims_long.append("EMA stack 20>50>200 (up)")
        elif e20 < e50 < e200:
            pts_short += 2; claims_short.append("EMA stack 20<50<200 (down)")
    if e200:
        if ctx["price"] > e200:
            pts_long += 1; claims_long.append("price above EMA200")
        else:
            pts_short += 1; claims_short.append("price below EMA200")

    adxv, pdi, mdi = ind["adx14"], ind["plus_di"], ind["minus_di"]
    if adxv is not None and adxv >= 20 and pdi and mdi:
        if pdi > mdi:
            pts_long += 2; claims_long.append("ADX %.1f with +DI>-DI" % adxv)
        else:
            pts_short += 2; claims_short.append("ADX %.1f with -DI>+DI" % adxv)
    elif adxv is not None and adxv < 18:
        warn.append("ADX %.1f: no trend strength" % adxv)

    mh = ind["macd_hist"]
    if mh is not None:
        if mh > 0:
            pts_long += 1; claims_long.append("MACD histogram positive")
        elif mh < 0:
            pts_short += 1; claims_short.append("MACD histogram negative")

    rs = ind["rsi14"]
    if rs is not None:
        if 45 <= rs <= 70:
            pts_long += 1; claims_long.append("RSI %.1f in bullish momentum zone" % rs)
        elif 30 <= rs <= 55:
            pts_short += 1; claims_short.append("RSI %.1f in bearish momentum zone" % rs)
        if rs >= 75:
            warn.append("RSI %.1f overbought" % rs)
        if rs <= 25:
            warn.append("RSI %.1f oversold" % rs)

    struct = r["structure"]
    if struct.startswith("bullish"):
        pts_long += 2; claims_long.append("structure " + struct)
    elif struct.startswith("bearish"):
        pts_short += 2; claims_short.append("structure " + struct)

    diff = pts_long - pts_short
    if diff >= 2:
        bias, conf = "LONG", min(10.0, 3.0 + abs(diff) * 1.1)
        claims = claims_long + claims_short[:1]
    elif diff <= -2:
        bias, conf = "SHORT", min(10.0, 3.0 + abs(diff) * 1.1)
        claims = claims_short + claims_long[:1]
    else:
        bias, conf, claims = "NEUTRAL", 2.0, ["trend signals are mixed"]
    return {"agent": "trend_momentum", "bias": bias, "confidence": round(conf, 1),
            "plan": _plan_from_scan(ctx, bias) if bias != "NEUTRAL" else None,
            "claims": claims, "warnings": warn}


def agent_structure_smc(ctx):
    r = ctx["scan"]; price, A = ctx["price"], ctx["atr"]
    claims, warn = [], []
    long_pts = short_pts = 0

    for ob in r.get("order_blocks", []):
        if ob["low"] - 0.25 * A <= price <= ob["high"] + 0.25 * A:
            if ob["dir"] == "bull":
                long_pts += 3; claims.append("price inside bullish order block %.4g-%.4g" % (ob["low"], ob["high"]))
            else:
                short_pts += 3; claims.append("price inside bearish order block %.4g-%.4g" % (ob["low"], ob["high"]))
    for f in r.get("fvg", []):
        if f["low"] - 0.15 * A <= price <= f["high"] + 0.15 * A:
            if f["dir"] == "bull":
                long_pts += 2; claims.append("price in bullish FVG %.4g-%.4g" % (f["low"], f["high"]))
            else:
                short_pts += 2; claims.append("price in bearish FVG %.4g-%.4g" % (f["low"], f["high"]))
    for z in r.get("support_zones", []):
        if z["low"] - 0.35 * A <= price <= z["high"] + 0.35 * A:
            long_pts += min(3, 1 + z["touches"] // 2)
            claims.append("price at support %.4g-%.4g (%d touches)" % (z["low"], z["high"], z["touches"]))
    for z in r.get("resistance_zones", []):
        if z["low"] - 0.35 * A <= price <= z["high"] + 0.35 * A:
            short_pts += min(3, 1 + z["touches"] // 2)
            claims.append("price at resistance %.4g-%.4g (%d touches)" % (z["low"], z["high"], z["touches"]))

    struct = r["structure"]
    if struct.startswith("bullish"):
        long_pts += 1; claims.append("HH/HL structure")
    elif struct.startswith("bearish"):
        short_pts += 1; claims.append("LH/LL structure")

    # liquidity sweep in the last 2 bars
    if ctx["i"] >= 2:
        h, l, c, o = ctx["S"]["h"], ctx["S"]["l"], ctx["S"]["c"], ctx["S"]["o"]
        sh, sl = ctx["S"]["swings_h"], ctx["S"]["swings_l"]
        ph = [p for idx, p in sh if idx < ctx["i"] - 1][-1] if sh else None
        pl = [p for idx, p in sl if idx < ctx["i"] - 1][-1] if sl else None
        if pl and l[ctx["i"]] < pl and c[ctx["i"]] > pl:
            long_pts += 2; claims.append("liquidity sweep below %.4g reclaimed" % pl)
        if ph and h[ctx["i"]] > ph and c[ctx["i"]] < ph:
            short_pts += 2; claims.append("liquidity sweep above %.4g rejected" % ph)

    diff = long_pts - short_pts
    if diff >= 2:
        bias, conf = "LONG", min(10.0, 3.0 + diff * 0.9)
    elif diff <= -2:
        bias, conf = "SHORT", min(10.0, 3.0 - diff * 0.9)
    else:
        bias, conf, claims = "NEUTRAL", 2.0, ["price is not at a meaningful SMC / S-R zone"]
    if bias == "NEUTRAL":
        warn.append("no location edge: price between zones")
    return {"agent": "structure_smc", "bias": bias, "confidence": round(conf, 1),
            "plan": _plan_from_scan(ctx, bias) if bias != "NEUTRAL" else None,
            "claims": claims[:6], "warnings": warn}


def agent_mean_reversion(ctx):
    r = ctx["scan"]; ind = r["indicators"]; ex = ctx["extras"]
    claims, warn = [], []
    rs = ind["rsi14"]; z = ex.get("zscore20"); dv = ex.get("dist_vwap_atr")
    bbl, bbu = ind["bb_lower"], ind["bb_upper"]
    pts_l = pts_s = 0.0
    if rs is not None:
        if rs <= 30:
            pts_l += 3; claims.append("RSI %.1f oversold" % rs)
        elif rs >= 70:
            pts_s += 3; claims.append("RSI %.1f overbought" % rs)
    if z is not None:
        if z <= -2:
            pts_l += 2; claims.append("z-score %.2f (below lower band)" % z)
        elif z >= 2:
            pts_s += 2; claims.append("z-score %.2f (above upper band)" % z)
    if dv is not None:
        if dv <= -2:
            pts_l += 1.5; claims.append("price %.1f ATR below VWAP" % dv)
        elif dv >= 2:
            pts_s += 1.5; claims.append("price %.1f ATR above VWAP" % dv)
    if bbl and ctx["price"] < bbl:
        pts_l += 1; claims.append("close below lower Bollinger band")
    if bbu and ctx["price"] > bbu:
        pts_s += 1; claims.append("close above upper Bollinger band")
    fib = ex.get("fib") or {}
    fz = fib.get("zone_0382_0618")
    if fz and fz[0] <= ctx["price"] <= fz[1]:
        claims.append("inside 0.382-0.618 Fibonacci zone")

    if pts_l - pts_s >= 2.5:
        bias, conf = "LONG", min(9.0, 2.5 + (pts_l - pts_s))
    elif pts_s - pts_l >= 2.5:
        bias, conf = "SHORT", min(9.0, 2.5 + (pts_s - pts_l))
    else:
        bias, conf, claims = "NEUTRAL", 2.0, ["price is not stretched"]
    return {"agent": "mean_reversion", "bias": bias, "confidence": round(conf, 1),
            "plan": _plan_from_scan(ctx, bias) if bias != "NEUTRAL" else None,
            "claims": claims[:6], "warnings": warn}


def agent_volume_risk(ctx):
    r = ctx["scan"]; ind = r["indicators"]; ex = ctx["extras"]
    price, A = ctx["price"], ctx["atr"]
    claims, warn = [], []
    vr = ind.get("vol_ratio"); obv_slope = ind.get("obv_slope20")
    atr_pct = (A / price * 100.0) if price else 0
    pts_l = pts_s = 0.0
    if vr is not None and vr >= 1.3:
        if obv_slope is not None and obv_slope > 0:
            pts_l += 2; claims.append("volume %.1fx average with rising OBV" % vr)
        elif obv_slope is not None and obv_slope < 0:
            pts_s += 2; claims.append("volume %.1fx average with falling OBV" % vr)
    elif vr is not None and vr < 0.6:
        warn.append("volume %.2fx average: no participation" % vr)
        pts_l = pts_s = 0
    if obv_slope is not None:
        if obv_slope > 2:
            pts_l += 1; claims.append("OBV +%.1f%% over 20 bars" % obv_slope)
        elif obv_slope < -2:
            pts_s += 1; claims.append("OBV %.1f%% over 20 bars" % obv_slope)
    if atr_pct > 6:
        warn.append("very high volatility (ATR %.1f%% of price)" % atr_pct)
    if atr_pct < 0.3:
        warn.append("very low volatility (ATR %.2f%% of price)" % atr_pct)
    # R:R feasibility from the scan plan
    p = ctx["scan"].get("plan")
    if p and p.get("rr") and p["rr"][0] is not None:
        if p["rr"][0] < 1.5:
            warn.append("R:R to first target %.2f < 1.5" % p["rr"][0])
            pts_l = pts_s = 0
        else:
            claims.append("R:R %.2f to TP1 is acceptable" % p["rr"][0])
    if ptr := (p.get("distance_to_entry_atr") if p else None):
        if ptr and ptr > 2:
            warn.append("price %.1f ATR from the entry zone (chase risk)" % ptr)

    if pts_l - pts_s >= 1.5:
        bias, conf = "LONG", min(8.0, 2.5 + (pts_l - pts_s))
    elif pts_s - pts_l >= 1.5:
        bias, conf = "SHORT", min(8.0, 2.5 + (pts_s - pts_l))
    else:
        bias, conf = "NEUTRAL", 2.0
        if not claims:
            claims.append("volume / OBV give no directional edge")
    return {"agent": "volume_risk", "bias": bias, "confidence": round(conf, 1),
            "plan": _plan_from_scan(ctx, bias) if bias != "NEUTRAL" else None,
            "claims": claims[:6], "warnings": warn}


AGENTS = {
    "trend_momentum": agent_trend_momentum,
    "structure_smc": agent_structure_smc,
    "mean_reversion": agent_mean_reversion,
    "volume_risk": agent_volume_risk,
}


# --------------------------------------------------------------------------- #
#  Debate: challenges, penalties, revision
# --------------------------------------------------------------------------- #

def check_plan(plan, bias, price, A=0.0):
    """Return list of problems with a plan dict."""
    issues = []
    if not plan:
        return ["no plan given"]
    entry, stop, tgs = plan.get("entry"), plan.get("stop"), plan.get("targets") or []
    if entry is None or stop is None:
        return ["entry/stop missing"]
    if bias == "LONG" and stop >= entry:
        issues.append("stop is not below entry for a LONG")
    if bias == "SHORT" and stop <= entry:
        issues.append("stop is not above entry for a SHORT")
    if not tgs:
        issues.append("no targets")
    if abs(entry - stop) <= 0:
        issues.append("zero risk distance")
    # R:R quality gate (v4.2): a plan whose first target is below 1.5R is rejected,
    # below 2.0R loses half a point in the judge scoring.
    if abs(entry - stop) > 0 and tgs:
        try:
            first = float(tgs[0])
            d = 1 if bias == "LONG" else -1
            rr = (first - entry) * d / abs(entry - stop)
            if rr <= 0:
                issues.append("target is on the wrong side of the entry")
            elif rr < 1.5:
                issues.append("R:R %.2f below the 1.5R minimum" % rr)
        except Exception:  # noqa: BLE001
            pass
    return issues


def debate(ctx, verdicts):
    """Round 2/3: cross-examine verdicts, apply penalties, return revised list + challenges."""
    r = ctx["scan"]; ind = r["indicators"]; ex = ctx.get("extras") or (r.get("extra") or {}); price = ctx["price"]
    A = ctx["atr"]; e20 = ind.get("ema20"); rsi = ind.get("rsi14"); adx = ind.get("adx14")
    vr = ind.get("vol_ratio")
    dist20 = ex.get("dist_ema20_atr")
    challenges = []
    revised = []
    for v in verdicts:
        pen = 0.0
        my = []
        if v["bias"] != "NEUTRAL":
            # 1) stop on the wrong side / bad plan
            for issue in check_plan(v.get("plan"), v["bias"], price, A):
                pen += 1.5
                my.append({"by": "judge", "issue": issue, "penalty": 1.5})
            # 2) chasing: price far from EMA20 in the trade direction
            if dist20 is not None:
                if v["bias"] == "LONG" and dist20 > 1.8:
                    pen += 1.5; my.append({"by": "trend_momentum", "issue": "chasing: price %.1f ATR above EMA20" % dist20, "penalty": 1.5})
                if v["bias"] == "SHORT" and dist20 < -1.8:
                    pen += 1.5; my.append({"by": "trend_momentum", "issue": "chasing: price %.1f ATR below EMA20" % dist20, "penalty": 1.5})
            # 3) RSI extreme against the trade
            if rsi is not None:
                if v["bias"] == "LONG" and rsi >= 75:
                    pen += 2.0; my.append({"by": "mean_reversion", "issue": "RSI %.1f overbought — buying the top" % rsi, "penalty": 2.0})
                if v["bias"] == "SHORT" and rsi <= 25:
                    pen += 2.0; my.append({"by": "mean_reversion", "issue": "RSI %.1f oversold — selling the bottom" % rsi, "penalty": 2.0})
            # 4) trend agent claims against EMA200
            e200 = ind.get("ema200")
            if v["agent"] == "trend_momentum" and e200:
                if (v["bias"] == "LONG" and price < e200) or (v["bias"] == "SHORT" and price > e200):
                    pen += 1.5; my.append({"by": "structure_smc", "issue": "trend call against EMA200", "penalty": 1.5})
            # 5) weak trend strength → trend claims are discounted
            if v["agent"] == "trend_momentum" and adx is not None and adx < 18:
                pen += 2.0; my.append({"by": "volume_risk", "issue": "ADX %.1f — no trend to follow" % adx, "penalty": 2.0})
            # 6) no volume on a breakout / momentum claim
            if v["agent"] in ("trend_momentum", "volume_risk") and vr is not None and vr < 0.6:
                pen += 1.0; my.append({"by": "volume_risk", "issue": "volume %.2fx average — weak participation" % vr, "penalty": 1.0})
            # 7) mean-reversion against a strong trend
            if v["agent"] == "mean_reversion" and adx is not None and adx >= 30:
                if (v["bias"] == "LONG" and ind.get("ema20") and ind["ema20"] < ind.get("ema50", ind["ema20"])) or \
                   (v["bias"] == "SHORT" and ind.get("ema20") and ind["ema20"] > ind.get("ema50", ind["ema20"])):
                    pen += 1.5; my.append({"by": "trend_momentum", "issue": "counter-trend fading with ADX %.1f" % adx, "penalty": 1.5})
            # 8) structure agent claims a zone that does not contain price
            if v["agent"] == "structure_smc" and v.get("plan"):
                entry = v["plan"].get("entry")
                if entry is not None and abs(entry - price) > 2.5 * A:
                    pen += 1.0; my.append({"by": "volume_risk", "issue": "entry zone %.1f ATR away from price — chase" % (abs(entry - price) / A), "penalty": 1.0})

        conf = max(0.0, v["confidence"] - pen)
        bias = v["bias"]
        if bias != "NEUTRAL" and conf < 3.5:
            bias = "NEUTRAL"
        revised.append(dict(v, confidence_after=round(conf, 1), bias_after=bias,
                            challenges=my, survived=(bias != "NEUTRAL"), penalty=round(pen, 1)))
        for c in my:
            challenges.append(dict(c, agent=v["agent"]))
    return revised, challenges


def _load_weights():
    """Optional per-agent weights produced by feedback.py train (learning loop)."""
    cands = [os.environ.get("AGENT_WEIGHTS"), "agent_weights.json",
             os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent_weights.json")]
    for p in cands:
        if p and os.path.exists(p):
            try:
                with open(p, encoding="utf-8") as fh:
                    d = json.load(fh)
                return {k: float(v.get("weight", 1.0)) for k, v in (d.get("agents") or {}).items()}
            except Exception:  # noqa: BLE001
                pass
    return {}


def judge(ctx, revised):
    """Round 3: score, pick the best verdict, detect unresolved conflicts."""
    weights = _load_weights()
    longs = [v for v in revised if v["bias_after"] == "LONG"]
    shorts = [v for v in revised if v["bias_after"] == "SHORT"]
    neutrals = [v for v in revised if v["bias_after"] == "NEUTRAL"]

    def _rr_bonus(v):
        # reward plans with a clean R:R (>= 2R) and punish thin ones (< 1.5R)
        try:
            p = v.get("plan") or {}
            rr = p.get("rr")
            if rr is None:
                return 0.0
            rr = float(rr)
            if rr >= 2.0:
                return 0.5
            if rr >= 1.5:
                return 0.0
            return -1.0
        except Exception:  # noqa: BLE001
            return 0.0

    def weight(v):
        agree = sum(1 for o in revised if o["bias_after"] == v["bias_after"] and o is not v)
        return v["confidence_after"] * weights.get(v["agent"], 1.0) + 0.5 * agree + _rr_bonus(v)

    cand = sorted(longs + shorts, key=weight, reverse=True)
    price = ctx["price"]
    if not cand:
        return {"bias": "NEUTRAL", "score": 0.0, "winner": None,
                "reason": "no agent survived cross-examination with a directional verdict — NO TRADE",
                "confidence": 0.0}

    top = cand[0]
    wtop = weight(top)
    if len(cand) >= 2 and cand[1]["bias_after"] != top["bias_after"] and weight(cand[1]) >= wtop - 1.5:
        return {"bias": "NEUTRAL", "score": round(wtop, 1), "winner": top["agent"],
                "reason": "strong conflict: %s says %s (%.1f) vs %s says %s (%.1f) — NO TRADE until resolved" % (
                    top["agent"], top["bias_after"], wtop, cand[1]["agent"], cand[1]["bias_after"], weight(cand[1])),
                "confidence": round(wtop, 1)}
    agree_n = sum(1 for o in revised if o["bias_after"] == top["bias_after"])
    return {"bias": top["bias_after"], "score": round(min(10.0, wtop), 1), "winner": top["agent"],
            "agreement": "%d/4 agents agree" % agree_n, "winner_weight": weights.get(top["agent"], 1.0),
            "reason": "best surviving verdict after debate",
            "confidence": round(min(10.0, wtop), 1)}


# --------------------------------------------------------------------------- #
#  Report
# --------------------------------------------------------------------------- #

def run_agents(ctx, preset=None):
    r1 = [fn(ctx) for fn in AGENTS.values()]
    revised, challenges = debate(ctx, r1)
    verdict = judge(ctx, revised)
    if preset:
        verdict, preason = pst.apply_to_verdict(verdict, ctx.get("S"), ctx.get("i", 0), preset)
        if preason:
            verdict["preset_reason"] = preason
    plan = None
    if verdict["bias"] != "NEUTRAL":
        win = next((v for v in revised if v["agent"] == verdict["winner"]), None)
        plan = (win or {}).get("plan")
        if not plan or check_plan(plan, verdict["bias"], ctx["price"], ctx["atr"]):
            plan = _plan_from_scan(ctx, verdict["bias"])
    return {"symbol": ctx["symbol"], "timeframe": ctx["tf"], "price": ctx["price"],
            "atr": ctx["atr"], "round1": r1, "round2": revised, "challenges": challenges,
            "verdict": verdict, "plan": plan}


def report(res):
    L = []
    L.append("=" * 74)
    L.append("4-AGENT DEBATE   %s %s   price %s   ATR %.4g" % (res["symbol"], res["timeframe"], res["price"], res["atr"]))
    L.append("=" * 74)
    L.append("ROUND 1 — independent verdicts")
    for v in res["round1"]:
        L.append("  %-16s %-8s conf %.1f  %s" % (v["agent"], v["bias"], v["confidence"],
                                                  "; ".join(v["claims"][:2]) or "-"))
    L.append("")
    L.append("ROUND 2 — cross-examination")
    if not res["challenges"]:
        L.append("  no challenges raised")
    for c in res["challenges"]:
        L.append("  - [%s] %s  (-%.1f)" % (c["agent"], c["issue"], c["penalty"]))
    L.append("")
    L.append("REVISED VERDICTS")
    for v in res["round2"]:
        L.append("  %-16s %-8s %.1f -> %.1f  (%s)" % (v["agent"], v["bias_after"], v["confidence"],
                                                       v["confidence_after"],
                                                       "survived" if v["survived"] else "dropped out"))
    L.append("")
    vd = res["verdict"]
    L.append("FINAL VERDICT: %s   score %.1f/10   %s" % (vd["bias"], vd.get("score", 0), vd.get("reason", "")))
    if vd.get("winner"):
        L.append("  winner: %s   %s%s" % (vd["winner"], vd.get("agreement", ""),
                                          ("   (trained weight %.2f)" % vd["winner_weight"]) if vd.get("winner_weight", 1.0) != 1.0 else ""))
    p = res.get("plan")
    if p:
        L.append("  PLAN: entry %.6g  stop %.6g  targets %s  R:R %s" % (
            p["entry"], p["stop"], ", ".join("%.6g" % x for x in p["targets"]), p.get("rr")))
    L.append("")
    L.append("Not financial advice — the debate is a structured opinion, not a guarantee. Use a stop.")
    return "\n".join(L)


# --------------------------------------------------------------------------- #
#  LLM sub-agent prompt packs + vote
# --------------------------------------------------------------------------- #

PROMPT_TEMPLATE = """# Agent brief — {agent} ({role})

You are the **{role}** in a 4-agent trading debate about {symbol} on the {tf} timeframe.
{role_desc}

## Input
- Data file: {data}
- Run the scanner first (or read its JSON if present):
  `python3 scripts/scan.py {data} --symbol {symbol} --timeframe {tf} --json > scan.json`
  `python3 scripts/strategies.py {data} --symbol {symbol} --timeframe {tf} --json > strategies.json`
- If you also have a chart image, look at it.

## Your job
Analyse ONLY from your school of thought (do not copy the others), then write `verdict_{agent}.json`
with EXACTLY this schema:

```json
{{
  "agent": "{agent}",
  "bias": "LONG | SHORT | NEUTRAL",
  "confidence": 0-10,
  "plan": {{"entry": 0, "stop": 0, "targets": [0, 0], "rr": 0}},
  "claims": ["reason 1", "reason 2"],
  "warnings": ["risk 1"]
}}
```

Rules:
- No trade without a stop; stop must be on the correct side of the entry; R:R >= 1.5.
- If your school gives no edge → bias NEUTRAL, confidence <= 2.
- Keep claims short, factual, with numbers.
- Do not use the other agents' verdicts in round 1.

When all four files exist, the judge runs:
`python3 scripts/agents.py vote --dir <this folder>`
"""


def write_prompts(data_file, symbol, tf, out_dir, ctx=None):
    os.makedirs(out_dir, exist_ok=True)
    for name, (role, desc) in AGENT_META.items():
        p = PROMPT_TEMPLATE.format(agent=name, role=role, role_desc=desc, symbol=symbol, tf=tf, data=data_file)
        with open(os.path.join(out_dir, "prompt_%s.md" % name), "w", encoding="utf-8") as fh:
            fh.write(p)
    with open(os.path.join(out_dir, "verdict_schema.json"), "w", encoding="utf-8") as fh:
        json.dump(VERDICT_SCHEMA, fh, indent=1)
    # evidence pack for convenience
    if ctx is not None:
        with open(os.path.join(out_dir, "context.json"), "w", encoding="utf-8") as fh:
            json.dump({"symbol": symbol, "timeframe": tf, "scan": ctx["scan"]}, fh, indent=1)
    return out_dir


def _num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def normalise_verdict(v):
    out = {"agent": v.get("agent", "unknown"), "bias": str(v.get("bias", "NEUTRAL")).upper(),
           "confidence": _num(v.get("confidence", 0)), "plan": v.get("plan"),
           "claims": list(v.get("claims") or []), "warnings": list(v.get("warnings") or [])}
    if out["bias"] not in ("LONG", "SHORT", "NEUTRAL"):
        out["bias"] = "NEUTRAL"
    return out


def vote_from_dir(d, ctx, verbose=True, preset=None):
    files = sorted(f for f in glob.glob(os.path.join(d, "verdict_*.json"))
                   if os.path.basename(f) != "verdict_schema.json")
    verdicts = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            verdicts.append(normalise_verdict(json.load(fh)))
    if not verdicts:
        raise SystemExit("no verdict_*.json files in %s" % d)
    revised, challenges = debate(ctx, verdicts)
    verdict = judge(ctx, revised)
    if preset:
        verdict, preason = pst.apply_to_verdict(verdict, ctx.get("S"), ctx.get("i", 0), preset)
        if preason:
            verdict["preset_reason"] = preason
    plan = None
    if verdict["bias"] != "NEUTRAL":
        win = next((v for v in revised if v["agent"] == verdict["winner"]), None)
        plan = (win or {}).get("plan")
        if not plan or check_plan(plan, verdict["bias"], ctx["price"], ctx["atr"]):
            plan = _plan_from_scan(ctx, verdict["bias"])
    return {"symbol": ctx["symbol"], "timeframe": ctx["tf"], "price": ctx["price"], "atr": ctx["atr"],
            "round1": verdicts, "round2": revised, "challenges": challenges, "verdict": verdict, "plan": plan}


# --------------------------------------------------------------------------- #
#  CLI
# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser(description="4-agent trading debate (deterministic or LLM verdicts).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run"); r.add_argument("file"); r.add_argument("--symbol"); r.add_argument("--timeframe", default="1h")
    r.add_argument("--json", action="store_true"); r.add_argument("--preset", help="apply a preset from preset.py (e.g. edge)")
    p = sub.add_parser("prompts"); p.add_argument("file"); p.add_argument("--symbol"); p.add_argument("--timeframe", default="1h")
    p.add_argument("--out", default="agent_briefs")
    v = sub.add_parser("vote"); v.add_argument("--dir", required=True); v.add_argument("file", nargs="?")
    v.add_argument("--symbol"); v.add_argument("--timeframe", default="1h"); v.add_argument("--json", action="store_true")
    v.add_argument("--preset", help="apply a preset from preset.py (e.g. edge)")

    a = ap.parse_args()

    if a.cmd == "prompts":
        sym = a.symbol or os.path.splitext(os.path.basename(a.file))[0]
        t, o, h, l, c, vv = scan.load_any(a.file)
        ctx = build_ctx(t, o, h, l, c, vv, sym, a.timeframe)
        write_prompts(os.path.abspath(a.file), sym, a.timeframe, a.out, ctx)
        print("agent briefs written to %s (prompt_*.md + verdict_schema.json + context.json)" % a.out)
        return

    if a.cmd == "vote":
        if not a.file:
            ctx_file = os.path.join(a.dir, "context.json")
            if not os.path.exists(ctx_file):
                raise SystemExit("pass the data file: agents.py vote --dir DIR data.csv")
            d = json.load(open(ctx_file, encoding="utf-8"))
            ctx = {"scan": d["scan"], "price": d["scan"]["price"], "atr": d["scan"]["indicators"]["atr14"],
                   "symbol": d.get("symbol"), "tf": d.get("timeframe")}
        else:
            sym = a.symbol or os.path.splitext(os.path.basename(a.file))[0]
            t, o, h, l, c, vv = scan.load_any(a.file)
            ctx = build_ctx(t, o, h, l, c, vv, sym, a.timeframe)
        res = vote_from_dir(a.dir, ctx, preset=pst.get_preset(a.preset) if a.preset else None)
        print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else report(res))
        return

    # run
    t, o, h, l, c, vv = scan.load_any(a.file)
    sym = a.symbol or os.path.splitext(os.path.basename(a.file))[0]
    ctx = build_ctx(t, o, h, l, c, vv, sym, a.timeframe)
    res = run_agents(ctx, preset=pst.get_preset(a.preset) if a.preset else None)
    print(json.dumps(res, indent=1, ensure_ascii=False) if a.json else report(res))


if __name__ == "__main__":
    main()
