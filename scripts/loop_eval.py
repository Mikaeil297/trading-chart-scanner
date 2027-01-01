#!/usr/bin/env python3
"""
Multi-layer evaluation for the optimisation loop (stop-condition checker).

Reads a trade pool built by `pool_scan.py` (with stop_atr / fee_bps / slip_bps / rr metadata),
applies a filter (same syntax as pool_scan --filter) and reports every layer required by the loop:

  overall   : trades, win rate, mean R, median R, profit factor, max drawdown (R), longest losing streak,
              Sharpe / Sortino (per trade), avg win / avg loss, total R
  5 folds   : chronological walk-forward folds of the in-sample set (win rate, mean R, n each; a fold with
              fewer than --min-fold-n trades is INVALID)
  locked OOS: symbols/time frame that were locked BEFORE the search (loop_oos_lock.json)
  costs     : 1x, 2x, 3x fee+slippage — each trade's cost in R is recomputed from entry/stop and bps
  leave-top-2-out : drop the two symbols that contribute the most trades
  concentration   : share of trades per symbol and per strategy (warning when top-2 symbols > 50 %)

Stop conditions (both must also hold in the cost-2x and leave-top-2-out checks):

  A  win rate >= 70 % in every valid fold, OOS, 2x cost and leave-top-2-out, mean R > 0, folds n >= 200
  B  RR >= 2, mean R >= 1.0 in every valid fold, OOS, 2x cost and leave-top-2-out, folds n >= 200

Usage
  python3 loop_eval.py --trades pool.json --filter '{"ema200":true,"adx_min":30,"allowed":{"1d":["fib_pullback"],"4h":["rsi_divergence"]}}'
  python3 loop_eval.py --trades pool.json --filter '{...}' --lock loop_oos_lock.json --out eval.json --label iter3
"""

import argparse
import json
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool_scan as ps  # noqa: E402

DEFAULT_LOCK = {"oos_symbols": ["AVAXUSDT", "LINKUSDT", "DOGEUSDT"],
                "note": "held-out symbols locked before the v4.6 loop; never used for filter/parameter selection"}


def cost_per_trade(t, fee_bps, slip_bps):
    """Cost of one trade in R, recomputed from entry/stop distance and bps per side."""
    try:
        dist = abs(float(t["entry"]) - float(t["stop"]))
        if dist <= 0:
            return 0.0
        return (2.0 * (fee_bps + slip_bps) / 10000.0) * float(t["entry"]) / dist
    except Exception:  # noqa: BLE001
        return 0.0


def attach_costs(trades, fee_bps, slip_bps):
    out = []
    for t in trades:
        d = dict(t)
        d["_cost_r"] = cost_per_trade(t, fee_bps, slip_bps)
        d["_gross_r"] = float(t["r"]) + d["_cost_r"]
        out.append(d)
    return out


def scaled(trades, mult):
    """Trades with net R at mult x costs (mult=1 -> original net)."""
    return [dict(t, r=t["_gross_r"] - mult * t["_cost_r"]) for t in trades]


SCRATCH_EPS = 0.10   # |R| <= 0.10 counts as scratch (break-even / cost-only exits)


def metrics(trades, scratch_eps=SCRATCH_EPS):
    n = len(trades)
    if n == 0:
        return {"trades": 0, "win_rate": None, "loss_rate": None, "scratch_rate": None, "wins": 0, "losses": 0,
                "scratch": 0, "mean_r": None, "median_r": None, "pf": None, "max_dd_r": None,
                "max_loss_streak": None, "sharpe": None, "sortino": None, "total_r": None}
    rs = [float(t["r"]) for t in trades]
    wins = [x for x in rs if x > scratch_eps]
    losses = [x for x in rs if x < -scratch_eps]
    scratch = [x for x in rs if -scratch_eps <= x <= scratch_eps]
    gp, gl = sum(wins), abs(sum(losses))
    eq = peak = mdd = 0.0
    for x in rs:
        eq += x; peak = max(peak, eq); mdd = max(mdd, peak - eq)
    streak = worst = 0
    for x in rs:
        if x <= 0:
            streak += 1; worst = max(worst, streak)
        else:
            streak = 0
    mean = statistics.mean(rs)
    sd = statistics.stdev(rs) if n > 1 else 0.0
    dsd = statistics.stdev([x for x in rs if x < 0]) if len([x for x in rs if x < 0]) > 1 else 0.0
    return {
        "trades": n, "win_rate": round(100.0 * len(wins) / n, 2),
        "loss_rate": round(100.0 * len(losses) / n, 2), "scratch_rate": round(100.0 * len(scratch) / n, 2),
        "wins": len(wins), "losses": len(losses), "scratch": len(scratch),
        "mean_r": round(mean, 4),
        "median_r": round(statistics.median(rs), 4), "pf": round(gp / gl, 3) if gl else None,
        "max_dd_r": round(mdd, 2), "max_loss_streak": worst,
        "sharpe": round(mean / sd, 3) if sd else None,
        "sortino": round(mean / dsd, 3) if dsd else None,
        "avg_win": round(statistics.mean(wins), 3) if wins else 0.0,
        "avg_loss": round(statistics.mean(losses), 3) if losses else 0.0,
        "total_r": round(sum(rs), 1),
    }


def folds_eval(trades, k=5, min_n=200):
    srt = sorted(trades, key=lambda t: (t.get("time") or "", t.get("symbol") or ""))
    n = len(srt)
    out = []
    for j in range(k):
        part = srt[j * n // k:(j + 1) * n // k]
        m = metrics(part)
        m["fold"] = j + 1
        m["valid"] = m["trades"] >= min_n
        out.append(m)
    return out


def concentration(trades):
    by_sym = {}
    by_strat = {}
    for t in trades:
        by_sym[t["symbol"]] = by_sym.get(t["symbol"], 0) + 1
        by_strat[t["strategy"]] = by_strat.get(t["strategy"], 0) + 1
    n = len(trades) or 1
    sym_share = {k: round(100.0 * v / n, 2) for k, v in sorted(by_sym.items(), key=lambda kv: -kv[1])}
    strat_share = {k: round(100.0 * v / n, 2) for k, v in sorted(by_strat.items(), key=lambda kv: -kv[1])}
    top2 = sum(list(sym_share.values())[:2])
    return {"symbols": sym_share, "strategies": strat_share, "top2_symbol_share_pct": round(top2, 2),
            "top2_warning": top2 > 50.0}


def checks(sel, lock, rr_target, folds, min_n=200):
    """Evaluate stop condition A and B on the selection (costs already 1x in t['r'])."""
    is_t = [t for t in sel if t["symbol"] not in set(lock["oos_symbols"])]
    oos_t = [t for t in sel if t["symbol"] in set(lock["oos_symbols"])]
    f_is = folds_eval(is_t, 5, min_n)
    oos_m = metrics(scaled(oos_t, 1))
    c1 = metrics(scaled(sel, 1))
    c2 = metrics(scaled(sel, 2))
    c3 = metrics(scaled(sel, 3))
    # leave-top-2-out
    sym_counts = {}
    for t in sel:
        sym_counts[t["symbol"]] = sym_counts.get(t["symbol"], 0) + 1
    top2 = sorted(sym_counts, key=lambda k: -sym_counts[k])[:2]
    lto = [t for t in sel if t["symbol"] not in top2]
    lto1 = metrics(scaled(lto, 1))
    lto2 = metrics(scaled(lto, 2))

    def min_fold(key):
        vals = [f[key] for f in f_is if f["valid"] and f[key] is not None]
        return min(vals) if len(vals) == len(f_is) and vals else None

    all_valid = all(f["valid"] for f in f_is)
    mf_win = min_fold("win_rate")
    mf_mean = min_fold("mean_r")

    A = bool(all_valid and mf_win is not None and mf_win >= 70.0 and oos_m["win_rate"] is not None
             and oos_m["win_rate"] >= 70.0 and c2["win_rate"] is not None and c2["win_rate"] >= 70.0
             and lto2["win_rate"] is not None and lto2["win_rate"] >= 70.0 and c1["mean_r"] is not None
             and c1["mean_r"] > 0)
    B = bool(rr_target >= 2.0 and all_valid and mf_mean is not None and mf_mean >= 1.0
             and oos_m["mean_r"] is not None and oos_m["mean_r"] >= 1.0
             and c2["mean_r"] is not None and c2["mean_r"] >= 1.0
             and lto2["mean_r"] is not None and lto2["mean_r"] >= 1.0)
    return {
        "overall_1x": c1, "overall_2x": c2, "overall_3x": c3,
        "folds_is": f_is, "folds_all_valid": all_valid, "min_fold_win_rate": mf_win, "min_fold_mean_r": mf_mean,
        "oos": oos_m, "oos_trades": len(oos_t), "is_trades": len(is_t),
        "leave_top2_symbols": top2, "leave_top2_out_1x": lto1, "leave_top2_out_2x": lto2,
        "condition_A": A, "condition_B": B,
    }


def main():
    ap = argparse.ArgumentParser(description="Multi-layer loop evaluation + stop-condition checker")
    ap.add_argument("--trades", required=True)
    ap.add_argument("--filter", default="{}")
    ap.add_argument("--lock", default="", help="OOS lock JSON (default: built-in AVAXUSDT, LINKUSDT, DOGEUSDT)")
    ap.add_argument("--label", default="eval")
    ap.add_argument("--out", default="")
    ap.add_argument("--min-fold-n", type=int, default=200)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    lock = DEFAULT_LOCK
    if a.lock and os.path.exists(a.lock):
        with open(a.lock, encoding="utf-8") as fh:
            lock = json.load(fh)

    with open(a.trades, encoding="utf-8") as fh:
        d = json.load(fh)
    trades = d["trades"]
    fee = d.get("fee_bps", 4.0); slip = d.get("slip_bps", 2.0); rr_target = float(d.get("rr", 2.0))
    pool = attach_costs(trades, fee, slip)
    flt = json.loads(a.filter) if a.filter else {}
    sel = ps.apply_filter(pool, flt)
    res = checks(sel, lock, rr_target, None, a.min_fold_n)
    res.update({"label": a.label, "filter": flt, "pool": os.path.basename(a.trades),
                "rr_target": rr_target, "costs": {"fee_bps": fee, "slip_bps": slip},
                "concentration": concentration(sel)})

    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1)

    if a.json:
        print(json.dumps(res, indent=1)); return

    def line(name, m):
        if not m or not m.get("trades"):
            print("  %-22s no trades" % name); return
        print("  %-22s n=%5d win=%5.2f%% loss=%5.2f%% scratch=%5.2f%% | meanR=%+.4f medR=%+.4f PF=%s MaxDD=%.1fR streak=%d Sharpe=%s Sortino=%s totalR=%+.1f" % (
            name, m["trades"], m["win_rate"], m["loss_rate"], m["scratch_rate"], m["mean_r"], m["median_r"],
            m["pf"], m["max_dd_r"], m["max_loss_streak"], m["sharpe"], m["sortino"], m["total_r"]))

    print("=== %s  (pool=%s rr=%.1f costs=%.1f+%.1fbps) ===" % (a.label, os.path.basename(a.trades), rr_target, fee, slip))
    print("filter:", json.dumps(flt))
    print("OVERALL (1x costs):"); line("all", res["overall_1x"])
    print("COST 2x:"); line("2x", res["overall_2x"])
    print("COST 3x:"); line("3x", res["overall_3x"])
    print("FOLDS (in-sample, chronological):")
    for f in res["folds_is"]:
        print("  fold %d %s n=%5d win=%s%% loss=%s%% scratch=%s%% meanR=%s" % (
            f["fold"], "" if f["valid"] else "[INVALID n<%d]" % a.min_fold_n, f["trades"],
            f["win_rate"], f["loss_rate"], f["scratch_rate"], f["mean_r"]))
    print("  min fold win=%s  min fold meanR=%s  all_valid=%s" % (
        res["min_fold_win_rate"], res["min_fold_mean_r"], res["folds_all_valid"]))
    print("OOS (locked symbols %s):" % ",".join(lock.get("oos_symbols", []))); line("oos", res["oos"])
    print("LEAVE-TOP-2-OUT (drop %s):" % ",".join(res["leave_top2_symbols"]))
    line("lto 1x", res["leave_top2_out_1x"]); line("lto 2x", res["leave_top2_out_2x"])
    c = res["concentration"]
    print("CONCENTRATION: top2 symbol share %.1f%% %s | symbols=%s" % (
        c["top2_symbol_share_pct"], "WARNING >50%" if c["top2_warning"] else "ok", c["symbols"]))
    print("CONDITION A (win>=70%%): %s | CONDITION B (RR>=2, meanR>=1): %s" % (res["condition_A"], res["condition_B"]))


if __name__ == "__main__":
    main()
