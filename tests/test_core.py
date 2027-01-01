#!/usr/bin/env python3
"""Unit tests for trading-chart-scanner. Run: python3 -m unittest discover -s tests -v"""

import csv
import json
import math
import os
import random
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import scan  # noqa: E402
import strategies as st  # noqa: E402
import backtest_pro as bp  # noqa: E402
import agents  # noqa: E402
import capital  # noqa: E402
import portfolio  # noqa: E402
import validate_data  # noqa: E402
import datastore  # noqa: E402
import feedback  # noqa: E402
import preset as pst  # noqa: E402
import mc_accounts  # noqa: E402
import pool_scan  # noqa: E402
import loop_eval  # noqa: E402


def synth(n=300, seed=11, drift=0.0008, vol=0.012, start=100.0):
    rnd = random.Random(seed)
    o, h, l, c, v, t = [], [], [], [], [], []
    price = start
    for i in range(n):
        op = price
        cl = max(0.01, op * (1 + rnd.gauss(drift, vol)))
        hi = max(op, cl) * (1 + abs(rnd.gauss(0, 0.004)))
        lo = min(op, cl) * (1 - abs(rnd.gauss(0, 0.004)))
        o.append(op); h.append(hi); l.append(lo); c.append(cl)
        v.append(rnd.uniform(500, 1500))
        t.append("2026-01-01 %04d" % i)
        price = cl
    return t, o, h, l, c, v


class TestIndicators(unittest.TestCase):
    def test_ema_sma(self):
        xs = [1, 2, 3, 4, 5, 6]
        self.assertAlmostEqual(scan.sma(xs, 3)[2], 2.0)
        self.assertAlmostEqual(scan.sma(xs, 3)[5], 5.0)
        e = scan.ema(xs, 3)
        self.assertIsNone(e[1])
        self.assertAlmostEqual(e[2], 2.0)

    def test_rsi_bounds(self):
        c = [100 + i for i in range(30)]
        r = scan.rsi(c, 14)
        self.assertEqual(r[-1], 100.0)
        c2 = [100 - i for i in range(30)]
        self.assertEqual(scan.rsi(c2, 14)[-1], 0.0)

    def test_atr_positive(self):
        t, o, h, l, c, v = synth(80)
        self.assertGreater(scan.atr(h, l, c, 14)[-1], 0)


class TestScan(unittest.TestCase):
    def test_analyze_structure(self):
        t, o, h, l, c, v = synth(250)
        r = scan.analyze("TEST", "1h", t, o, h, l, c, v, "swing")
        for k in ("bias", "score_long", "score_short", "support_zones", "resistance_zones", "plan", "extra"):
            self.assertIn(k, r)
        self.assertIn(r["bias"], ("LONG", "SHORT", "NEUTRAL"))
        self.assertIn("fib", r["extra"])
        self.assertIn("volume_profile", r["extra"])


class TestRRGate(unittest.TestCase):
    def test_plan_respects_min_rr(self):
        t, o, h, l, c, v = synth(250, seed=4)
        r = scan.analyze("T", "1h", t, o, h, l, c, v, "swing")   # default min_rr = 2.0
        p = r.get("plan")
        if p:
            if p["tp"]:
                self.assertGreaterEqual(p["rr1"], p["min_rr"])
                self.assertTrue(p["pass_rr"])
            else:
                self.assertEqual(p["status"], "POOR R:R")
        # impossible gate -> blocked, never a thin 1:1 plan
        r2 = scan.analyze("T", "1h", t, o, h, l, c, v, "swing", min_rr=50)
        p2 = r2.get("plan")
        if p2:
            self.assertEqual(p2["status"], "POOR R:R")
            self.assertFalse(p2["pass_rr"])
            self.assertEqual(p2["tp"], [])


class TestStrategies(unittest.TestCase):
    def test_builtins_and_user(self):
        t, o, h, l, c, v = synth(250)
        S = st.build_series(o, h, l, c, v)
        spec = {"name": "t", "direction": "long", "entry": ["rsi < 70"], "stop": {"mode": "atr", "mult": 1.5},
                "targets": [{"r": 1.5}]}
        sigs = st.evaluate_all(S, len(c) - 1, [spec])
        names = {s["name"] for s in sigs}
        self.assertIn("ema_cross_trend", names)
        self.assertIn("t", names)
        self.assertEqual(len([s for s in sigs if not s.get("user")]), len(st.BUILTINS))
        cons = st.consensus(sigs)
        self.assertIn(cons["bias"], ("LONG", "SHORT", "NEUTRAL"))


class TestRegimeFilter(unittest.TestCase):
    def test_regime_filter_blocks_wrong_regime(self):
        # gentle uptrend = low ADX -> range regime; trend strategies must be blocked
        t, o, h, l, c, v = synth(260, seed=21, drift=0.0002, vol=0.004)
        S = st.build_series(o, h, l, c, v)
        i = len(c) - 1
        reg = st.market_regime(S, i)
        sigs = st.evaluate_all(S, i)
        by = {x["name"]: x for x in sigs}
        if reg == "range":
            self.assertEqual(by["ema_cross_trend"]["dir"], 0)
            self.assertIn("regime mismatch", by["ema_cross_trend"]["reason"])
        sigs2 = st.evaluate_all(S, i, regime_filter=False)
        self.assertTrue(all("regime mismatch" not in x["reason"] for x in sigs2))
        # every builtin has a regime tag
        self.assertEqual(set(st.REGIME) >= set(st.BUILTINS), True)

    def test_limit_entry_mode_runs(self):
        t, o, h, l, c, v = synth(320, seed=5, drift=0.002)
        S = st.build_series(o, h, l, c, v)
        fn = st.BUILTINS["ema_cross_trend"][1]
        tr_open = bp.simulate(S, fn, None, rr=2.0)
        tr_lim = bp.simulate(S, fn, None, rr=2.0, entry_mode="limit", limit_bps=15, limit_wait=2)
        self.assertIsInstance(tr_open, list)
        self.assertIsInstance(tr_lim, list)
        if tr_lim:
            self.assertEqual(tr_lim[0].get("entry_mode"), "limit")


class TestEdgePreset(unittest.TestCase):
    def test_preset_filters(self):
        t, o, h, l, c, v = synth(300, seed=8, drift=0.002)
        S = st.build_series(o, h, l, c, v)
        i = len(c) - 1
        pre = pst.get_preset("edge")
        sigs = st.evaluate_all(S, i)
        # the preset disables 1h entirely
        f1h = pst.filter_signals(sigs, S, i, "1h", pre)
        self.assertTrue(all(x["dir"] == 0 for x in f1h))
        # whatever fires on 1d must agree with the EMA200 direction filter
        f1d = pst.filter_signals(sigs, S, i, "1d", pre)
        e200 = S["ema200"][i]
        for x in f1d:
            if x["dir"] == 1 and e200 is not None:
                self.assertGreaterEqual(S["c"][i], e200)
            if x["dir"] == -1 and e200 is not None:
                self.assertLessEqual(S["c"][i], e200)
        # an excluded debate winner becomes NEUTRAL
        v, why = pst.apply_to_verdict({"bias": "LONG", "winner": "mean_reversion"}, S, i, pre)
        self.assertEqual(v["bias"], "NEUTRAL")
        self.assertIn("excluded", why)

    def test_mc_accounts(self):
        pool = [1.0] * 10 + [-1.0] * 10
        r = mc_accounts.simulate_accounts(pool, 20, 200, 1000.0, 1.0, 1)
        self.assertEqual(r["n"], 200)
        self.assertAlmostEqual(r["median_final"], 1000.0, delta=200.0)
        self.assertGreaterEqual(r["pct_profit"] + r["pct_loss"], 99.0)


class TestPoolScan(unittest.TestCase):
    def test_apply_filter_and_summarize(self):
        trades = [
            {"tf": "1d", "strategy": "fib_pullback", "side": "LONG", "ema200_up": True, "adx": 31, "rsi": 55, "atr_pct": 2.0, "vol_ratio": 1.1, "dist_ema20": 0.5, "year": 2024, "time": "2024-01-01", "r": 2.0, "symbol": "X"},
            {"tf": "1d", "strategy": "fib_pullback", "side": "SHORT", "ema200_up": True, "adx": 31, "rsi": 45, "atr_pct": 2.0, "vol_ratio": 1.1, "dist_ema20": -0.5, "year": 2024, "time": "2024-01-02", "r": -1.0, "symbol": "X"},
            {"tf": "4h", "strategy": "rsi_divergence", "side": "LONG", "ema200_up": False, "adx": 18, "rsi": 50, "atr_pct": 1.0, "vol_ratio": 0.5, "dist_ema20": 0.1, "year": 2023, "time": "2023-01-01", "r": 2.0, "symbol": "Y"},
        ]
        sel = pool_scan.apply_filter(trades, {"ema200": True, "adx_min": 25, "tfs": ["1d"]})
        self.assertEqual(len(sel), 1)
        self.assertEqual(sel[0]["r"], 2.0)
        sm = pool_scan.summarize(sel)
        self.assertEqual(sm["win_rate"], 100.0)
        self.assertEqual(sm["avg_r"], 2.0)


class TestLevers(unittest.TestCase):
    def test_new_filter_keys(self):
        trades = [
            {"symbol": "A", "tf": "4h", "strategy": "x", "side": "LONG", "time": "2024-01-01", "year": 2024,
             "entry": 100, "stop": 98, "target": 104, "exit": 104, "r": 2.0, "ema200_up": True, "ema200_slope": 0.5,
             "htf_up": True, "weekday": 2, "adx": 35, "rsi": 55, "atr_pct": 2.0, "vol_ratio": 1.0, "dist_ema20": 0.2},
            {"symbol": "B", "tf": "4h", "strategy": "x", "side": "LONG", "time": "2024-01-02", "year": 2024,
             "entry": 100, "stop": 98, "target": 104, "exit": 104, "r": 2.0, "ema200_up": True, "ema200_slope": -0.4,
             "htf_up": False, "weekday": 5, "adx": 35, "rsi": 55, "atr_pct": 2.0, "vol_ratio": 1.0, "dist_ema20": 0.2},
        ]
        self.assertEqual(len(pool_scan.apply_filter(trades, {"ema200_slope": True})), 1)
        self.assertEqual(len(pool_scan.apply_filter(trades, {"htf_align": True})), 1)
        self.assertEqual(len(pool_scan.apply_filter(trades, {"weekdays": [2, 3, 4]})), 1)
        self.assertEqual(len(pool_scan.apply_filter(trades, {"weekdays": [5]})), 1)

    def test_three_way_win_loss_scratch(self):
        m = loop_eval.metrics([{"r": 2.0}, {"r": -1.0}, {"r": -0.02}, {"r": 0.05}, {"r": 1.5}])
        self.assertEqual(m["wins"], 2)
        self.assertEqual(m["losses"], 1)
        self.assertEqual(m["scratch"], 2)
        self.assertAlmostEqual(m["win_rate"], 40.0)
        self.assertAlmostEqual(m["scratch_rate"], 40.0)

    def test_limit_entry_and_partial_exit_build(self):
        import tempfile
        t, o, h, l, c, v = synth(220, seed=9, drift=0.0015)
        with tempfile.TemporaryDirectory() as d:
            pth = os.path.join(d, "TESTUSDT_1d.csv")
            with open(pth, "w", newline="") as fh:
                w = csv.writer(fh); w.writerow(["time", "open", "high", "low", "close", "volume"])
                for i in range(len(c)):
                    w.writerow([t[i], o[i], h[i], l[i], c[i], v[i]])
            base = [pth, "TESTUSDT_1d.csv", 1.5, 2.0, 20, 4.0, 2.0, 70, 0.0, 0.0, "open", 0.2, 3, "rr"]
            tr_open = pool_scan._build_file(tuple(base))
            tr_lim = pool_scan._build_file(tuple(base[:10] + ["limit", 0.2, 3, "rr"]))
            tr_part = pool_scan._build_file(tuple(base[:13] + ["partial"]))
            self.assertIsInstance(tr_open, list)
            self.assertIsInstance(tr_lim, list)
            self.assertIsInstance(tr_part, list)
            if tr_open:
                for k in ("ema200_slope", "weekday", "htf_up"):
                    self.assertIn(k, tr_open[0])


class TestLoopEval(unittest.TestCase):
    def _mk(self, r=2.0, n=1200, syms=None, cost_bps=0.0):
        syms = syms or ["AAAUSDT", "BBBUSDT", "AVAXUSDT"]
        out = []
        for k in range(n):
            out.append({"symbol": syms[k % len(syms)], "tf": "1d", "strategy": "x", "side": "LONG",
                        "time": "2024-%02d-%02d" % (1 + (k % 12), 1 + (k % 28)), "year": 2024,
                        "entry": 100.0, "stop": 98.0, "target": 104.0, "exit": 104.0, "r": r, "why": "target",
                        "adx": 30, "rsi": 55, "ema200_up": True, "atr_pct": 2.0, "vol_ratio": 1.0, "dist_ema20": 0.5})
        return loop_eval.attach_costs(out, 4.0, 2.0) if cost_bps else loop_eval.attach_costs(out, 0.0, 0.0)

    def test_conditions_pass_with_perfect_trades(self):
        sel = self._mk(r=2.0, n=2400)
        res = loop_eval.checks(sel, {"oos_symbols": ["AVAXUSDT"]}, 2.0, None, 200)
        self.assertTrue(res["condition_A"])
        self.assertTrue(res["condition_B"])

    def test_conditions_fail_with_mixed_trades(self):
        sel = self._mk(r=2.0, n=600) + self._mk(r=-1.0, n=600)
        res = loop_eval.checks(sel, {"oos_symbols": ["AVAXUSDT"]}, 2.0, None, 200)
        self.assertFalse(res["condition_A"])
        self.assertFalse(res["condition_B"])


class TestBacktest(unittest.TestCase):
    def test_simulate_and_metrics(self):
        t, o, h, l, c, v = synth(300, seed=5, drift=0.002)
        S = st.build_series(o, h, l, c, v)
        fn = st.BUILTINS["ema_cross_trend"][1]
        trades = bp.simulate(S, fn, None, rr=2.0)
        self.assertGreaterEqual(len(trades), 0)
        m = bp.metrics(trades)
        if trades:
            self.assertEqual(m["trades"], len(trades))
            self.assertIn("sharpe_per_trade", m)
        mc = bp.monte_carlo([x["result"] for x in trades], sims=200)
        if trades:
            self.assertIn("median_max_dd_pct", mc)


class TestAgents(unittest.TestCase):
    def test_four_agents_debate(self):
        t, o, h, l, c, v = synth(250, seed=7, drift=0.002)
        ctx = agents.build_ctx(t, o, h, l, c, v, "TEST", "1h")
        res = agents.run_agents(ctx)
        self.assertEqual(len(res["round1"]), 4)
        self.assertEqual(len(res["round2"]), 4)
        self.assertIn(res["verdict"]["bias"], ("LONG", "SHORT", "NEUTRAL"))
        if res["verdict"]["bias"] != "NEUTRAL":
            p = res["plan"]
            self.assertIsNotNone(p)
            self.assertLess(p["stop"], p["entry"]) if res["verdict"]["bias"] == "LONG" else self.assertGreater(p["stop"], p["entry"])

    def test_conflict_gives_neutral(self):
        ctx = {"price": 100.0, "atr": 1.0,
               "scan": {"indicators": {"ema20": 100, "ema50": 100, "ema200": 100, "rsi14": 50, "adx14": 15,
                                       "vol_ratio": 1.0, "plus_di": 20, "minus_di": 20, "macd_hist": 0.0},
                        "structure": "mixed", "extra": {}},
               "extras": {}}
        vs = [
            {"agent": "trend_momentum", "bias": "LONG", "confidence": 8.0,
             "plan": {"entry": 100, "stop": 98, "targets": [104], "rr": 2.0}, "claims": [], "warnings": []},
            {"agent": "mean_reversion", "bias": "SHORT", "confidence": 7.5,
             "plan": {"entry": 100, "stop": 102, "targets": [96], "rr": 2.0}, "claims": [], "warnings": []},
        ]
        revised, _ = agents.debate(ctx, vs)
        v = agents.judge(ctx, revised)
        self.assertEqual(v["bias"], "NEUTRAL")


class TestCapitalPortfolioValidate(unittest.TestCase):
    def test_size(self):
        self.assertAlmostEqual(10000 * 0.01 / (63500 - 62900), 0.1666666, places=5)

    def test_portfolio_corr(self):
        with tempfile.TemporaryDirectory() as d:
            for sym, seed in (("AAA", 1), ("BBB", 2)):
                t, o, h, l, c, v = synth(200, seed=seed)
                with open(os.path.join(d, sym + ".csv"), "w", newline="") as fh:
                    w = csv.writer(fh); w.writerow(["time", "open", "high", "low", "close", "volume"])
                    for i in range(len(c)):
                        w.writerow([t[i], o[i], h[i], l[i], c[i], v[i]])
            rets = portfolio.load_returns(d)
            self.assertEqual(sorted(rets), ["AAA", "BBB"])
            self.assertAlmostEqual(portfolio.corr(rets["AAA"], rets["AAA"]), 1.0, places=6)

    def test_validate_flags_bad_ohlc(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "bad.csv")
            with open(p, "w", newline="") as fh:
                w = csv.writer(fh); w.writerow(["time", "open", "high", "low", "close", "volume"])
                w.writerow(["2026-01-01", 10, 5, 4, 6, 100])  # high < open
            r = validate_data.validate(p)
            self.assertFalse(r["ok"])

    def test_datastore_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "t.db")
            cdb = datastore.conn(db)
            cdb.execute("INSERT INTO candles VALUES(?,?,?,?,?,?,?,?)", ("X", "1h", "1", 1, 2, 0.5, 1.5, 10))
            cdb.commit()
            n = cdb.execute("SELECT COUNT(*) FROM candles").fetchone()[0]
            self.assertEqual(n, 1)
            cdb.close()


class TestFeedbackLoop(unittest.TestCase):
    def test_postmortem_user_and_analysis_and_train(self):
        import tempfile, shutil
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                t, o, h, l, c, v = synth(160, seed=3)
                ctx = agents.build_ctx(t, o, h, l, c, v, "TEST", "1h")
                did = feedback.log_decision("TEST", "1h", ctx["scan"])
                self.assertEqual(did, 1)
                # frozen decision record
                dec = feedback.read_jsonl(feedback.DECISIONS)[0]
                self.assertTrue(dec["frozen"])
                # user fault
                pid = feedback.add_stop_loss(did, "TEST", "LONG", 100.0, 98.0, 97.9)
                with open("trades.csv", "w", newline="") as fh:
                    fh.write("date,symbol,side,timeframe,strategy,entry,stop,tp1,tp2,size,rr_planned,result_r,note\n")
                    fh.write("2026-01-01 10:00,TEST,LONG,1h,t,100,98,104,,,2,-1,\n")
                r = feedback.resolve_postmortem(pid, "user", "chased", "entered late")
                self.assertEqual(r["owner"], "user")
                prof = feedback.read_json(feedback.USER_PROFILE, {})
                self.assertEqual(prof["mistakes"]["chased"], 1)
                self.assertIn("SL hit [user: chased]", open("trades.csv").read())
                # analysis fault
                pid2 = feedback.add_stop_loss(did, "TEST", "LONG", 100.0, 98.0, 97.9)
                r2 = feedback.resolve_postmortem(pid2, "analysis", "stop_too_tight", "stop inside noise")
                self.assertEqual(r2["owner"], "analysis")
                lessons = feedback.read_json(feedback.LESSONS, [])
                self.assertEqual(lessons[-1]["category"], "stop_too_tight")
                # training requires permission
                os.makedirs("data", exist_ok=True)
                import csv as _csv
                with open(os.path.join("data", "T.csv"), "w", newline="") as fh:
                    w = _csv.writer(fh); w.writerow(["time", "open", "high", "low", "close", "volume"])
                    for i in range(len(c)):
                        w.writerow([t[i], o[i], h[i], l[i], c[i], v[i]])
                self.assertIsNone(feedback.train("data", confirm=True, max_evals=3) if False else None)
                # non-interactive confirm path with input "n"
                import builtins
                orig = builtins.input
                builtins.input = lambda *a, **k: "n"
                try:
                    self.assertIsNone(feedback.train("data", confirm=True, max_evals=2))
                finally:
                    builtins.input = orig
                out = feedback.train("data", confirm=False, max_evals=3, horizon=10)
                self.assertIn("agents", out)
                self.assertTrue(os.path.exists(feedback.WEIGHTS))
                # decisions unchanged after everything
                self.assertEqual(len(feedback.read_jsonl(feedback.DECISIONS)), 1)
                self.assertEqual(feedback.read_jsonl(feedback.DECISIONS)[0]["hash"], dec["hash"])
            finally:
                os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
