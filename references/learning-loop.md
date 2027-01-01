# Learning loop — stop-loss post-mortems and practice

The skill improves with every conversation and every stop-loss. The loop has three parts:

```
decision (frozen snapshot) → stop-loss occurs → ask the user WHY →
    user fault      → journal entry + user profile (repeated mistakes are warned about)
    analysis fault  → lesson recorded → (with the user's permission) practice on old data →
                       agent weights calibrated → future debates are better
```

**Rule — no hindsight:** every decision is stored in an append-only `decisions.jsonl` with
`"frozen": true` (price, bias, score, plan, the four agents' verdicts, a hash of the data).
Learning updates *future* judgement only; a recorded decision is never rewritten after the
outcome is known. After training, the old decisions still show what was decided at that time.

## Files (in the working folder)

| File | What |
|---|---|
| `decisions.jsonl` | append-only frozen decision snapshots |
| `postmortems.json` | stop-loss events: pending → resolved (cause, category, note) |
| `lessons.json`, `lessons.md` | analysis mistakes as lessons (with the responsible agents) |
| `agent_weights.json` | per-agent calibration weights used by `agents.py` (after training) |
| `training_log.jsonl` | every practice run (evaluations, per-agent avg R / win rate / weight) |
| `user_profile.json` | the user's repeated mistakes (top list → warnings) |
| `trades.csv` | the journal — the stop-loss reason is appended to the trade's `note` |

## Step 1 — a stop-loss happens

The bot creates the post-mortem automatically when a position closes on its stop
(`budget: … STILL HIT — post-mortem #N pending`). Manual trades:

```bash
python3 scripts/feedback.py log-decision --data data/BTCUSDT.csv --symbol BTCUSDT --timeframe 1h
python3 scripts/feedback.py add-sl --decision 1 --symbol BTCUSDT --side LONG --entry 63500 --stop 62900 --exit 62880 --r -1.0
python3 scripts/feedback.py pending
```

## Step 2 — ask the user why the stop was hit

This is a **conversation step**: ask the user in plain words, e.g.
«چرا استاپ خورد؟ واردشدن دیر بود، استاپ را جابجا کردی، خبر بود، یا تحلیل اشتباه بود؟»
Then classify the answer.

| User fault codes | Analysis fault codes |
|---|---|
| `late_entry` · `chased` · `moved_stop` · `ignored_plan` · `oversize` · `news_trade` · `no_confirmation` · `revenge` · `fomo` · `early_exit` · `other_user` | `wrong_bias` · `bad_zone` · `weak_confirmation` · `ignored_htf_conflict` · `stop_too_tight` · `target_unrealistic` · `missed_news_filter` · `structure_misread` · `regime_mismatch` · `late_call` · `other_analysis` |

```bash
# the user's mistake → written in the journal + user profile
python3 scripts/feedback.py postmortem --id 1 --cause user --reason chased --note "entered 2% above the zone"

# the analysis' mistake → lesson + agents flagged for practice
python3 scripts/feedback.py postmortem --id 2 --cause analysis --reason stop_too_tight --note "stop inside noise"
```

What happens:
- **user** → journal `note` gets `SL hit [user: chased] entered 2% above the zone`; `user_profile.json`
  counts the category. Before the next signal, mention the most frequent user mistake
  (`feedback.py user-profile`) as a reminder.
- **analysis** → a lesson is added to `lessons.json` + `lessons.md` with the responsible agents
  (the debate winner and any agent that was on the wrong side).

## Step 3 — practice ("train") — only with the user's permission

When the user says «تمرین کن» (or "practise / train / learn from mistakes"):

1. **Ask for permission first**: «اجازه میدهید روی دادههای قدیمی تمرین کنم؟»
   The CLI does the same: `feedback.py train --data-dir data` (without `--yes`) prints
   `Allow training on the historical data in data? [y/N]` and cancels unless the answer is yes.
2. Run it (with permission):

```bash
python3 scripts/feedback.py train --data-dir data --yes
# options: --horizon 20 --stop-atr 1.5 --rr 2.0
```

What the training does (all four agents at once):
- replays every agent on **old data** (up to 150 evaluations per file, starting after 70 bars),
- simulates each non-neutral call forward: entry at the close, stop = 1.5 ATR, target = 2R, stop-first rule,
- measures **calls, average R, win rate** per agent,
- writes a calibrated weight per agent (`0.5 – 1.4`, sample-size aware) to `agent_weights.json`,
- marks open lessons as `practiced` (they stay visible in `lessons.md`),
- logs everything to `training_log.jsonl` and **does not touch** any recorded decision.

`agents.py` reads `agent_weights.json` (from the working folder or `AGENT_WEIGHTS` env) and multiplies each
agent's confidence by its weight in the judge step of every future debate. The report shows
`(trained weight 1.31)` next to the winner.

## Useful commands

```bash
python3 scripts/feedback.py pending         # stop-losses waiting for a post-mortem (codes listed)
python3 scripts/feedback.py lessons         # all lessons (--open only the not-practiced ones)
python3 scripts/feedback.py user-profile    # the user's repeated mistakes
python3 scripts/feedback.py status          # decisions / post-mortems / lessons / weights
```

## How the assistant should behave

- On every stop-loss: ask the user why — never assume. Classify as user or analysis honestly
  (if the user followed the plan and the level failed → **analysis**).
- If the user says the analysis was wrong → record the lesson and offer practice; do not argue.
- If the user asks to practise → ask permission, then run `train`; afterwards summarise what changed
  (which agent got heavier/lighter) and remind that past decisions are unchanged.
- If the same user mistake repeats → say it explicitly before the next trade ("last 3 SLs: chasing").
- Never present the learning loop as a guarantee of profit.
