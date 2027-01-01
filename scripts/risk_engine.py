#!/usr/bin/env python3
"""
Risk engine — guardrails that decide whether trading is still allowed today.

Checks (from the journal CSV + optional bot config/state):
  - daily loss limit (default -2R) and weekly loss limit (default -5R)
  - max trades per day (overtrading)
  - revenge trading: a new trade within N minutes after a losing trade
  - consecutive losses (cool-down after 3)
  - missing stop-loss / R:R below the minimum in the journal
  - drawdown ladder: -10 % → risk halved, -20 % → trading stopped

Commands
  python3 risk_engine.py check --journal trades.csv [--config bot_config.json] [--json]
  python3 risk_engine.py killswitch --broker paper --state paper_state.json
  python3 risk_engine.py killswitch --broker mt5
  python3 risk_engine.py ladder --equity 8500 --peak 10000
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def parse_dt(s):
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:len(fmt) + 2 if "%S" in fmt else len(fmt)], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:  # noqa: BLE001
        return None


def num(x, d=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def load_journal(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def ladder(dd_pct):
    """Return (risk multiplier, action)."""
    if dd_pct >= 20:
        return 0.0, "STOP trading — drawdown %.1f%% >= 20%%: back to paper, re-test the system" % dd_pct
    if dd_pct >= 15:
        return 0.0, "STOP for review — drawdown %.1f%% >= 15%%" % dd_pct
    if dd_pct >= 10:
        return 0.5, "drawdown %.1f%% >= 10%%: halve risk" % dd_pct
    if dd_pct >= 5:
        return 0.75, "drawdown %.1f%% >= 5%%: risk 0.75x" % dd_pct
    return 1.0, "drawdown %.1f%%: normal risk" % dd_pct


def check(journal_path, config=None, now=None):
    cfg = {"daily_loss_limit_r": -2.0, "weekly_loss_limit_r": -5.0, "max_trades_per_day": 5,
           "revenge_window_min": 30, "consecutive_loss_cooldown": 3, "min_rr": 1.5,
           "risk_pct": 1.0, "start_balance": 10000.0}
    if isinstance(config, dict):
        for k in cfg:
            if k in config:
                cfg[k] = config[k]
    elif config and os.path.exists(config):
        with open(config, encoding="utf-8") as fh:
            c = json.load(fh)
        for k in cfg:
            if k in c:
                cfg[k] = c[k]
    now = now or datetime.now()
    rows = load_journal(journal_path)
    today = now.date()
    week_start = today - timedelta(days=7)

    day_r = 0.0
    week_r = 0.0
    today_n = 0
    losses_streak = 0
    prev_loss_dt = None
    flagged = []

    closed = []
    for r in rows:
        dt = parse_dt(r.get("date"))
        rr = num(r.get("result_r"))
        stop = r.get("stop")
        if stop in (None, ""):
            flagged.append({"type": "missing_stop", "date": r.get("date"), "symbol": r.get("symbol")})
        rrp = num(r.get("rr_planned"))
        if rrp is not None and rrp < cfg["min_rr"]:
            flagged.append({"type": "low_rr", "date": r.get("date"), "symbol": r.get("symbol"), "rr": rrp})
        if rr is None:
            continue
        closed.append((dt, r, rr))
        if dt and dt.date() == today:
            day_r += rr; today_n += 1
        if dt and dt.date() >= week_start:
            week_r += rr

    for dt, r, rr in closed:
        if rr < 0:
            if prev_loss_dt and dt and (dt - prev_loss_dt).total_seconds() <= cfg["revenge_window_min"] * 60:
                flagged.append({"type": "revenge_trade", "date": r.get("date"), "symbol": r.get("symbol"),
                                "minutes_after_loss": round((dt - prev_loss_dt).total_seconds() / 60, 1)})
            prev_loss_dt = dt
        else:
            prev_loss_dt = None
    for _, _, rr in reversed(closed):
        if rr < 0:
            losses_streak += 1
        else:
            break

    # drawdown from the R curve (compound at risk_pct)
    eq = peak = 1.0
    for _, _, rr in closed:
        eq *= (1 + cfg["risk_pct"] / 100.0 * rr)
        peak = max(peak, eq)
    dd_pct = (1 - eq / peak) * 100
    mult, ladder_msg = ladder(dd_pct)

    reasons = []
    if day_r <= cfg["daily_loss_limit_r"]:
        reasons.append("daily loss limit hit: %.2fR (limit %.1fR)" % (day_r, cfg["daily_loss_limit_r"]))
    if week_r <= cfg["weekly_loss_limit_r"]:
        reasons.append("weekly loss limit hit: %.2fR (limit %.1fR)" % (week_r, cfg["weekly_loss_limit_r"]))
    if today_n >= cfg["max_trades_per_day"]:
        reasons.append("overtrading: %d trades today (max %d)" % (today_n, cfg["max_trades_per_day"]))
    if losses_streak >= cfg["consecutive_loss_cooldown"]:
        reasons.append("cool-down: %d consecutive losses" % losses_streak)
    if mult == 0:
        reasons.append(ladder_msg)
    if any(f["type"] == "missing_stop" for f in flagged):
        reasons.append("journal has trades without a stop loss")

    out = {"allowed": len(reasons) == 0, "blocked_reasons": reasons,
           "day_r": round(day_r, 2), "week_r": round(week_r, 2), "trades_today": today_n,
           "consecutive_losses": losses_streak, "drawdown_pct": round(dd_pct, 2),
           "risk_multiplier": mult, "suggested_risk_pct": round(cfg["risk_pct"] * mult, 2),
           "ladder": ladder_msg, "flags": flagged}
    return out


def cmd_check(a):
    res = check(a.journal, a.config)
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
    else:
        print("RISK CHECK  %s" % ("ALLOWED" if res["allowed"] else "BLOCKED"))
        for r in res["blocked_reasons"]:
            print("  ✗ " + r)
        print("  dayR %+.2f | weekR %+.2f | trades today %d | consecutive losses %d | drawdown %.2f%%" % (
            res["day_r"], res["week_r"], res["trades_today"], res["consecutive_losses"], res["drawdown_pct"]))
        print("  -> " + res["ladder"])
        print("  suggested risk per trade: %.2f%%" % res["suggested_risk_pct"])
        if res["flags"]:
            print("  journal flags:")
            for f in res["flags"][:8]:
                print("   - %s %s %s" % (f["type"], f.get("date", ""), {k: v for k, v in f.items() if k not in ("type", "date")}))
    return 0 if res["allowed"] else 1


def cmd_killswitch(a):
    from broker import PaperBroker, MT5Broker
    b = PaperBroker(a.state) if a.broker == "paper" else MT5Broker()
    if a.broker == "mt5":
        b.connect()
    closed = []
    for p in list(b.positions()):
        try:
            rec = b.close(p.get("ticket"), a.price)
            closed.append(rec)
        except Exception as e:  # noqa: BLE001
            print("failed to close %s: %s" % (p.get("ticket"), e), file=sys.stderr)
    print("KILLSWITCH: closed %d position(s) on %s" % (len(closed), a.broker))
    print(json.dumps(closed, indent=1, default=str)[:2000])


def cmd_ladder(a):
    dd = (1 - a.equity / a.peak) * 100 if a.peak else 0
    mult, msg = ladder(dd)
    print("equity %.2f  peak %.2f  drawdown %.2f%%  ->  risk multiplier %.2f  (%s)" % (a.equity, a.peak, dd, mult, msg))


def main():
    ap = argparse.ArgumentParser(description="Risk guardrails")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("--journal", default="trades.csv"); c.add_argument("--config")
    c.add_argument("--json", action="store_true")
    k = sub.add_parser("killswitch"); k.add_argument("--broker", choices=["paper", "mt5"], default="paper")
    k.add_argument("--state", default="paper_state.json"); k.add_argument("--price", type=float)
    l = sub.add_parser("ladder"); l.add_argument("--equity", type=float, required=True); l.add_argument("--peak", type=float, required=True)
    a = ap.parse_args()
    if a.cmd == "check":
        sys.exit(cmd_check(a))
    elif a.cmd == "killswitch":
        cmd_killswitch(a)
    else:
        cmd_ladder(a)


if __name__ == "__main__":
    main()
