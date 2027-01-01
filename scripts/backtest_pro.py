#!/usr/bin/env python3
"""
Professional backtest for the trading-chart-scanner skill.

Compared with the quick `backtest.py` this adds:
  - next-bar-open entries (no look-ahead), intrabar stop-first conservative rule
  - spread + commission + slippage (bps per side) applied to every fill
  - fixed-fractional compounding (risk % per trade) → equity curve in % and R
  - full metric set: trades, win rate, avg win/loss R, expectancy, profit factor, total R,
    max drawdown (R and %), Sharpe, Sortino, Calmar, SQN, payoff ratio, exposure,
    average bars in trade, MAE / MFE (how far trades went against / for you in R)
  - walk-forward stability: split the data into N folds and report each fold separately
  - Monte Carlo: resample the trade sequence (with replacement) to get confidence
    intervals for final R / max DD and the probability of breaching a drawdown limit

Usage
  python3 backtest_pro.py data.csv --strategy ema_cross_trend --rr 1.5
  python3 backtest_pro.py data.csv --user strategies/my_pullback_v1.json
  python3 backtest_pro.py data.csv --strategy donchian_breakout --folds 4 --mc 2000
  python3 backtest_pro.py data.csv --strategy ema_cross_trend --json

Notes
  - One position at a time, no pyramiding, fixed risk % per trade.
  - Fees are deducted in R: cost_r = 2 * (fee_bps + slip_bps) * entry / stop_distance (plus spread_bps).
  - It is still a bar-close simulation; for tick precision use real tick data / MT5.
"""

import argparse
import json
import math
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402
import strategies as st  # noqa: E402
import preset as pst  # noqa: E402


def stop_distance(spec, S, i, entry, direction):
    sp = (spec or {}).get("stop") or {"mode": "atr", "mult": 1.5}
    mode = sp.get("mode", "atr")
    a = S["atr"][i] or (entry * 0.01)
    if mode == "atr":
        return a * float(sp.get("mult", 1.5))
    if mode == "percent":
        return entry * float(sp.get("value", 1.0)) / 100.0
    if mode == "swing":
        look = int(sp.get("look", 20))
        lo = min(S["l"][max(0, i - look):i + 1]) if direction == 1 else max(S["h"][max(0, i - look):i + 1])
        return max(abs(entry - lo), a * 0.25)
    return a * 1.5


def target_r(spec, default_rr):
    tg = (spec or {}).get("targets")
    if tg:
        try:
            return float(tg[0].get("r", default_rr))
        except Exception:  # noqa: BLE001
            return default_rr
    return default_rr


def simulate(S, sig_fn, spec, rr=1.5, max_bars=60, fee_bps=4.0, slip_bps=2.0, spread_bps=0.0,
             warmup=60, start=0, end=None, entry_mode="open", limit_bps=10.0, limit_wait=1,
             trail_after_r=0.0, trail_atr=0.0):
    """Run the strategy over bars [start, end). Returns trades.

    entry_mode:
      "open"  — market-ish entry at the NEXT bar open (default, no look-ahead)
      "limit" — passive limit order `limit_bps` better than the signal close, filled only if the
                next `limit_wait` bars trade through that price (skipped otherwise). Better fills
                reduce cost drag on high-frequency timeframes such as 1h.
    """
    o, h, l, c = S["o"], S["h"], S["l"], S["c"]
    n = len(c)
    end = n if end is None else min(end, n)
    cost_bps = fee_bps + slip_bps + spread_bps / 2.0
    trades = []
    i = max(warmup, start, 1)
    while i < end - 2:
        r = sig_fn(S, i)
        d = r["dir"]
        if not d:
            i += 1
            continue
        # entry at the NEXT bar open (no look-ahead) or with a passive limit order
        j0 = i + 1
        if entry_mode == "limit":
            lim = c[i] * (1.0 - d * limit_bps / 10000.0)
            fill = None
            for jj in range(j0, min(end - 1, j0 + int(limit_wait))):
                if (d == 1 and l[jj] <= lim) or (d == -1 and h[jj] >= lim):
                    fill = jj
                    break
            if fill is None:
                i += 1          # limit not filled — no trade
                continue
            j0 = fill
            entry = lim
        else:
            entry = o[j0]
        dist = stop_distance(spec, S, j0, entry, d)
        if dist <= 0:
            i += 1
            continue
        stop = entry - d * dist
        tg = target_r(spec, rr)
        target = entry + d * dist * tg
        cost_r = (2 * cost_bps / 10000.0) * entry / dist
        exit_i, exit_p, result, why, mae, mfe = None, None, None, None, 0.0, 0.0
        atr0 = S["atr"][j0] if S.get("atr") else None
        best = h[j0] if d == 1 else l[j0]     # best price seen so far (entry bar included)
        for j in range(j0 + 1, min(end, j0 + 1 + max_bars)):
            # optional trailing stop: after +trail_after_r move to break-even and trail by trail_atr x ATR
            if trail_after_r and trail_atr and atr0:
                if d == 1 and (best - entry) / dist >= trail_after_r:
                    stop = max(stop, entry, best - trail_atr * atr0)
                elif d == -1 and (entry - best) / dist >= trail_after_r:
                    stop = min(stop, entry, best + trail_atr * atr0)
            # MAE / MFE in R (adverse / favourable excursion)
            if d == 1:
                mae = max(mae, (entry - l[j]) / dist)
                mfe = max(mfe, (h[j] - entry) / dist)
                best = max(best, h[j])
                if l[j] <= stop:
                    exit_i, exit_p, result, why = j, stop, (stop - entry) / dist - cost_r, "stop"
                    break
                if h[j] >= target:
                    exit_i, exit_p, result, why = j, target, tg - cost_r, "target"
                    break
            else:
                mae = max(mae, (h[j] - entry) / dist)
                mfe = max(mfe, (entry - l[j]) / dist)
                best = min(best, l[j])
                if h[j] >= stop:
                    exit_i, exit_p, result, why = j, stop, (entry - stop) / dist - cost_r, "stop"
                    break
                if l[j] <= target:
                    exit_i, exit_p, result, why = j, target, tg - cost_r, "target"
                    break
        if exit_i is None:
            j = min(end - 1, j0 + max_bars)
            exit_i, exit_p = j, c[j]
            result = (exit_p - entry) * d / dist - cost_r
            why = "time"
        trades.append({"side": "LONG" if d == 1 else "SHORT", "entry_bar": j0, "exit_bar": exit_i, "entry_mode": entry_mode,
                       "entry": round(entry, 6), "stop": round(stop, 6), "target": round(target, 6),
                       "exit": round(exit_p, 6), "result": round(result, 3), "reason": why,
                       "mae_r": round(mae, 2), "mfe_r": round(mfe, 2), "bars": exit_i - j0})
        i = exit_i + 1
    return trades


def metrics(trades, start_balance=10000.0, risk_pct=1.0, bars_span=None):
    if not trades:
        return {"trades": 0}
    rs = [t["result"] for t in trades]
    wins = [x for x in rs if x > 0]
    losses = [x for x in rs if x <= 0]
    gp, gl = sum(wins), abs(sum(losses))
    avg = statistics.mean(rs)
    sd = statistics.stdev(rs) if len(rs) > 1 else 0.0
    # compounded equity in %
    eq = start_balance
    peak, mdd_pct, peak_r, mdd_r, cum_r = eq, 0.0, 0.0, 0.0, 0.0
    eq_curve = []
    for x in rs:
        cum_r += x
        eq *= (1 + (risk_pct / 100.0) * x)
        eq_curve.append(round(eq, 2))
        peak = max(peak, eq)
        mdd_pct = max(mdd_pct, 1 - eq / peak)
        peak_r = max(peak_r, cum_r)
        mdd_r = max(mdd_r, peak_r - cum_r)
    total_ret = eq / start_balance - 1
    downside = [x for x in rs if x < 0]
    dsd = statistics.stdev(downside) if len(downside) > 1 else (abs(statistics.mean(downside)) if downside else 0)
    # annualisation is only meaningful when we know the bar span
    sharpe = (avg / sd) if sd else 0.0
    sortino = (avg / dsd) if dsd else 0.0
    calmar = (total_ret / mdd_pct) if mdd_pct else 0.0
    sqn = math.sqrt(len(rs)) * (avg / sd) if sd else 0.0
    avg_bars = statistics.mean(t["bars"] for t in trades)
    exposure = None
    if bars_span:
        exposure = round(sum(t["bars"] for t in trades) / bars_span * 100, 1)
    return {
        "trades": len(rs),
        "win_rate": round(100.0 * len(wins) / len(rs), 1),
        "avg_r": round(avg, 3),
        "avg_win_r": round(statistics.mean(wins), 3) if wins else 0.0,
        "avg_loss_r": round(statistics.mean(losses), 3) if losses else 0.0,
        "payoff": round((statistics.mean(wins) / abs(statistics.mean(losses))), 2) if wins and losses else None,
        "expectancy_r": round(avg, 3),
        "profit_factor": round(gp / gl, 2) if gl else None,
        "total_r": round(sum(rs), 2),
        "total_return_pct": round(total_ret * 100, 2),
        "max_dd_r": round(mdd_r, 2),
        "max_dd_pct": round(mdd_pct * 100, 2),
        "sharpe_per_trade": round(sharpe, 2),
        "sortino_per_trade": round(sortino, 2),
        "calmar": round(calmar, 2),
        "sqn": round(sqn, 2),
        "avg_bars": round(avg_bars, 1),
        "exposure_pct": exposure,
        "avg_mae_r": round(statistics.mean(t["mae_r"] for t in trades), 2),
        "avg_mfe_r": round(statistics.mean(t["mfe_r"] for t in trades), 2),
        "best_r": round(max(rs), 2), "worst_r": round(min(rs), 2),
        "equity_curve": eq_curve[-50:],
    }


def monte_carlo(rs, sims=1000, risk_pct=1.0, dd_limit_pct=20.0, seed=7):
    rnd = random.Random(seed)
    if not rs:
        return {}
    finals, dds, breach = [], [], 0
    for _ in range(sims):
        eq, peak, mdd = 1.0, 1.0, 0.0
        for _ in rs:
            x = rnd.choice(rs)
            eq *= (1 + (risk_pct / 100.0) * x)
            peak = max(peak, eq)
            mdd = max(mdd, 1 - eq / peak)
        finals.append(eq - 1)
        dds.append(mdd * 100)
        if mdd * 100 >= dd_limit_pct:
            breach += 1
    finals.sort(); dds.sort()
    n = len(finals)
    return {
        "sims": sims,
        "median_return_pct": round(finals[n // 2] * 100, 2),
        "p05_return_pct": round(finals[int(n * 0.05)] * 100, 2),
        "p95_return_pct": round(finals[int(n * 0.95)] * 100, 2),
        "median_max_dd_pct": round(dds[n // 2], 2),
        "p95_max_dd_pct": round(dds[int(n * 0.95)], 2),
        "prob_breach_%d_pct_dd" % int(dd_limit_pct): round(100.0 * breach / n, 2),
        "prob_profitable_pct": round(100.0 * sum(1 for f in finals if f > 0) / n, 2),
    }


def main():
    ap = argparse.ArgumentParser(description="Professional backtest with metrics, walk-forward and Monte Carlo.")
    ap.add_argument("file")
    ap.add_argument("--strategy", help="built-in strategy name (strategies.py --list)")
    ap.add_argument("--user", help="user strategy JSON")
    ap.add_argument("--rr", type=float, default=2.0, help="target R multiple (built-ins)")
    ap.add_argument("--max-bars", type=int, default=60)
    ap.add_argument("--fee-bps", type=float, default=4.0)
    ap.add_argument("--slip-bps", type=float, default=2.0)
    ap.add_argument("--spread-bps", type=float, default=0.0)
    ap.add_argument("--risk-pct", type=float, default=1.0)
    ap.add_argument("--balance", type=float, default=10000.0)
    ap.add_argument("--folds", type=int, default=1, help="walk-forward folds (>=2 splits data into consecutive parts)")
    ap.add_argument("--mc", type=int, default=1000, help="Monte Carlo simulations (0 = off)")
    ap.add_argument("--dd-limit", type=float, default=20.0, help="drawdown limit %% for Monte Carlo breach probability")
    ap.add_argument("--entry-mode", choices=["open", "limit"], default="open",
                    help="open = next bar open (default); limit = passive limit order (needs a pullback to fill)")
    ap.add_argument("--limit-bps", type=float, default=10.0, help="limit price improvement in bps (entry_mode=limit)")
    ap.add_argument("--limit-wait", type=int, default=1, help="bars the limit order waits for a fill")
    ap.add_argument("--cost-report", action="store_true", help="also run with zero costs and print the cost drag")
    ap.add_argument("--no-regime-filter", action="store_true", help="ignore the ADX market-regime filter (built-ins)")
    ap.add_argument("--direction-filter", choices=["none", "ema200"], default="none",
                    help="only take LONGs above EMA200 and SHORTs below EMA200")
    ap.add_argument("--preset", help="apply a preset from preset.py (e.g. 'edge': whitelist, EMA200 direction, ADX gate)")
    ap.add_argument("--timeframe", default="", help="timeframe label (used by presets, e.g. 1d / 4h)")
    ap.add_argument("--trail-after-r", type=float, default=0.0,
                    help="after this many R in profit move the stop to break-even and start trailing (0 = off)")
    ap.add_argument("--trail-atr", type=float, default=0.0, help="trailing distance in ATR (used with --trail-after-r)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if not a.strategy and not a.user:
        ap.error("give --strategy <name> or --user <file>")
    t, o, h, l, c, v = scan.load_any(a.file)
    if len(c) < 100:
        raise SystemExit("need at least 100 candles")

    spec, name = None, None
    pre = pst.get_preset(a.preset) if a.preset else None
    tf_label = a.timeframe or ("1d" if pre else "")
    allowed = pst.allowed_for(pre, tf_label) if pre else None
    direction = (pre or {}).get("direction_filter") if pre else (None if a.direction_filter == "none" else a.direction_filter)
    adx_min = (pre or {}).get("adx_min") if pre else None

    if a.user:
        spec = st.load_user_specs(a.user)[0]
        base_fn = lambda S, i: st.eval_user_spec(spec, S, i)  # noqa: E731
        name = spec.get("name")
        strategy_name = None
    else:
        if a.strategy not in st.BUILTINS:
            raise SystemExit("unknown strategy %r (see strategies.py --list)" % a.strategy)
        if allowed is not None and a.strategy not in allowed:
            raise SystemExit("strategy %s is not whitelisted by preset %s for %s (allowed: %s)" % (
                a.strategy, pre["name"], tf_label, ", ".join(allowed) or "none"))
        base_fn = st.BUILTINS[a.strategy][1]
        name = a.strategy
        strategy_name = a.strategy

    def sig_fn(S, i, _base=base_fn, _name=strategy_name):
        if adx_min is not None and S["adx"][i] is not None and S["adx"][i] < adx_min:
            return {"dir": 0, "strength": 0, "reason": "ADX below preset minimum"}
        if _name and not a.no_regime_filter and not st.regime_ok(S, i, _name):
            return {"dir": 0, "strength": 0, "reason": "regime mismatch"}
        r = _base(S, i)
        d = r["dir"]
        if d and direction == "ema200":
            e200 = S["ema200"][i] if S.get("ema200") else None
            close = S["c"][i]
            if e200 is not None and ((d == 1 and close < e200) or (d == -1 and close > e200)):
                return {"dir": 0, "strength": 0, "reason": "direction filter (EMA200)"}
        return r

    S = st.build_series(o, h, l, c, v)
    n = len(c)
    kw = dict(rr=a.rr, max_bars=a.max_bars, fee_bps=a.fee_bps, slip_bps=a.slip_bps, spread_bps=a.spread_bps,
              entry_mode=a.entry_mode, limit_bps=a.limit_bps, limit_wait=a.limit_wait,
              trail_after_r=a.trail_after_r, trail_atr=a.trail_atr)

    trades = simulate(S, sig_fn, spec, **kw)
    stt = metrics(trades, a.balance, a.risk_pct, bars_span=n)
    out = {"strategy": name, "file": os.path.basename(a.file), "candles": n,
        "preset": pre["name"] if pre else None, "timeframe": tf_label or None,
        "costs": {"fee_bps": a.fee_bps, "slip_bps": a.slip_bps, "spread_bps": a.spread_bps,
                  "entry_mode": a.entry_mode, "trail_after_r": a.trail_after_r, "trail_atr": a.trail_atr},
        "stats": stt, "trades": trades}

    if a.cost_report:
        tr0 = simulate(S, sig_fn, spec, **dict(kw, fee_bps=0.0, slip_bps=0.0, spread_bps=0.0))
        m0 = metrics(tr0, a.balance, a.risk_pct, bars_span=n)
        out["cost_report"] = {"zero_cost": m0, "with_cost": stt}
        out["cost_drag_r_per_trade"] = (round(stt.get("avg_r", 0) - m0.get("avg_r", 0), 3)
                                        if stt.get("trades") and m0.get("trades") else None)

    if a.folds and a.folds >= 2:
        size = n // a.folds
        folds = []
        for k in range(a.folds):
            s0 = 0 if k == 0 else k * size
            e0 = n if k == a.folds - 1 else (k + 1) * size
            tr = simulate(S, sig_fn, spec, start=s0, end=e0, **kw)
            folds.append({"fold": k + 1, "bars": "%d-%d" % (s0, e0), "stats": metrics(tr, a.balance, a.risk_pct)})
        out["folds"] = folds

    if a.mc and stt.get("trades"):
        out["monte_carlo"] = monte_carlo([x["result"] for x in trades], a.mc, a.risk_pct, a.dd_limit)

    if a.json:
        print(json.dumps(out, indent=1, ensure_ascii=False))
        return

    print("PRO BACKTEST  %s  file=%s  candles=%d  costs: fee %.1fbps + slip %.1fbps + spread %.1fbps (per side)%s%s" % (
        name, os.path.basename(a.file), n, a.fee_bps, a.slip_bps, a.spread_bps,
        ("  preset=%s (%s)" % (pre["name"], tf_label)) if pre else "",
        ("  trail>=%.1fR x%.1fATR" % (a.trail_after_r, a.trail_atr)) if a.trail_after_r and a.trail_atr else ""))
    if not stt.get("trades"):
        print("No trades generated."); return
    s = stt
    print("  trades %d | win %.1f%% | avg R %+.3f | PF %s | payoff %s | total R %+.2f | return %+.2f%%" % (
        s["trades"], s["win_rate"], s["avg_r"], s["profit_factor"], s["payoff"], s["total_r"], s["total_return_pct"]))
    print("  maxDD %.2fR / %.2f%% | Sharpe/tr %.2f | Sortino/tr %.2f | Calmar %.2f | SQN %.2f | exposure %s%% | avg bars %.1f" % (
        s["max_dd_r"], s["max_dd_pct"], s["sharpe_per_trade"], s["sortino_per_trade"], s["calmar"], s["sqn"],
        s["exposure_pct"], s["avg_bars"]))
    print("  avg win %.2fR / avg loss %.2fR | MAE %.2fR | MFE %.2fR | best %.2fR / worst %.2fR" % (
        s["avg_win_r"], s["avg_loss_r"], s["avg_mae_r"], s["avg_mfe_r"], s["best_r"], s["worst_r"]))
    if "cost_report" in out:
        m0 = out["cost_report"]["zero_cost"]; m1 = stt
        print("\n  COST REPORT (same trades, costs vs no costs)")
        print("   without costs: trades %d | avg R %+.3f | total R %+.2f | PF %s" % (
            m0.get("trades", 0), m0.get("avg_r", 0) or 0, m0.get("total_r", 0) or 0, m0.get("profit_factor")))
        print("   with costs   : trades %d | avg R %+.3f | total R %+.2f | PF %s" % (
            m1["trades"], m1["avg_r"], m1["total_r"], m1["profit_factor"]))
        print("   cost drag    : %+.3f R per trade  (total %+.2f R)  — %s" % (
            out["cost_drag_r_per_trade"] or 0,
            (m1["total_r"] - (m0.get("total_r") or 0)),
            "costs eat most of the edge — use limit entries / lower fees / higher timeframe" if abs(out["cost_drag_r_per_trade"] or 0) > 0.2 else "costs are moderate"))
    if "folds" in out:
        print("\n  WALK-FORWARD STABILITY (each fold is an independent out-of-sample slice)")
        for f in out["folds"]:
            fs = f["stats"]
            if fs.get("trades"):
                print("   fold %d [%s]: trades %2d | win %.0f%% | avgR %+.2f | PF %s | totalR %+.2f | maxDD %.2fR" % (
                    f["fold"], f["bars"], fs["trades"], fs["win_rate"], fs["avg_r"], fs["profit_factor"],
                    fs["total_r"], fs["max_dd_r"]))
            else:
                print("   fold %d [%s]: no trades" % (f["fold"], f["bars"]))
    if "monte_carlo" in out:
        mc = out["monte_carlo"]
        print("\n  MONTE CARLO (%d sims, risk %.2f%%/trade, DD limit %.0f%%)" % (mc["sims"], a.risk_pct, a.dd_limit))
        print("   median return %+.2f%% (5th %+.2f%% .. 95th %+.2f%%) | P(profit) %.1f%%" % (
            mc["median_return_pct"], mc["p05_return_pct"], mc["p95_return_pct"], mc["prob_profitable_pct"]))
        print("   median maxDD %.2f%% (95th %.2f%%) | P(DD >= %.0f%%) = %.2f%%" % (
            mc["median_max_dd_pct"], mc["p95_max_dd_pct"], a.dd_limit, mc["prob_breach_%d_pct_dd" % int(a.dd_limit)]))
    print("\nSimple bar-close simulation with costs and stop-first rule. Past results do not guarantee future returns.")


if __name__ == "__main__":
    main()
