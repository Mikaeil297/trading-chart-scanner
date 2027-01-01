#!/usr/bin/env python3
"""
Monte-Carlo account simulation — "if 5,000 traders took N trades from this pool, what happens?"

Reads the trade results (R multiples) either from a journal CSV (`result_r` column) or from a
`backtest_pro.py --json` file (`trades[].result`), then simulates many accounts by sampling
trades with replacement and compounding at `--risk` % per trade.

Outputs
  <prefix>_mc_results.csv          one row per trades-per-account scenario
  <prefix>_equity_curve.png        sample account equity curves (needs matplotlib)
  <prefix>_equity_hist.png         final-equity distribution (needs matplotlib)
  <prefix>_report.html             compact HTML summary (always written)

Usage
  python3 mc_accounts.py --journal trades.csv --accounts 5000 --start 1000 --risk 1 --trades 50,200
  python3 mc_accounts.py --trades-json bt.json --accounts 5000 --prefix stress --title "Edge preset 1d"
  python3 mc_accounts.py --journal trades.csv --accounts 5000 --out-dir ./mc
"""

import argparse
import csv
import json
import math
import os
import random
import statistics


def load_results(a):
    rs = []
    if a.journal:
        with open(a.journal, newline="", encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                try:
                    rs.append(float(row.get("result_r")))
                except (TypeError, ValueError):
                    pass
    if a.trades_json:
        with open(a.trades_json, encoding="utf-8") as fh:
            d = json.load(fh)
        for t in d.get("trades", []):
            v = t.get("result", t.get("result_r"))
            if v is not None:
                rs.append(float(v))
    return rs


def simulate_accounts(pool, n_trades, accounts, start, risk_pct, seed):
    rnd = random.Random(seed)
    finals, dds, streaks, wins, losses = [], [], [], [], []
    curves = []
    for k in range(accounts):
        eq = start
        peak = eq
        mdd = 0.0
        streak = worst = 0
        w = l = 0
        curve = [eq] if k < 60 else None
        for _ in range(int(n_trades)):
            r = pool[rnd.randrange(len(pool))]
            eq *= (1.0 + risk_pct / 100.0 * r)
            if r > 0:
                w += 1; streak = 0
            else:
                l += 1; streak += 1; worst = max(worst, streak)
            peak = max(peak, eq)
            mdd = max(mdd, 1.0 - eq / peak)
            if curve is not None:
                curve.append(round(eq, 2))
        finals.append(eq); dds.append(mdd * 100.0); streaks.append(worst)
        wins.append(w); losses.append(l)
        if curve is not None:
            curves.append(curve)
    finals.sort(); dds.sort()

    def pct(xs, p):
        if not xs:
            return 0.0
        k = (len(xs) - 1) * p / 100.0
        f = int(math.floor(k)); c = min(len(xs) - 1, f + 1)
        return xs[f] + (xs[c] - xs[f]) * (k - f)

    n = len(finals)
    return {
        "trades_per_account": int(n_trades), "n": accounts,
        "median_final": round(pct(finals, 50), 2), "mean_final": round(sum(finals) / n, 2),
        "p05": round(pct(finals, 5), 2), "p25": round(pct(finals, 25), 2),
        "p75": round(pct(finals, 75), 2), "p95": round(pct(finals, 95), 2),
        "best": round(finals[-1], 2), "worst": round(finals[0], 2),
        "pct_profit": round(100.0 * sum(1 for x in finals if x > start) / n, 1),
        "pct_loss": round(100.0 * sum(1 for x in finals if x < start) / n, 1),
        "pct_flat": round(100.0 * sum(1 for x in finals if abs(x - start) < 0.01) / n, 1),
        "pct_dd10": round(100.0 * sum(1 for d in dds if d >= 10) / n, 1),
        "pct_dd20": round(100.0 * sum(1 for d in dds if d >= 20) / n, 1),
        "pct_dd50": round(100.0 * sum(1 for d in dds if d >= 50) / n, 1),
        "median_dd": round(pct(dds, 50), 1), "p95_dd": round(pct(dds, 95), 1),
        "avg_maxstreak": round(sum(streaks) / n, 1),
        "pct_double": round(100.0 * sum(1 for x in finals if x >= 2 * start) / n, 1),
        "pct_half": round(100.0 * sum(1 for x in finals if x <= 0.5 * start) / n, 1),
        "_finals": finals, "_curves": curves,
    }


def write_charts(rows, start, out_dir, prefix):
    """Histogram + sample equity curves (optional: requires matplotlib)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:  # noqa: BLE001
        return []
    made = []
    # histogram for the largest scenario
    r = max(rows, key=lambda x: x["trades_per_account"])
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=110)
    ax.hist(r["_finals"], bins=40, color="#38bdf8", edgecolor="#0b1220")
    ax.axvline(start, color="#94a3b8", ls="--", lw=1, label="start %.0f" % start)
    ax.axvline(r["median_final"], color="#22c55e", lw=1.5, label="median %.0f" % r["median_final"])
    ax.set_title("Final equity after %d trades (%d accounts)" % (r["trades_per_account"], r["n"]))
    ax.set_xlabel("final equity"); ax.set_ylabel("accounts")
    ax.set_facecolor("#111c33"); fig.patch.set_facecolor("#0b1220")
    ax.tick_params(colors="#94a3b8"); ax.yaxis.label.set_color("#94a3b8"); ax.xaxis.label.set_color("#94a3b8")
    ax.title.set_color("#e2e8f0")
    ax.legend(facecolor="#111c33", labelcolor="#e2e8f0", edgecolor="#334155")
    p = os.path.join(out_dir, prefix + "_equity_hist.png")
    fig.tight_layout(); fig.savefig(p, facecolor=fig.get_facecolor()); plt.close(fig)
    made.append(p)
    # sample curves
    for rr in rows:
        if rr["_curves"]:
            fig, ax = plt.subplots(figsize=(8, 4.5), dpi=110)
            for c in rr["_curves"][:40]:
                ax.plot(c, lw=0.8, alpha=0.5, color="#38bdf8")
            ax.axhline(start, color="#94a3b8", ls="--", lw=1)
            ax.set_title("Sample equity curves — %d trades/account" % rr["trades_per_account"])
            ax.set_xlabel("trade #"); ax.set_ylabel("equity")
            ax.set_facecolor("#111c33"); fig.patch.set_facecolor("#0b1220")
            ax.tick_params(colors="#94a3b8"); ax.title.set_color("#e2e8f0")
            p = os.path.join(out_dir, "%s_equity_curve_%d.png" % (prefix, rr["trades_per_account"]))
            fig.tight_layout(); fig.savefig(p, facecolor=fig.get_facecolor()); plt.close(fig)
            made.append(p)
            break
    return made


def write_html(rows, pool, start, risk_pct, title, out):
    def row_html(r):
        cls = "pos" if r["pct_profit"] >= 50 else "neg"
        return ("<tr><td>%d</td><td>%d</td><td>%.0f</td><td>%.0f</td><td>%.0f–%.0f</td>"
                "<td class='%s'>%.1f%%</td><td>%.1f%%</td><td>%.1f%%</td><td>%.1f / %.1f</td></tr>") % (
            r["trades_per_account"], r["n"], r["median_final"], r["mean_final"], r["p05"], r["p95"],
            cls, r["pct_profit"], r["pct_dd20"], r["pct_dd50"], r["median_dd"], r["p95_dd"])
    body = "".join(row_html(r) for r in rows)
    html = """<!doctype html><html><head><meta charset="utf-8"><title>__TITLE__</title><style>
body{background:#0b1220;color:#e2e8f0;font-family:Segoe UI,Arial;margin:24px;max-width:1050px}
h1{font-size:22px} small{color:#94a3b8} table{border-collapse:collapse;width:100%;font-size:13px;margin-top:14px}
th,td{padding:7px 9px;border-bottom:1px solid #1e293b;text-align:left} th{color:#94a3b8;font-weight:500}
.pos{color:#22c55e;font-weight:700}.neg{color:#ef4444;font-weight:700}
.card{background:#111c33;border-radius:10px;padding:12px 16px;margin-top:12px}
</style></head><body>
<h1>__TITLE__</h1>
<small>Monte-Carlo account simulation · pool of __POOL__ trades · start __START__ · risk __RISK__%/trade · generated by mc_accounts.py</small>
<div class="card">Each account samples <b>N trades with replacement</b> from the trade-result pool and compounds at
<code>risk%</code> per trade. Columns: median / mean final equity, 5–95% range, share of profitable accounts,
share with a drawdown ≥ 20% or ≥ 50%, and median / 95th-percentile max drawdown.</div>
<table><tr><th>trades/account</th><th>accounts</th><th>median final</th><th>mean final</th><th>5–95%</th>
<th>% profitable</th><th>DD ≥ 20%</th><th>DD ≥ 50%</th><th>median / p95 DD (%)</th></tr>__BODY__</table>
<p><small>Educational simulation — past results do not guarantee future returns. Not financial advice.</small></p>
</body></html>"""
    html = (html.replace("__TITLE__", title).replace("__POOL__", str(len(pool)))
                .replace("__START__", "%.0f" % start).replace("__RISK__", "%.2f" % risk_pct).replace("__BODY__", body))
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)


def main():
    ap = argparse.ArgumentParser(description="Monte-Carlo account simulation from a trade-result pool")
    ap.add_argument("--journal", help="journal CSV with result_r column")
    ap.add_argument("--trades-json", help="backtest_pro.py --json output")
    ap.add_argument("--accounts", type=int, default=5000)
    ap.add_argument("--start", type=float, default=1000.0)
    ap.add_argument("--risk", type=float, default=1.0, help="risk %% per trade")
    ap.add_argument("--trades", default="20,50,200,500", help="comma list of trades per account scenarios")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--prefix", default="mc")
    ap.add_argument("--title", default="Monte-Carlo account simulation")
    ap.add_argument("--no-charts", action="store_true")
    a = ap.parse_args()

    if not a.journal and not a.trades_json:
        ap.error("give --journal trades.csv or --trades-json backtest.json")
    pool = load_results(a)
    if len(pool) < 5:
        raise SystemExit("not enough trades in the pool (%d)" % len(pool))

    os.makedirs(a.out_dir, exist_ok=True)
    scenarios = [int(x) for x in str(a.trades).split(",") if x.strip()]
    rows = []
    for n in scenarios:
        r = simulate_accounts(pool, n, a.accounts, a.start, a.risk, a.seed + n)
        rows.append(r)

    cols = ["trades_per_account", "n", "median_final", "mean_final", "p05", "p25", "p75", "p95", "best", "worst",
            "pct_profit", "pct_loss", "pct_flat", "pct_dd10", "pct_dd20", "pct_dd50", "median_dd", "p95_dd",
            "avg_maxstreak", "pct_double", "pct_half"]
    csv_path = os.path.join(a.out_dir, a.prefix + "_mc_results.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)

    charts = [] if a.no_charts else write_charts(rows, a.start, a.out_dir, a.prefix)
    html_path = os.path.join(a.out_dir, a.prefix + "_report.html")
    write_html(rows, pool, a.start, a.risk, a.title, html_path)

    print("MONTE-CARLO ACCOUNTS  pool=%d trades  accounts=%d  start=%.0f  risk=%.2f%%/trade" % (
        len(pool), a.accounts, a.start, a.risk))
    print("pool stats: avg R %+.3f | win rate %.1f%% | median R %+.2f" % (
        statistics.mean(pool), 100.0 * sum(1 for x in pool if x > 0) / len(pool), statistics.median(pool)))
    print("%-8s %-10s %-8s %-9s %-14s %-10s %-8s %-8s" % ("TRADES", "MEDIAN", "MEAN", "P(PROFIT)", "5-95%", "P(DD20)", "MED_DD", "P95_DD"))
    for r in rows:
        print("%-8d %-10.1f %-8.1f %-9.1f %-14s %-10.1f %-8.1f %-8.1f" % (
            r["trades_per_account"], r["median_final"], r["mean_final"], r["pct_profit"],
            "%.0f-%.0f" % (r["p05"], r["p95"]), r["pct_dd20"], r["median_dd"], r["p95_dd"]))
    print("saved:", csv_path, "|", html_path, ("| " + ", ".join(os.path.basename(c) for c in charts)) if charts else "")


if __name__ == "__main__":
    main()
