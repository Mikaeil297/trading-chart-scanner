# Operations: guardrails, reports, notifications, data hygiene, tests

## `risk_engine.py` — is trading still allowed today?

```bash
python3 scripts/risk_engine.py check --journal trades.csv --config bot_config.json
python3 scripts/risk_engine.py check --journal trades.csv --json
python3 scripts/risk_engine.py killswitch --broker paper --state paper_state.json
python3 scripts/risk_engine.py killswitch --broker mt5
python3 scripts/risk_engine.py ladder --equity 8500 --peak 10000
```

Checks: daily loss limit (−2R default), weekly limit (−5R), max trades/day (overtrading), revenge trades
(new trade within 30 min after a loss), 3 consecutive losses cool-down, trades without a stop loss,
R:R below the minimum in the journal, drawdown ladder (−5 % ×0.75, −10 % ×0.5, −15 % stop & review, −20 % stop).
Exit code 0 = allowed, 1 = blocked. `killswitch` closes every open position on the chosen broker.

## `report.py` — HTML report / dashboard

```bash
python3 scripts/report.py --journal trades.csv --out report.html --title "Weekly review"
python3 scripts/report.py --journal trades.csv --positions positions.json --out dashboard.html
```

Self-contained HTML: KPI cards (trades, win rate, avg R, total R, PF, max DD), equity curve (SVG),
R-multiple histogram, tables by strategy and by symbol, optional open positions, last trades.

## `notify.py` — Telegram / Discord / Slack / email

```bash
python3 scripts/notify.py --telegram-token T --telegram-chat C --message "BTCUSDT LONG 63500 SL 62900"
python3 scripts/notify.py --discord-webhook URL --message "…"
python3 scripts/notify.py --slack-webhook URL --message "…"
echo "report" | python3 scripts/notify.py --email-to you@x.com --smtp-host smtp.x.com --smtp-user u --smtp-pass p
```

Env vars: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DISCORD_WEBHOOK_URL`, `SLACK_WEBHOOK_URL`, `SMTP_HOST`,
`SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `EMAIL_TO`.

## `validate_data.py` — data hygiene before analysis

```bash
python3 scripts/validate_data.py data/BTCUSDT.csv --tf 1h
```

Checks: parseable rows, bad OHLC (high < max(open, close) …), non-positive prices, negative/zero volume,
duplicate or backwards timestamps, gaps larger than the timeframe. Exit code 1 on errors.
Run it when a file comes from a new source (broker export, TradingView CSV, scraped data).

## `datastore.py` — SQLite candle cache

```bash
python3 scripts/datastore.py --db market.db init
python3 scripts/datastore.py --db market.db ingest data/BTCUSDT.csv --symbol BTCUSDT --tf 1h
python3 scripts/datastore.py --db market.db list
python3 scripts/datastore.py --db market.db export --symbol BTCUSDT --tf 1h --out data/BTCUSDT.csv
```

One store shared by the scanner, the bot and the backtester; `INSERT OR REPLACE` makes re-ingesting safe.

## Tests & container

```bash
python3 -m unittest discover -s tests -v      # 12 unit tests (indicators, scanner, strategies, agents, backtest, portfolio, datastore, validation)
docker build -t trading-chart-scanner .
docker run --rm -v "$PWD/data:/data" trading-chart-scanner python3 scan.py /data/BTCUSDT.csv --symbol BTCUSDT
```

## Daily / weekly routine

| When | Command |
|---|---|
| Before any trade | `risk_engine.py check` → allowed? `capital.py size` → size |
| During the day | `bot.py` log / `broker.py positions` |
| After a loss | `journal.py add …` then `risk_engine.py check` again |
| Weekly | `journal.py stats`, `report.py`, `portfolio.py weights/var` |
| Monthly | `backtest_pro.py --folds`, `optimize.py` re-check, `portfolio.py stress` |
