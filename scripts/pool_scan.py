#!/usr/bin/env python3
"""
Pooled multi-symbol / multi-timeframe backtest — "how does the whole strategy pool perform?"

Phase 1 (build): scan every CSV in --dir bar by bar, take every firing strategy signal, simulate the trade
(next-open entry, ATR stop, R-multiple target, costs) and save each trade WITH its filter features
(ADX, RSI, EMA200 relation, ATR %, volume ratio, ...).  Phase 2 (analyse): apply any filter combination
to the cached trades instantly — win rate, average R, by timeframe / strategy / side / period.

Usage
  python3 pool_scan.py --dir data --out trades.json            # build the trade pool
  python3 pool_scan.py --trades trades.json --stats             # raw pool stats
  python3 pool_scan.py --trades trades.json --filter '{"adx_min":20,"ema200":true,"allowed":{"1d":["smc_order_block"]}}'
  python3 pool_scan.py --trades trades.json --split-date 2025-07-01 --filter '{...}'   # IS / OOS split

Filter keys: allowed {tf:[names]}, ema200 (bool), adx_min, adx_max, rsi_long [min,max], rsi_short [min,max],
atr_pct [min,max], vol_min, dist_ema20_max, side ("long"|"short"|"both"), years [y0,y1], symbols [..], tfs [..].

Win rate = share of trades with result > 0 (target hit before stop; time-exit counted if in profit).
"""

import argparse
import bisect
import csv
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402
import strategies as st  # noqa: E402


def parse_time(x):
    s = str(x).strip()
    if s.isdigit():
        v = int(s)
        if v > 1e12:
            v //= 1000
        if v > 1e9:
            return datetime.fromtimestamp(v, tz=timezone.utc)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s[:len(fmt) + 4 if "%H" in fmt else len(fmt)], fmt)
        except ValueError:
            continue
    return None


def _build_file(args):
    path, fn, stop_atr, rr, max_bars, fee_bps, slip_bps, warmup, trail_after_r, trail_atr = args
    trades = []
    base = os.path.splitext(fn)[0]
    tf = base.rsplit("_", 1)[-1] if "_" in base else "1h"
    sym = base.rsplit("_", 1)[0] if "_" in base else base
    try:
        t, o, h, l, c, v = scan.load_any(path)
    except Exception:  # noqa: BLE001
        return trades
    if len(c) < 120:
        return trades
    S = st.build_series(o, h, l, c, v)
    n = len(c)
    cost_bps = fee_bps + slip_bps
    for i in range(warmup, n - 2):
        sigs = st.evaluate_all(S, i)
        firing = [x for x in sigs if x["dir"]]
        if not firing:
            continue
        A = S["atr"][i] or 0
        if A <= 0:
            continue
        adx = S["adx"][i]; rsi = S["rsi"][i]; vr = S["vol_ratio"][i]; e200 = S["ema200"][i]
        dist20 = S["dist_ema20_atr"][i]
        dt = parse_time(t[i]) if t else None
        for sg in firing:
            d = sg["dir"]
            j0 = i + 1
            entry = o[j0]
            dist = A * stop_atr
            stop = entry - d * dist
            target = entry + d * dist * rr
            cost_r = (2 * cost_bps / 10000.0) * entry / dist
            exit_i = exit_p = res = why = None
            best = h[j0] if d == 1 else l[j0]
            entry_i = j0
            for j in range(j0 + 1, min(n, j0 + 1 + max_bars)):
                if trail_after_r and trail_atr:
                    if d == 1 and (best - entry) / dist >= trail_after_r:
                        stop = max(stop, entry, best - trail_atr * A)
                    elif d == -1 and (entry - best) / dist >= trail_after_r:
                        stop = min(stop, entry, best + trail_atr * A)
                if d == 1:
                    best = max(best, h[j])
                    if l[j] <= stop:
                        exit_i, exit_p, res, why = j, stop, (stop - entry) / dist - cost_r, "stop"; break
                    if h[j] >= target:
                        exit_i, exit_p, res, why = j, target, rr - cost_r, "target"; break
                else:
                    best = min(best, l[j])
                    if h[j] >= stop:
                        exit_i, exit_p, res, why = j, stop, (entry - stop) / dist - cost_r, "stop"; break
                    if l[j] <= target:
                        exit_i, exit_p, res, why = j, target, rr - cost_r, "target"; break
            if exit_i is None:
                j = min(n - 1, j0 + max_bars)
                exit_i, exit_p = j, c[j]
                res = (exit_p - entry) * d / dist - cost_r
                why = "time"
            trades.append({
                "symbol": sym, "tf": tf, "strategy": sg["name"], "side": "LONG" if d == 1 else "SHORT",
                "time": dt.strftime("%Y-%m-%d") if dt else "", "year": dt.year if dt else 0,
                "entry": round(entry, 6), "stop": round(stop, 6), "target": round(target, 6),
                "exit": round(exit_p, 6), "r": round(res, 3), "why": why, "bars": exit_i - j0,
                "adx": round(adx, 1) if adx is not None else None,
                "rsi": round(rsi, 1) if rsi is not None else None,
                "ema200_up": (c[i] > e200) if e200 is not None else None,
                "atr_pct": round(A / c[i] * 100.0, 2),
                "vol_ratio": round(vr, 2) if vr is not None else None,
                "dist_ema20": round(dist20, 2) if dist20 is not None else None,
            })
    return trades


def build_pool(data_dir, stop_atr=1.5, rr=2.0, max_bars=60, fee_bps=4.0, slip_bps=2.0, warmup=70, verbose=True,
               workers=1, trail_after_r=0.0, trail_atr=0.0):
    files = sorted(f for f in os.listdir(data_dir) if f.lower().endswith(".csv"))
    jobs = [(os.path.join(data_dir, f), f, stop_atr, rr, max_bars, fee_bps, slip_bps, warmup,
             trail_after_r, trail_atr) for f in files]
    trades = []
    if workers and workers > 1 and len(jobs) > 1:
        import multiprocessing as mp
        with mp.Pool(workers) as pool:
            for k, res in enumerate(pool.imap_unordered(_build_file, jobs)):
                trades.extend(res)
                if verbose:
                    print("pool: finished %d/%d files (%d trades)" % (k + 1, len(jobs), len(trades)), flush=True)
    else:
        for j in jobs:
            trades.extend(_build_file(j))
            if verbose:
                print("pool: finished %s (%d trades)" % (j[1], len(trades)), flush=True)
    return trades


def apply_filter(trades, flt):
    flt = flt or {}
    out = []
    allowed = flt.get("allowed")
    for t in trades:
        if "strategy" in flt and t["strategy"] not in flt["strategy"]:
            continue
        if allowed is not None:
            a = allowed.get(t["tf"])
            if a is not None and t["strategy"] not in a:
                continue
        if flt.get("tfs") and t["tf"] not in flt["tfs"]:
            continue
        if flt.get("symbols") and t["symbol"] not in flt["symbols"]:
            continue
        if flt.get("side") and flt["side"] != "both" and t["side"].lower() != flt["side"]:
            continue
        if flt.get("ema200"):
            if t.get("ema200_up") is None:
                continue
            if t["side"] == "LONG" and not t["ema200_up"]:
                continue
            if t["side"] == "SHORT" and t["ema200_up"]:
                continue
        adx = t.get("adx")
        if flt.get("adx_min") is not None and (adx is None or adx < flt["adx_min"]):
            continue
        if flt.get("adx_max") is not None and (adx is None or adx > flt["adx_max"]):
            continue
        rsi = t.get("rsi")
        if t["side"] == "LONG" and flt.get("rsi_long") and (rsi is None or not (flt["rsi_long"][0] <= rsi <= flt["rsi_long"][1])):
            continue
        if t["side"] == "SHORT" and flt.get("rsi_short") and (rsi is None or not (flt["rsi_short"][0] <= rsi <= flt["rsi_short"][1])):
            continue
        ap = t.get("atr_pct")
        if flt.get("atr_pct") and (ap is None or not (flt["atr_pct"][0] <= ap <= flt["atr_pct"][1])):
            continue
        if flt.get("vol_min") is not None and (t.get("vol_ratio") is None or t["vol_ratio"] < flt["vol_min"]):
            continue
        if flt.get("dist_ema20_max") is not None and (t.get("dist_ema20") is None or abs(t["dist_ema20"]) > flt["dist_ema20_max"]):
            continue
        if flt.get("years") and not (flt["years"][0] <= t.get("year", 0) <= flt["years"][1]):
            continue
        out.append(t)
    return out


def summarize(trades):
    n = len(trades)
    if not n:
        return {"trades": 0}
    rs = [t["r"] for t in trades]
    wins = [x for x in rs if x > 0]
    losses = [x for x in rs if x <= 0]
    gp, gl = sum(wins), abs(sum(losses))
    return {"trades": n, "wins": len(wins), "win_rate": round(100.0 * len(wins) / n, 1),
            "avg_r": round(sum(rs) / n, 3), "total_r": round(sum(rs), 1),
            "pf": round(gp / gl, 2) if gl else None,
            "avg_win": round(sum(wins) / len(wins), 2) if wins else 0,
            "avg_loss": round(sum(losses) / len(losses), 2) if losses else 0}


def print_stats(trades, title="POOL STATS"):
    s = summarize(trades)
    print("%s: " % title + ("trades %d | win %.1f%% | avg R %+.3f | total R %+.1f | PF %s" % (
        s["trades"], s["win_rate"], s["avg_r"], s["total_r"], s["pf"]) if s.get("trades") else "no trades"))
    if not s.get("trades"):
        return
    for key in ("tf", "strategy", "side"):
        print("  by %s:" % key)
        groups = {}
        for t in trades:
            groups.setdefault(t[key], []).append(t)
        for k, v in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            ss = summarize(v)
            print("    %-22s trades %5d  win %5.1f%%  avgR %+.3f  totalR %+7.1f" % (
                str(k)[:22], ss["trades"], ss["win_rate"], ss["avg_r"], ss["total_r"]))


def main():
    ap = argparse.ArgumentParser(description="Pooled multi-symbol backtest")
    ap.add_argument("--dir", help="folder with CSV files (build pool)")
    ap.add_argument("--trades", help="cached pool JSON (analyse)")
    ap.add_argument("--out", default="pool_trades.json")
    ap.add_argument("--stop-atr", type=float, default=1.5)
    ap.add_argument("--rr", type=float, default=2.0)
    ap.add_argument("--max-bars", type=int, default=60)
    ap.add_argument("--fee-bps", type=float, default=4.0)
    ap.add_argument("--slip-bps", type=float, default=2.0)
    ap.add_argument("--filter", default="", help="JSON filter (see docstring)")
    ap.add_argument("--split-date", default="", help="ISO date: report in-sample (before) / out-of-sample (after)")
    ap.add_argument("--folds", type=int, default=0, help="chronological k-fold confirmation: print win rate of each fold")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--workers", type=int, default=1, help="parallel worker processes when building the pool")
    ap.add_argument("--trail-after-r", type=float, default=0.0, help="move stop to break-even + trail after this R (0=off)")
    ap.add_argument("--trail-atr", type=float, default=0.0, help="trailing distance in ATR (with --trail-after-r)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if a.dir:
        trades = build_pool(a.dir, a.stop_atr, a.rr, a.max_bars, a.fee_bps, a.slip_bps, workers=a.workers,
                            trail_after_r=a.trail_after_r, trail_atr=a.trail_atr)
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump({"stop_atr": a.stop_atr, "rr": a.rr, "fee_bps": a.fee_bps, "slip_bps": a.slip_bps,
                       "trail_after_r": a.trail_after_r, "trail_atr": a.trail_atr, "trades": trades}, fh)
        print("saved %d trades -> %s" % (len(trades), a.out))
    if a.trades:
        with open(a.trades, encoding="utf-8") as fh:
            d = json.load(fh)
        trades = d.get("trades", d if isinstance(d, list) else [])
        flt = json.loads(a.filter) if a.filter else {}
        sel = apply_filter(trades, flt)
        if a.json:
            print(json.dumps(summarize(sel), indent=1)); return
        if a.folds and a.folds >= 2:
            srt = sorted([t for t in sel if t["time"]], key=lambda t: t["time"])
            n = len(srt)
            print("CONFIRMATION FOLDS (chronological, k=%d):" % a.folds)
            for j in range(a.folds):
                part = srt[j * n // a.folds:(j + 1) * n // a.folds]
                sm = summarize(part)
                print("  fold %d: %s" % (j + 1, ("trades %d | win %.1f%% | avg R %+.3f" % (sm["trades"], sm["win_rate"], sm["avg_r"])) if sm.get("trades") else "no trades"))
            print("  MIN fold win rate: %.1f%%" % min(summarize(srt[j * n // a.folds:(j + 1) * n // a.folds]).get("win_rate", 0) for j in range(a.folds)))
        if a.split_date:
            is_t = [t for t in sel if t["time"] and t["time"] < a.split_date]
            oos_t = [t for t in sel if t["time"] and t["time"] >= a.split_date]
            print_stats(is_t, "IN-SAMPLE  (< %s)" % a.split_date)
            print_stats(oos_t, "OUT-OF-SAMPLE  (>= %s)" % a.split_date)
        else:
            print_stats(sel, "FILTERED" if flt else "RAW")
            if a.stats:
                print_stats(trades, "RAW POOL")


if __name__ == "__main__":
    main()
