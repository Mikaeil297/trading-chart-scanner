#!/usr/bin/env python3
"""
Auto-trader bot for the trading-chart-scanner skill.

Every cycle, for each configured symbol:
  1. load candles (CSV folder or MetaTrader 5)
  2. run scan.py analysis + all strategies (built-in + user's strategies)
  3. enter when scan score / strategy consensus agree (market entry, ATR stop, R target)
  4. manage open trades: stop-loss check, move to break-even, ATR trailing, time stop, opposite signal exit
  5. enforce capital rules: risk % per trade, max positions, max portfolio heat, daily loss limit
  6. log everything (bot.log) and write closed trades to the journal CSV

Usage
  python3 bot.py --config bot_config.json --once          # one cycle
  python3 bot.py --config bot_config.json --cycles 10 --interval 60
  python3 bot.py --config bot_config.json --status

Safety
  - "dry_run": true in the config → signals and would-be orders are only logged, nothing is sent.
  - broker "paper" → simulated account in paper_state.json (safe to test everything).
  - broker "mt5" → real orders on your MetaTrader 5 terminal. Start on a DEMO account first.
  - This is not financial advice; you are responsible for every order the bot sends.
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402
import strategies as st  # noqa: E402
import preset as pst  # noqa: E402
from broker import PaperBroker, MT5Broker  # noqa: E402
try:
    import agents  # noqa: E402
except Exception:  # noqa: BLE001
    agents = None

DEFAULTS = {
    "broker": "paper",
    "paper_state": "paper_state.json",
    "paper_balance": 10000.0,
    "data_source": "csv",           # csv | mt5
    "data_dir": "./data",
    "symbols": [],
    "timeframe": "1h",
    "mt5_timeframe": "H1",          # M1 M5 M15 M30 H1 H4 D1
    "min_score": 6.5,
    "min_rr": 2.0,
    "rr_target": 2.5,
    "stop_atr": 1.5,
    "risk_pct": 1.0,
    "max_positions": 3,
    "max_heat_pct": 5.0,
    "daily_loss_limit_r": -2.0,
    "breakeven_at_r": 1.0,
    "trail_atr": 2.0,
    "max_bars": 48,
    "strategies": ["scan", "all"],
    "strategy_filter": [],            # optional list of strategy names used for the consensus (empty = all)
    "override_score": 7.5,            # a scan score >= this overrides an opposing strategy consensus
    "user_strategies": "",
    "preset": "",              # "" = off; "edge" = 1d/4h whitelist + EMA200 direction + ADX gate + 4-agent verdict
    "dry_run": True,
    "interval": 60,
    "journal": "trades.csv",
    "state": "bot_state.json",
    "log": "bot.log",
}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")


class Bot:
    def __init__(self, cfg):
        self.cfg = dict(DEFAULTS); self.cfg.update(cfg or {})
        self.cfg.setdefault("symbols", [])
        self.log_file = self.cfg["log"]
        self.state_file = self.cfg["state"]
        self.state = {"meta": {}, "day": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "day_r": 0.0}
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, encoding="utf-8") as fh:
                    self.state.update(json.load(fh))
            except Exception:  # noqa: BLE001
                pass
        try:
            os.environ["FEEDBACK_DIR"] = os.path.dirname(os.path.abspath(self.cfg.get("journal") or "trades.csv"))
        except Exception:  # noqa: BLE001
            pass
        try:
            self.preset = pst.get_preset(self.cfg.get("preset")) if self.cfg.get("preset") else None
        except KeyError:
            self.preset = None
        self.broker = self._make_broker()
        self.user_specs = []
        if self.cfg.get("user_strategies"):
            try:
                self.user_specs = st.load_user_specs(self.cfg["user_strategies"])
            except SystemExit as e:
                self.log("user strategies skipped: %s" % e)
            except Exception as e:  # noqa: BLE001
                self.log("user strategies error: %s" % e)

    # ------------------------------------------------------------------ #
    def _make_broker(self):
        if self.cfg["broker"] == "paper":
            return PaperBroker(self.cfg["paper_state"], self.cfg["paper_balance"])
        if self.cfg["broker"] == "mt5":
            b = MT5Broker()
            b.connect()
            return b
        raise ValueError("broker must be paper or mt5")

    def log(self, msg):
        line = "%s  %s" % (now(), msg)
        print(line)
        try:
            with open(self.log_file, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:  # noqa: BLE001
            pass

    def save_state(self):
        with open(self.state_file, "w", encoding="utf-8") as fh:
            json.dump(self.state, fh, indent=1)

    # ------------------------------------------------------------------ #
    def load_candles(self, symbol):
        tf = self.cfg["timeframe"]
        if self.cfg["data_source"] == "mt5":
            if not isinstance(self.broker, MT5Broker):
                raise RuntimeError("data_source=mt5 needs broker=mt5 (or use data_source=csv)")
            rows = self.broker.rates(symbol, self.cfg.get("mt5_timeframe", "H1"), 500)
            if not rows:
                return None
            return ([r["time"] for r in rows], [r["open"] for r in rows], [r["high"] for r in rows],
                    [r["low"] for r in rows], [r["close"] for r in rows], [r["volume"] for r in rows])
        d = self.cfg["data_dir"]
        cands = [os.path.join(d, "%s.csv" % symbol), os.path.join(d, "%s.json" % symbol),
                 os.path.join(d, "%s_%s.csv" % (symbol, tf)), os.path.join(d, "%s_%s.json" % (symbol, tf))]
        cands += [os.path.join(d, "%s_%s.csv" % (symbol, tf.replace("h", "H")))]
        for p in cands:
            if os.path.exists(p):
                return scan.load_any(p)
        return None

    # ------------------------------------------------------------------ #
    def positions(self):
        return self.broker.positions()

    def position_risk_pct(self, p):
        t = p.get("ticket")
        m = self.state["meta"].get(str(t))
        return float(m.get("risk_pct", 0)) if m else float(self.cfg["risk_pct"])

    def total_heat(self):
        return sum(self.position_risk_pct(p) for p in self.positions())

    def reset_daily(self):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if self.state.get("day") != today:
            self.state["day"] = today
            self.state["day_r"] = 0.0

    # ------------------------------------------------------------------ #
    def analyze_symbol(self, symbol):
        data = self.load_candles(symbol)
        if data is None or len(data[4]) < 80:
            return None
        t, o, h, l, c, v = data
        r = scan.analyze(symbol, self.cfg["timeframe"], t, o, h, l, c, v, "swing")
        S = st.build_series(o, h, l, c, v)
        sigs = st.evaluate_all(S, len(c) - 1, self.user_specs)
        flt = self.cfg.get("strategy_filter") or []
        if flt:
            sigs = [x for x in sigs if x["name"] in flt or x.get("user")]
        if self.preset:
            sigs = pst.filter_signals(sigs, S, len(c) - 1, self.cfg["timeframe"], self.preset)
        cons = st.consensus(sigs)
        return {"scan": r, "signals": sigs, "consensus": cons, "S": S, "data": (t, o, h, l, c, v)}

    # ------------------------------------------------------------------ #
    def manage_symbol(self, symbol, analysis):
        """Check SL/TP, break-even, trailing, time stop for this symbol's open positions."""
        if analysis is None:
            return
        r = analysis["scan"]; S = analysis["S"]
        price = r["price"]; atr = r["indicators"]["atr14"] or price * 0.01
        lows, highs = S["l"][-1], S["h"][-1]
        for p in list(self.positions()):
            if str(p.get("symbol", "")).upper() != symbol.upper():
                continue
            ticket = p.get("ticket")
            side = p.get("side", "buy")
            if side not in ("buy", "sell"):  # MT5 style
                side = "buy" if int(p.get("type", 0)) == 0 else "sell"
            entry, sl, tp = float(p["entry"]) if "entry" in p else float(p.get("price_open", 0)), \
                            (float(p["sl"]) if p.get("sl") is not None else None), \
                            (float(p["tp"]) if p.get("tp") is not None else None)
            d = 1 if side == "buy" else -1
            meta = self.state["meta"].setdefault(str(ticket), {})
            meta["bars"] = int(meta.get("bars", 0)) + 1
            risk = abs(entry - sl) if sl else None

            # --- stop / time stop / opposite signal --------------------
            reason = None
            exit_price = None
            if side == "buy" and sl is not None and lows <= sl:
                reason, exit_price = "stop hit", sl
            elif side == "sell" and sl is not None and highs >= sl:
                reason, exit_price = "stop hit", sl
            elif meta["bars"] >= int(self.cfg["max_bars"]):
                reason, exit_price = "time stop", price
            elif consensus_opposite(analysis["consensus"], side):
                reason, exit_price = "opposite signal", price
            if reason:
                self.close_position(ticket, exit_price, reason)
                continue

            # --- break-even / trailing ---------------------------------
            if risk and self.cfg.get("breakeven_at_r") and self.cfg.get("trail_atr"):
                move = (price - entry) * d
                if move >= float(self.cfg["breakeven_at_r"]) * risk:
                    if side == "buy":
                        new_sl = max(sl or entry, entry, highs - float(self.cfg["trail_atr"]) * atr)
                    else:
                        new_sl = min(sl or entry, entry, lows + float(self.cfg["trail_atr"]) * atr)
                    if sl is None or abs(new_sl - sl) > atr * 0.05:
                        try:
                            self.broker.modify(ticket, new_sl, tp)
                            self.log("%s #%s trailing SL -> %.6g" % (symbol, ticket, new_sl))
                        except Exception as e:  # noqa: BLE001
                            self.log("%s #%s modify failed: %s" % (symbol, ticket, e))

    def close_position(self, ticket, price, reason):
        try:
            rec = self.broker.close(ticket, price)
        except Exception as e:  # noqa: BLE001
            self.log("close #%s failed: %s" % (ticket, e))
            return
        meta = self.state["meta"].pop(str(ticket), {})
        rr = rec.get("result_r")
        if rr is None and rec.get("pnl") is not None and meta.get("risk_amount"):
            rr = round(rec["pnl"] / meta["risk_amount"], 3)
        self.state["day_r"] = round(float(self.state.get("day_r", 0)) + (rr or 0), 3)
        self.log("CLOSED #%s %s %s pnl=%s  R=%s  (%s)" % (
            ticket, rec.get("symbol"), rec.get("side"), rec.get("pnl"), rr, reason))
        self.write_journal(rec, meta, rr, reason)
        if "stop" in str(reason).lower():
            # learning loop: create a post-mortem and remind to ask the user WHY the stop hit
            try:
                import feedback
                pm_id = feedback.add_stop_loss(meta.get("decision_id"), rec.get("symbol"),
                                               "LONG" if rec.get("side") == "buy" else "SHORT",
                                               rec.get("entry"), rec.get("sl"), rec.get("exit"), rr or -1.0, reason=reason)
                self.log("STOP HIT — post-mortem #%d pending. Ask the user why the stop hit, then: "
                         "feedback.py postmortem --id %d --cause user|analysis --reason <code> --note '...'" % (pm_id, pm_id))
            except Exception as e:  # noqa: BLE001
                self.log("post-mortem creation failed: %s" % e)

    def write_journal(self, rec, meta, rr, reason):
        path = self.cfg["journal"]
        cols = ["date", "symbol", "side", "timeframe", "strategy", "entry", "stop", "tp1", "tp2",
                "size", "rr_planned", "result_r", "note"]
        new = not os.path.exists(path) or os.path.getsize(path) == 0
        import csv
        with open(path, "a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            if new:
                w.writeheader()
            w.writerow({
                "date": datetime.now().strftime("%Y-%m-%d %H:%M"), "symbol": rec.get("symbol"),
                "side": "LONG" if rec.get("side") == "buy" else "SHORT", "timeframe": self.cfg["timeframe"],
                "strategy": meta.get("strategy", ""), "entry": rec.get("entry"), "stop": rec.get("sl"),
                "tp1": rec.get("tp"), "tp2": "", "size": rec.get("volume"), "rr_planned": meta.get("rr_planned", ""),
                "result_r": rr if rr is not None else "", "note": "%s — %s" % (meta.get("strategy", ""), reason),
            })

    # ------------------------------------------------------------------ #
    def maybe_enter(self, symbol, analysis):
        cfg = self.cfg
        r = analysis["scan"]; cons = analysis["consensus"]; price = r["price"]
        atr = r["indicators"]["atr14"] or price * 0.01
        bias = r["bias"]; score = r["confidence"]

        # already in this symbol?
        if any(str(p.get("symbol", "")).upper() == symbol.upper() for p in self.positions()):
            return

        # capital guards
        try:
            import risk_engine
            g = risk_engine.check(cfg.get("journal", "trades.csv"), cfg)
            if not g["allowed"]:
                self.log("%s: skip — risk engine blocked: %s" % (symbol, "; ".join(g["blocked_reasons"])))
                return
        except Exception:  # noqa: BLE001
            pass
        if len(self.positions()) >= int(cfg["max_positions"]):
            return
        if self.total_heat() + float(cfg["risk_pct"]) > float(cfg["max_heat_pct"]) + 1e-9:
            self.log("%s: skip — portfolio heat limit" % symbol); return
        if float(self.state.get("day_r", 0)) <= float(cfg["daily_loss_limit_r"]):
            self.log("%s: skip — daily loss limit reached (%.2fR)" % (symbol, self.state["day_r"])); return

        # preset gates (edge preset: 1d/4h whitelist, EMA200 direction, ADX gate, 4-agent verdict)
        if self.preset:
            allowed = pst.allowed_for(self.preset, cfg["timeframe"])
            if allowed is not None and len(allowed) == 0:
                return
            pre = self.preset
            if pre.get("direction_filter") == "ema200":
                e200 = r["indicators"].get("ema200")
                if e200 is not None and ((bias == "LONG" and price < e200) or (bias == "SHORT" and price > e200)):
                    self.log("%s: preset blocks %s — against EMA200" % (symbol, bias)); return
            if pre.get("adx_min") is not None and r["indicators"].get("adx14") is not None and r["indicators"]["adx14"] < pre["adx_min"]:
                self.log("%s: preset blocks — ADX %.1f < %.0f" % (symbol, r["indicators"]["adx14"], pre["adx_min"])); return
            if pre.get("require_verdict") and agents is not None:
                try:
                    dt, do, dh, dl, dc, dv = analysis["data"]
                    ctx = agents.build_ctx(dt, do, dh, dl, dc, dv, symbol, cfg["timeframe"])
                    ar = agents.run_agents(ctx, preset=pre)
                    vb = ar["verdict"]["bias"]
                    if vb != bias:
                        self.log("%s: preset blocks — 4-agent verdict is %s (scan says %s)" % (symbol, vb, bias)); return
                except Exception as e:  # noqa: BLE001
                    self.log("%s: preset verdict check failed: %s" % (symbol, e)); return

        # decision: scan bias and strategy consensus must not contradict
        side = None
        why = ""
        ovr = float(cfg.get("override_score", 7.5))
        min_score = max(float(cfg["min_score"]), float((self.preset or {}).get("min_score", 0) or 0))
        if bias == "LONG" and score >= min_score and (cons["bias"] != "SHORT" or score >= ovr):
            side, why = "buy", "scan score %.1f + consensus %s" % (score, cons["bias"])
        elif bias == "SHORT" and score >= min_score and (cons["bias"] != "LONG" or score >= ovr):
            side, why = "sell", "scan score %.1f + consensus %s" % (score, cons["bias"])
        elif cons["bias"] == "LONG" and (bias != "SHORT" or score >= ovr):
            side, why = "buy", "strategy consensus LONG (score %.1f)" % score
        elif cons["bias"] == "SHORT" and (bias != "LONG" or score >= ovr):
            side, why = "sell", "strategy consensus SHORT (score %.1f)" % score
        if side is None:
            return

        d = 1 if side == "buy" else -1
        plan = r.get("plan")
        entry = price  # market entry at the signal close
        if plan and ((side == "buy" and bias == "LONG") or (side == "sell" and bias == "SHORT")):
            stop = plan["stop"]
        else:
            stop = price - d * float(cfg["stop_atr"]) * atr
        if (side == "buy" and stop >= entry) or (side == "sell" and stop <= entry):
            stop = entry - d * float(cfg["stop_atr"]) * atr
        risk = abs(entry - stop)
        if risk <= 0:
            return
        rr = abs((entry + d * risk * float(cfg["rr_target"])) - entry) / risk
        if rr < float(cfg["min_rr"]):
            self.log("%s: skip — R:R %.2f below minimum" % (symbol, rr)); return
        tp = entry + d * risk * float(cfg["rr_target"])

        acct = self.broker.account()
        balance = float(acct.get("balance", acct.get("balance", cfg["paper_balance"])))
        risk_amount = balance * float(cfg["risk_pct"]) / 100.0
        if isinstance(self.broker, MT5Broker):
            vol = self.broker.lots_for_risk(symbol, risk_amount, risk)
        else:
            vol = round(risk_amount / risk, 6)

        msg = "%s  signal=%s  entry=%.6g stop=%.6g tp=%.6g vol=%s risk=%s (%.2f%%)  [%s]" % (
            symbol, side.upper(), entry, stop, tp, vol, round(risk_amount, 2), cfg["risk_pct"], why)
        if cfg.get("dry_run", True):
            self.log("DRY-RUN  " + msg)
            return
        try:
            order = self.broker.order(symbol, side, vol, sl=stop, tp=tp, comment=why[:28], strategy="bot")
            ticket = order.get("ticket") or order.get("order")
            meta = {"symbol": symbol, "strategy": why[:60], "risk_pct": cfg["risk_pct"],
                    "risk_amount": risk_amount, "rr_planned": round(rr, 2), "bars": 0}
            # frozen decision snapshot (learning loop) — never edited after the outcome is known
            try:
                import feedback
                dt, do, dh, dl, dc, dv = analysis["data"]
                ctx = agents.build_ctx(dt, do, dh, dl, dc, dv, symbol, self.cfg["timeframe"]) if agents else None
                ar = agents.run_agents(ctx) if ctx else None
                meta["decision_id"] = feedback.log_decision(symbol, self.cfg["timeframe"], analysis["scan"],
                                                            consensus=analysis["consensus"], agents_res=ar)
            except Exception as e:  # noqa: BLE001
                self.log("decision log failed: %s" % e)
            self.state["meta"][str(ticket)] = meta
            self.log("ORDER  #%s  %s" % (ticket, msg))
        except Exception as e:  # noqa: BLE001
            self.log("ORDER FAILED  %s: %s" % (symbol, e))

    # ------------------------------------------------------------------ #
    def cycle(self):
        self.reset_daily()
        self.log("---- cycle start  broker=%s%s ----" % (self.cfg["broker"], " (dry-run)" if self.cfg.get("dry_run") else ""))
        for sym in self.cfg["symbols"]:
            try:
                analysis = self.analyze_symbol(sym)
                if analysis is None:
                    self.log("%s: no data / too few candles" % sym); continue
                r = analysis["scan"]
                price = r["price"]
                if isinstance(self.broker, PaperBroker):
                    self.broker.update_prices({sym: price})
                self.manage_symbol(sym, analysis)
                self.maybe_enter(sym, analysis)
                self.log("%s price=%.6g bias=%s score=%.1f  consensus=%s (L%d/S%d)  positions=%d heat=%.2f%% dayR=%.2f" % (
                    sym, price, r["bias"], r["confidence"], analysis["consensus"]["bias"],
                    analysis["consensus"]["long_signals"], analysis["consensus"]["short_signals"],
                    len(self.positions()), self.total_heat(), float(self.state.get("day_r", 0))))
            except Exception as e:  # noqa: BLE001
                self.log("%s: error %s" % (sym, e))
        self.save_state()
        acct = self.broker.account()
        self.log("---- cycle end  balance=%s equity=%s positions=%d ----" % (
            acct.get("balance"), getattr(self.broker, "equity", lambda: None)(), len(self.positions())))

    def status(self):
        print(json.dumps({"config": {k: self.cfg[k] for k in ("broker", "symbols", "timeframe", "risk_pct", "dry_run")},
                          "account": self.broker.account(), "positions": self.positions(),
                          "state": {k: self.state[k] for k in ("day", "day_r") if k in self.state}},
                         indent=1, default=str))


def consensus_opposite(cons, side):
    if side == "buy" and cons["bias"] == "SHORT" and cons["short_signals"] >= 3:
        return True
    if side == "sell" and cons["bias"] == "LONG" and cons["long_signals"] >= 3:
        return True
    return False


def main():
    ap = argparse.ArgumentParser(description="Auto-trader bot (paper / MT5)")
    ap.add_argument("--config", required=True)
    ap.add_argument("--once", action="store_true", help="run one cycle")
    ap.add_argument("--cycles", type=int, default=1)
    ap.add_argument("--interval", type=float, help="seconds between cycles (overrides config)")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()

    with open(a.config, encoding="utf-8") as fh:
        cfg = json.load(fh)
    base = os.path.dirname(os.path.abspath(a.config))
    for k in ("data_dir", "paper_state", "state", "log", "journal", "user_strategies"):
        v = cfg.get(k)
        if v and isinstance(v, str) and not os.path.isabs(v) and v not in (".", "./"):
            cfg[k] = os.path.normpath(os.path.join(base, v))
    bot = Bot(cfg)
    if a.status:
        bot.status(); return
    n = 1 if a.once else a.cycles
    interval = a.interval if a.interval is not None else float(bot.cfg.get("interval", 60))
    for i in range(n):
        bot.cycle()
        if i < n - 1:
            time.sleep(interval)


if __name__ == "__main__":
    main()
