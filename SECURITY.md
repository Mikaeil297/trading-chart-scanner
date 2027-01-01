# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 4.x | ✅ |
| < 4.0 | ❌ |

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Contact the maintainer privately via GitHub
(the "Report a vulnerability" button in the Security tab, or a direct message to **mikaeil297**).
You can expect an initial reply within a few days.

## Handling credentials (important for users)

This skill can connect to brokers and messaging services. Treat these rules as mandatory:

- **Never commit** API keys, MT5 passwords, Telegram/Discord tokens or webhook secrets.
  Use environment variables (`MT5_LOGIN`, `MT5_PASSWORD`, `MT5_SERVER`, `TELEGRAM_BOT_TOKEN`,
  `DISCORD_WEBHOOK_URL`, …).
- `.gitignore` already excludes runtime state files (`paper_state.json`, `trades.csv`, `decisions.jsonl`,
  `agent_weights.json`, …). Keep it that way.
- The TradingView webhook secret (`--secret`) is the only thing that authorises orders — make it long and
  random, keep the receiver behind HTTPS, and rotate it if it leaks.
- Start any automation with `dry_run: true`, then the **paper** broker, then a **demo** account.
- Deploy keys / tokens used for publishing should be removed right after use.

## Scope

In scope: code execution issues in the scripts, unsafe defaults, webhook authentication weaknesses,
path traversal in file-processing helpers. Out of scope: market losses (this is educational software),
third-party broker or exchange outages, and issues in data you feed the tools.
