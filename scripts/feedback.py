#!/usr/bin/env python3
"""
Learning loop — post-mortem of stop-losses + practice on historical data.

Every decision is written to an append-only `decisions.jsonl` (frozen snapshot of what
was known at that moment: price, verdict, plan, the four agents' verdicts). When a
trade hits its stop, a post-mortem is created and the user is asked WHY the stop was hit:

  * cause = user      → the mistake is written in the user's journal + user profile
                        (the assistant warns about that repeated mistake next time)
  * cause = analysis  → a lesson is written to lessons.json / lessons.md and the
                        responsible agents are marked for practice.

Practice ("train") only starts after the user gives permission. It replays the four
agents on OLD data, measures each agent's real expectancy (win rate / avg R over a
forward window), and writes `agent_weights.json` that `agents.py` uses in future
debates. Recorded decisions are never rewritten: learning changes FUTURE judgement only
(no hindsight — you do not get to change a past call after seeing the outcome).

Commands
  python3 feedback.py log-decision --data data.csv --symbol BTCUSDT --timeframe 1h
  python3 feedback.py add-sl --symbol BTCUSDT --side LONG --entry 63500 --stop 62900 --exit 62880 --r -1.0
  python3 feedback.py pending
  python3 feedback.py postmortem --id 1 --cause analysis --reason stop_too_tight --note "stop inside noise"
  python3 feedback.py postmortem --id 2 --cause user --reason chased --note "entered 3% above the zone"
  python3 feedback.py train --data-dir data --yes        # (asks for permission if --yes is omitted)
  python3 feedback.py lessons
  python3 feedback.py user-profile
  python3 feedback.py status
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scan  # noqa: E402
import strategies as st  # noqa: E402
import agents  # noqa: E402

DECISIONS = "decisions.jsonl"
POSTMORTEMS = "postmortems.json"
LESSONS = "lessons.json"
LESSONS_MD = "lessons.md"
WEIGHTS = "agent_weights.json"
TRAINING_LOG = "training_log.jsonl"
USER_PROFILE = "user_profile.json"
JOURNAL = "trades.csv"

USER_CAUSES = {
    "late_entry": "Entered late — the move had already started",
    "chased": "Chased price away from the planned entry zone",
    "moved_stop": "Moved the stop loss (or removed it)",
    "ignored_plan": "Traded a different direction / size than the plan",
    "oversize": "Position size larger than the risk rule (0.5-1%)",
    "news_trade": "Traded through a news / earnings event",
    "no_confirmation": "Entered before the confirmation candle closed",
    "revenge": "Revenge trade right after a loss",
    "fomo": "FOMO / emotion-driven entry",
    "early_exit": "Closed early without a signal",
    "other_user": "Other user mistake",
}
ANALYSIS_CAUSES = {
    "wrong_bias": "Bias (LONG/SHORT) was wrong for the regime",
    "bad_zone": "Support / resistance or supply-demand zone was misplaced",
    "weak_confirmation": "Confirmation was weak or missing (volume / candle close)",
    "ignored_htf_conflict": "Ignored a higher-timeframe conflict",
    "stop_too_tight": "Stop loss was inside normal noise (ATR too small)",
    "target_unrealistic": "Target was unrealistic / too far",
    "missed_news_filter": "Did not flag an upcoming high-impact event",
    "structure_misread": "Market structure (HH/HL, BOS) was misread",
    "regime_mismatch": "Strategy used in the wrong market regime (trend vs range)",
    "late_call": "Signal came late — price already extended",
    "other_analysis": "Other analysis mistake",
}


def P(name):
    """Resolve a state file name inside FEEDBACK_DIR (default: current folder)."""
    d = os.environ.get("FEEDBACK_DIR") or "."
    return name if os.path.isabs(name) else os.path.join(d, name)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def today():
    return datetime.now().strftime("%Y-%m-%d")


# --------------------------------------------------------------------------- #
#  JSON / JSONL helpers
# --------------------------------------------------------------------------- #

def read_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001
        return default


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)


def append_jsonl(path, row):
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return out


# --------------------------------------------------------------------------- #
#  Decisions (frozen) and post-mortems
# --------------------------------------------------------------------------- #

def decision_hash(candles_tail):
    return hashlib.sha1(("|".join("%.6f" % float(x) for x in candles_tail)).encode()).hexdigest()[:16]


def log_decision(symbol, tf, scan_res, consensus=None, agents_res=None, extra=None):
    """Append a frozen decision snapshot. Returns its id."""
    rows = read_jsonl(P(DECISIONS))
    new_id = (rows[-1]["id"] + 1) if rows else 1
    rec = {
        "id": new_id, "time": now(), "symbol": symbol, "timeframe": tf,
        "price": scan_res.get("price"), "atr": (scan_res.get("indicators") or {}).get("atr14"),
        "bias": scan_res.get("bias"), "score": scan_res.get("confidence"),
        "plan": scan_res.get("plan"), "consensus": consensus,
        "agents": None, "bar_time": scan_res.get("last_time"),
        "hash": decision_hash([scan_res.get("price") or 0, scan_res.get("score_long") or 0,
                               scan_res.get("score_short") or 0]),
        "frozen": True,   # never edited after this point — learning only affects FUTURE decisions
    }
    if agents_res:
        rec["agents"] = {a["agent"]: {"bias": a.get("bias_after", a.get("bias")),
                                      "confidence_after": a.get("confidence_after", a.get("confidence")),
                                      "survived": a.get("survived", True)}
                         for a in agents_res.get("round2", [])}
        rec["winner"] = (agents_res.get("verdict") or {}).get("winner")
    if extra:
        rec.update(extra)
    append_jsonl(P(DECISIONS), rec)
    return new_id


def add_stop_loss(decision_id, symbol, side, entry, stop, exit_price, result_r=-1.0, reason="stop", extra=None):
    """Register a stop-loss event that needs a post-mortem."""
    pms = read_json(P(POSTMORTEMS), [])
    pid = (pms[-1]["id"] + 1) if pms else 1
    pm = {"id": pid, "decision_id": decision_id, "symbol": symbol, "side": side,
          "entry": entry, "stop": stop, "exit": exit_price, "result_r": result_r,
          "reason": reason, "created": now(), "status": "pending",
          "cause": None, "category": None, "note": None, "resolved": None}
    if extra:
        pm.update(extra)
    pms.append(pm)
    write_json(P(POSTMORTEMS), pms)
    return pid


def update_journal_note(symbol, note_text, path=None, reason=None):
    """Append the post-mortem reason to the matching journal row's note (if the journal exists)."""
    path = path or P(JOURNAL)
    if not os.path.exists(path):
        return False
    import csv
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return False
    fields = list(rows[0].keys())
    if "note" not in fields:
        fields.append("note")
    target = None
    for r in reversed(rows):
        if str(r.get("symbol", "")).upper() == str(symbol).upper():
            target = r
            break
    if target is None:
        target = rows[-1]
    old = (target.get("note") or "").strip()
    target["note"] = (old + " | " if old else "") + note_text
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})
    return True


def resolve_postmortem(pid, cause, category, note, journal_path=None, ask_user=None):
    pms = read_json(P(POSTMORTEMS), [])
    pm = next((x for x in pms if int(x["id"]) == int(pid)), None)
    if pm is None:
        raise SystemExit("post-mortem id %s not found (see: feedback.py pending)" % pid)
    if cause not in ("user", "analysis"):
        raise SystemExit("cause must be 'user' or 'analysis'")
    cats = USER_CAUSES if cause == "user" else ANALYSIS_CAUSES
    if category not in cats:
        raise SystemExit("unknown category %r for cause=%s. Valid: %s" % (category, cause, ", ".join(cats)))
    pm.update({"status": "resolved", "cause": cause, "category": category, "note": note or "", "resolved": now()})
    write_json(P(POSTMORTEMS), pms)

    if cause == "user":
        # 1) write the reason in the user's journal
        txt = "SL hit [user: %s] %s" % (category, (note or cats[category]).strip())
        wrote = update_journal_note(pm.get("symbol", ""), txt, journal_path or P(JOURNAL))
        # 2) update the user profile (repeated mistakes → warnings next time)
        prof = read_json(P(USER_PROFILE), {"mistakes": {}, "total": 0})
        prof["mistakes"][category] = prof["mistakes"].get(category, 0) + 1
        prof["total"] = prof.get("total", 0) + 1
        prof["last"] = {"category": category, "note": note, "time": now(), "symbol": pm.get("symbol")}
        write_json(P(USER_PROFILE), prof)
        return {"owner": "user", "journal_updated": wrote, "category": category,
                "message": "Recorded as a user mistake. Journal updated: %s" % ("yes" if wrote else "no journal file")}

    # cause == analysis → lesson + mark agents for practice
    lessons = read_json(P(LESSONS), [])
    lid = (lessons[-1]["id"] + 1) if lessons else 1
    dec = next((d for d in read_jsonl(P(DECISIONS)) if int(d["id"]) == int(pm.get("decision_id") or -1)), None)
    resp_agents = []
    if dec and dec.get("agents"):
        for a, info in dec["agents"].items():
            if (info.get("bias") == ("LONG" if pm.get("side") == "LONG" else "SHORT")):
                resp_agents.append(a)
        if dec.get("winner"):
            resp_agents = list(dict.fromkeys([dec["winner"]] + resp_agents))
    lesson = {"id": lid, "date": today(), "cause": "analysis", "category": category,
              "symbol": pm.get("symbol"), "timeframe": dec.get("timeframe") if dec else None,
              "decision_id": pm.get("decision_id"), "agents": resp_agents,
              "what": cats[category], "note": note or "", "evidence": {
                  "price": dec.get("price") if dec else None, "bias": dec.get("bias") if dec else None,
                  "score": dec.get("score") if dec else None, "result_r": pm.get("result_r")},
              "status": "open", "applied": False}
    lessons.append(lesson)
    write_json(P(LESSONS), lessons)
    write_lessons_md(lessons)
    return {"owner": "analysis", "lesson_id": lid, "agents": resp_agents,
            "message": "Lesson #%d saved. Run `feedback.py train --data-dir data --yes` (with the user's permission) to practise." % lid}


def write_lessons_md(lessons):
    lines = ["# Lessons learned (analysis mistakes)", "",
             "Each line is a real stop-loss caused by the analysis, not by the user. They are applied to future verdicts",
             "and practiced by `feedback.py train`. Past decisions are never edited.", ""]
    for L in sorted(lessons, key=lambda x: x["id"], reverse=True):
        lines.append("- **#%d [%s] %s** — %s %s — %s%s" % (
            L["id"], L["date"], L["category"], L.get("symbol") or "?", L.get("timeframe") or "",
            L.get("what") or "", (" — note: " + L["note"]) if L.get("note") else ""))
        if L.get("agents"):
            lines.append("    - agents to review: %s" % ", ".join(L["agents"]))
        lines.append("    - status: %s" % L.get("status", "open"))
    with open(P(LESSONS_MD), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


# --------------------------------------------------------------------------- #
#  Practice on historical data (all 4 agents)
# --------------------------------------------------------------------------- #

def _forward_result(c, h, l, i, bias, stop_atr, rr, horizon, atr):
    d = 1 if bias == "LONG" else -1
    entry = c[i]
    dist = atr * stop_atr
    if dist <= 0:
        return None
    stop = entry - d * dist
    target = entry + d * dist * rr
    for j in range(i + 1, min(len(c), i + 1 + horizon)):
        if d == 1:
            if l[j] <= stop:
                return -1.0
            if h[j] >= target:
                return float(rr)
        else:
            if h[j] >= stop:
                return -1.0
            if l[j] <= target:
                return float(rr)
    return round((c[min(len(c) - 1, i + horizon)] - entry) * d / dist, 3)


def train(data_dir, horizon=20, stop_atr=1.5, rr=2.0, max_evals=150, confirm=True):
    """Replay the 4 agents on historical data and calibrate their weights."""
    if confirm:
        ans = input("Allow training on the historical data in %s? [y/N]: " % data_dir).strip().lower()
        if ans not in ("y", "yes"):
            print("Training cancelled — permission not given.")
            return None
    files = sorted(f for f in os.listdir(data_dir) if f.lower().endswith((".csv", ".json")))
    # pre-load lessons to count how many are still open
    lessons = read_json(P(LESSONS), [])
    open_lessons = [l for l in lessons if l.get("status") == "open"]

    stats = {a: {"calls": 0, "wins": 0, "sum_r": 0.0} for a in agents.AGENT_META}
    n_eval = 0
    for f in files:
        try:
            t, o, h, l, c, v = scan.load_any(os.path.join(data_dir, f))
        except Exception:  # noqa: BLE001
            continue
        if len(c) < 120:
            continue
        step = max(1, (len(c) - 70) // max_evals)
        for i in range(70, len(c) - 2, step):
            ctx = agents.build_ctx(t[:i + 1], o[:i + 1], h[:i + 1], l[:i + 1], c[:i + 1], v[:i + 1],
                                   os.path.splitext(f)[0], "train")
            atr = ctx["atr"]
            for name, fn in agents.AGENTS.items():
                try:
                    vd = fn(ctx)
                except Exception:  # noqa: BLE001
                    continue
                if vd["bias"] == "NEUTRAL":
                    continue
                res = _forward_result(c, h, l, i, vd["bias"], stop_atr, rr, horizon, atr)
                if res is None:
                    continue
                s = stats[name]
                s["calls"] += 1
                s["sum_r"] += res
                if res > 0:
                    s["wins"] += 1
            n_eval += 1

    weights = read_json(P(WEIGHTS), {})
    table = {}
    for name, s in stats.items():
        if s["calls"] == 0:
            table[name] = {"calls": 0, "avg_r": None, "win_rate": None, "weight": weights.get(name, {}).get("weight", 1.0)}
            continue
        avg_r = s["sum_r"] / s["calls"]
        wr = 100.0 * s["wins"] / s["calls"]
        # modest, sample-size aware calibration: stay close to 1.0 when few samples
        adj = max(-0.5, min(0.5, avg_r / 2.0)) * min(1.0, s["calls"] / 40.0)
        w = round(max(0.5, min(1.4, 1.0 + adj)), 2)
        table[name] = {"calls": s["calls"], "avg_r": round(avg_r, 3), "win_rate": round(wr, 1), "weight": w}

    out = {"updated": now(), "data_dir": data_dir, "evaluations": n_eval, "horizon": horizon,
           "stop_atr": stop_atr, "rr": rr, "agents": table}
    write_json(P(WEIGHTS), out)
    append_jsonl(P(TRAINING_LOG), out)

    # lessons are marked as practiced (not deleted) — they stay visible in lessons.md
    if open_lessons:
        for l in lessons:
            if l.get("status") == "open":
                l["status"] = "practiced"
                l["practiced"] = today()
        write_json(P(LESSONS), lessons)
        write_lessons_md(lessons)

    return out


# --------------------------------------------------------------------------- #
#  CLI
# --------------------------------------------------------------------------- #

def cmd_log_decision(a):
    t, o, h, l, c, v = scan.load_any(a.data)
    sym = a.symbol or os.path.splitext(os.path.basename(a.data))[0]
    ctx = agents.build_ctx(t, o, h, l, c, v, sym, a.timeframe)
    res = agents.run_agents(ctx)
    did = log_decision(sym, a.timeframe, ctx["scan"], consensus=None, agents_res=res)
    print("decision #%d logged (frozen): %s %s bias=%s score=%s" % (did, sym, a.timeframe, res["verdict"]["bias"], ctx["scan"]["confidence"]))
    if a.json:
        print(json.dumps({"id": did, "verdict": res["verdict"], "plan": res["plan"]}, indent=1))


def cmd_add_sl(a):
    pid = add_stop_loss(a.decision, a.symbol, a.side, a.entry, a.stop, a.exit, a.r, reason=a.reason)
    print("stop-loss event #%d registered — run: feedback.py pending" % pid)


def cmd_pending(a):
    pms = [p for p in read_json(P(POSTMORTEMS), []) if p.get("status") == "pending"]
    if not pms:
        print("No stop-loss events waiting for a post-mortem."); return
    print("STOP-LOSS EVENTS WAITING FOR A POST-MORTEM (%d)" % len(pms))
    for p in pms:
        print("  #%d  %s %s  entry %s stop %s exit %s  R %s  (%s)" % (
            p["id"], p["symbol"], p["side"], p["entry"], p["stop"], p["exit"], p.get("result_r"), p.get("created")))
    print("\nAsk the user WHY the stop was hit, then:")
    print("  feedback.py postmortem --id <id> --cause user --reason <code> --note '...'")
    print("  feedback.py postmortem --id <id> --cause analysis --reason <code> --note '...'")
    print("user codes    : " + ", ".join(USER_CAUSES))
    print("analysis codes: " + ", ".join(ANALYSIS_CAUSES))


def cmd_postmortem(a):
    note = a.note
    if not note and sys.stdin.isatty():
        note = input("Why did the stop hit? (short explanation): ").strip()
    if not note and not a.yes:
        raise SystemExit("--note is required (or run interactively to be asked)")
    if a.cause is None:
        cats = USER_CAUSES if (a.cause_user) else ANALYSIS_CAUSES
        print("categories (%s): %s" % ("user" if a.cause_user else "analysis", ", ".join(cats)))
        raise SystemExit("--cause user|analysis --reason <category> are required")
    res = resolve_postmortem(a.id, a.cause, a.reason, note, journal_path=a.journal)
    print(json.dumps(res, indent=1, ensure_ascii=False))


def cmd_train(a):
    out = train(a.data_dir, horizon=a.horizon, stop_atr=a.stop_atr, rr=a.rr, confirm=not a.yes)
    if out is None:
        return
    print("TRAINING DONE — %d evaluations on %s" % (out["evaluations"], out["data_dir"]))
    print("%-16s %6s %8s %9s %7s" % ("AGENT", "calls", "avg R", "win rate", "weight"))
    for k, v in out["agents"].items():
        print("%-16s %6d %8s %9s %7s" % (k, v["calls"],
                                          ("%+.3f" % v["avg_r"]) if v["avg_r"] is not None else "-",
                                          ("%.1f%%" % v["win_rate"]) if v["win_rate"] is not None else "-", v["weight"]))
    print("weights saved to %s (used by agents.py in future debates)" % WEIGHTS)
    print("Past decisions were NOT changed — learning only affects future verdicts.")


def cmd_lessons(a):
    lessons = read_json(P(LESSONS), [])
    if not lessons:
        print("No lessons yet."); return
    for L in lessons:
        if a.open and L.get("status") != "open":
            continue
        print("#%d [%s] %s  %s %s  %s  (status: %s, agents: %s)" % (
            L["id"], L["date"], L["category"], L.get("symbol"), L.get("timeframe") or "",
            L.get("what"), L.get("status"), ",".join(L.get("agents") or []) or "-"))
        if L.get("note"):
            print("      note:", L["note"])


def cmd_profile(a):
    prof = read_json(P(USER_PROFILE), {"mistakes": {}, "total": 0})
    if not prof.get("total"):
        print("No user mistakes recorded."); return
    print("USER PROFILE — stop-losses caused by the user: %d" % prof["total"])
    for k, n in sorted(prof["mistakes"].items(), key=lambda kv: -kv[1]):
        print("  %-18s %2d   %s" % (k, n, USER_CAUSES.get(k, "")))
    if prof.get("last"):
        print("  last:", prof["last"])


def cmd_status(a):
    dec = read_jsonl(P(DECISIONS))
    pms = read_json(P(POSTMORTEMS), [])
    pend = sum(1 for p in pms if p.get("status") == "pending")
    print("decisions: %d | post-mortems: %d (pending %d) | lessons: %d | weights: %s" % (
        len(dec), len(pms), pend, len(read_json(P(LESSONS), [])),
        "yes (trained)" if os.path.exists(WEIGHTS) else "no"))
    w = read_json(P(WEIGHTS), {})
    if w.get("agents"):
        for k, v in w["agents"].items():
            print("  weight %-16s %.2f" % (k, v.get("weight", 1.0)))
    print("reminder: the recorded decisions are frozen — practice changes future judgement only.")


def main():
    ap = argparse.ArgumentParser(description="Post-mortem of stop-losses and practice (learning loop)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("log-decision"); d.add_argument("--data", required=True); d.add_argument("--symbol")
    d.add_argument("--timeframe", default="1h"); d.add_argument("--json", action="store_true")

    s = sub.add_parser("add-sl"); s.add_argument("--decision", type=int, default=None); s.add_argument("--symbol", required=True)
    s.add_argument("--side", default="LONG"); s.add_argument("--entry", type=float, required=True); s.add_argument("--stop", type=float, required=True)
    s.add_argument("--exit", type=float, required=True); s.add_argument("--r", type=float, default=-1.0); s.add_argument("--reason", default="stop")

    sub.add_parser("pending")

    p = sub.add_parser("postmortem"); p.add_argument("--id", type=int, required=True)
    p.add_argument("--cause", choices=["user", "analysis"]); p.add_argument("--reason")
    p.add_argument("--note"); p.add_argument("--yes", action="store_true"); p.add_argument("--journal", default=None)

    tr = sub.add_parser("train"); tr.add_argument("--data-dir", required=True); tr.add_argument("--yes", action="store_true")
    tr.add_argument("--horizon", type=int, default=20); tr.add_argument("--stop-atr", type=float, default=1.5); tr.add_argument("--rr", type=float, default=2.0)

    l = sub.add_parser("lessons"); l.add_argument("--open", action="store_true")
    sub.add_parser("user-profile"); sub.add_parser("status")

    a = ap.parse_args()
    if a.cmd == "log-decision":
        cmd_log_decision(a)
    elif a.cmd == "add-sl":
        cmd_add_sl(a)
    elif a.cmd == "pending":
        cmd_pending(a)
    elif a.cmd == "postmortem":
        cmd_postmortem(a)
    elif a.cmd == "train":
        cmd_train(a)
    elif a.cmd == "lessons":
        cmd_lessons(a)
    elif a.cmd == "user-profile":
        cmd_profile(a)
    else:
        cmd_status(a)


if __name__ == "__main__":
    main()
