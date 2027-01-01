#!/usr/bin/env python3
"""
EDGE preset (v4.4) — the filtered configuration selected from a 109k-trade pool study.

Evidence (pooled backtest: BTCUSDT + 21 alts, 1h / 4h / 1d, ~109k trades):

    strategies pool, all timeframes        : -0.052 R / trade
    1h                                     : -0.070 R   (fees eat the small ATR)
    4h                                     : -0.043 R
    1d                                     : -0.017 R
    + direction filter (EMA200)            : -0.017 R
    + ADX >= 20                            : -0.017 R
    4h + 1d + EMA200                       : +0.020 R
    1d + EMA200 + ADX >= 20                : +0.100 R   (69 % of 50-trade accounts profitable)
    4-agent verdict on 1d                  : +0.130 R   (best signal source)
        winner = trend_momentum            : +0.165 R
        winner = structure_smc             : +0.110 R
        winner = mean_reversion            : -0.153 R   -> excluded
        winner = volume_risk               : ~0

Caveats recorded in the study:
  * the positive expectancy comes mostly from the SHORT side (SHORT +0.054 R vs LONG -0.125 R),
    so LONG trades need extra confirmation until the filter is tested on a bull-market sample;
  * drop 1h entirely — cost drag on the small ATR;
  * keep only the strategy/timeframe pairs that were positive (whitelist below);
  * validate walk-forward / out-of-sample and with Monte-Carlo account simulation before going live.

The preset is applied by strategies.py / agents.py / backtest_pro.py / bot.py (everything accepts
`--preset edge` or `"preset": "edge"` in bot_config.json).
"""

PRESETS = {
    "edge": {
        "name": "edge_v2",
        "direction_filter": "ema200",   # LONG only above EMA200, SHORT only below EMA200
        "adx_min": 20.0,                # trend strength gate
        "allowed_by_tf": {              # strategy whitelist per timeframe (empty list = do not trade this TF)
            "1d": ["rsi_mean_reversion", "trend_pullback_ema20", "donchian_breakout",
                   "ma_ribbon_pullback", "smc_order_block"],
            "4h": ["rsi_mean_reversion"],
            "1h": [],
        },
        "exclude_agent_winners": ["mean_reversion"],   # never trade when this agent wins the debate
        "require_verdict": True,        # the 4-agent verdict must agree with the trade direction
        "min_score": 6.5,
        "rr": 2.0,
        "stop_atr": 1.5,
        "risk_pct": 0.5,
        "max_positions": 3,
        "daily_loss_limit_r": -2.0,
        "notes": "Edge is mostly SHORT in the study sample; LONG needs extra confirmation.",
    },
    # v4.5: highest-expectancy combinations from the 236k-trade pooled backtest (138k candles, 17 symbols, 1d/4h):
    #   1d  fib_pullback + EMA200 + ADX>=30            -> 1,046 trades, win 46.5%, avg R +0.361, total +377.6R
    #   4h  rsi_divergence + EMA200 + ADX>=30          ->   810 trades, win 47.8%, avg R +0.340, total +275.0R
    #   (5-fold chronological win rates are unstable: 21-73% for the 1d leg -> half size until forward-tested)
    "edge_pro": {
        "name": "edge_pro_v1",
        "direction_filter": "ema200",
        "adx_min": 30.0,
        "allowed_by_tf": {
            "1d": ["fib_pullback"],
            "4h": ["rsi_divergence"],
            "1h": [],
        },
        "exclude_agent_winners": ["mean_reversion"],
        "require_verdict": False,
        "min_score": 6.5,
        "rr": 2.0,
        "stop_atr": 1.5,
        "risk_pct": 0.5,
        "max_positions": 2,
        "daily_loss_limit_r": -2.0,
        "notes": "Higher expectancy, lower win rate (~46-48%). Fold stability is mixed — forward-test before full size.",
    },
}


def get_preset(name):
    if not name:
        return None
    if name not in PRESETS:
        raise KeyError("unknown preset %r (available: %s)" % (name, ", ".join(PRESETS)))
    return PRESETS[name]


def allowed_for(preset, timeframe):
    """Strategy whitelist for this timeframe, or None when the preset has no per-TF rule."""
    if not preset:
        return None
    tf = str(timeframe).strip().lower()
    by = preset.get("allowed_by_tf") or {}
    if tf in by:
        return list(by[tf])
    return None


def direction_ok(S, i, bias_dir, preset):
    """True when bias_dir (+1 long / -1 short) agrees with the preset's EMA200 direction filter."""
    if not preset or preset.get("direction_filter") != "ema200" or not bias_dir:
        return True
    try:
        e200 = S["ema200"][i]
        close = S["c"][i]
    except (KeyError, IndexError):
        return True
    if e200 is None:
        return True
    if bias_dir == 1 and close < e200:
        return False
    if bias_dir == -1 and close > e200:
        return False
    return True


def filter_signals(sigs, S, i, timeframe, preset, adx=None):
    """Apply the preset to a list of strategy signals (list of dicts with name/dir/strength/reason).
    Blocked signals get dir=0 and a reason starting with 'preset:'."""
    if not preset:
        return sigs
    allowed = allowed_for(preset, timeframe)
    adx_min = preset.get("adx_min")
    a = adx
    if a is None:
        try:
            a = S["adx"][i]
        except (KeyError, IndexError):
            a = None
    out = []
    for s in sigs:
        s2 = dict(s)
        if s2.get("dir") == 0:
            out.append(s2)
            continue
        if allowed is not None and s2["name"] not in allowed:
            s2["dir"] = 0
            s2["reason"] = "preset: %s is not whitelisted for %s" % (s2["name"], timeframe)
        elif allowed is not None and len(allowed) == 0:
            s2["dir"] = 0
            s2["reason"] = "preset: timeframe %s is disabled" % timeframe
        elif adx_min is not None and a is not None and a < adx_min:
            s2["dir"] = 0
            s2["reason"] = "preset: ADX %.1f < %.0f" % (a, adx_min)
        elif not direction_ok(S, i, s2["dir"], preset):
            s2["dir"] = 0
            s2["reason"] = "preset: against EMA200 direction filter"
        out.append(s2)
    return out


def apply_to_verdict(verdict, S, i, preset, winner=None):
    """Demote a 4-agent verdict to NEUTRAL when it violates the preset. Returns (verdict, reason|None)."""
    if not preset:
        return verdict, None
    v = dict(verdict)
    bias = v.get("bias", "NEUTRAL")
    if bias == "NEUTRAL":
        return v, None
    win = winner if winner is not None else v.get("winner")
    excluded = preset.get("exclude_agent_winners") or []
    if win in excluded:
        v["bias"] = "NEUTRAL"
        v["reason"] = "preset: winner %s is excluded (negative expectancy in the study)" % win
        return v, v["reason"]
    d = 1 if bias == "LONG" else -1
    if not direction_ok(S, i, d, preset):
        v["bias"] = "NEUTRAL"
        v["reason"] = "preset: %s verdict against EMA200 direction filter" % bias
        return v, v["reason"]
    return v, None
