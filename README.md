# kalshi-btc-bot

A risk-first trading bot for Kalshi's 15-minute Bitcoin markets (series `KXBTC15M`).

> **Status: Phase 1, milestone 1. Paper trading only.** Live trading and production
> order placement are blocked in code (`BOT_MODE=live` or `KALSHI_TRADING_ENV=prod`
> fails at startup).

## How the market settles

Each window is one YES/NO contract. It resolves **YES** if the simple average of the
60 seconds of CF Benchmarks BRTI before the close is **at least** the 60-second average
before the open (ties count as YES). The opening average is published as the market's
strike (`floor_strike`, the "target"). A winning contract pays $1 and a losing one pays $0.

## Hard risk limits (defaults, all set in `.env`)

| Limit | Default | Effect |
|---|---|---|
| `RISK_MAX_RISK_PER_MARKET` | $4 | max loss in one 15-min market (cost + fees) |
| `RISK_MAX_TOTAL_AT_RISK` | $18 | max total open risk |
| `RISK_DAILY_LOSS_LIMIT` | $18 | stop for the day (realized + open losses) |
| `RISK_KILL_SWITCH_LOSS` | $45 | stop everything, needs a manual reset |
| `RISK_DAILY_RESET_TZ` | America/Chicago | the trading day starts at local midnight |

The config refuses to start if the limits contradict each other (for example, a per-market
cap larger than the total cap).

## Architecture (Phase 1)

```
src/kbot/
  config.py          settings from env vars, risk limit validation, Phase 1 safety guards
  fees.py            Kalshi fee formula, rounded up to the cent (deliberately conservative)
  logging_setup.py   console logs + logs/bot.jsonl
  kalshi/
    auth.py          request signing (RSA-PSS or Ed25519)
    client.py        async REST client: retries, rate limiting, markets, order book, balance
    models.py        Market and OrderBook (bids only -> implied asks, spread, depth, imbalance)
  market/
    discovery.py     finds the window that is live right now
scripts/
  check_auth.py      test your demo API key
  show_market.py     show the live market and order book
```

**Two environments at once.** Orders and authentication go to **demo**
(`KALSHI_TRADING_ENV`). Market data is read from **production's public endpoints**
(`KALSHI_MARKET_DATA_ENV`), because demo order books are thin and unrealistic. Paper
fills will be simulated against that real book.

## Setup

```bash
git clone https://github.com/<you>/kalshi-btc-bot.git
cd kalshi-btc-bot
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
cp .env.example .env
```

### Create a demo API key
1. Sign up at https://demo.kalshi.co (separate from your real account).
2. Go to Account → API Keys → create a key. Save the **key ID** and download the **private key file**.
3. Put the key file at `./secrets/kalshi-demo.key`. The `secrets/` folder is git-ignored.
4. In `.env`, set `KALSHI_DEMO_API_KEY_ID=<your key id>`.

## Test it

```bash
pytest                                  # unit tests, no network needed
python scripts/check_auth.py            # should print "OK - authenticated. Demo balance: $..."
python scripts/show_market.py           # live KXBTC15M window + order book
python scripts/show_market.py --watch 5 # refresh every 5s; watch it roll to the next window
```

Note: Kalshi pauses trading for weekly maintenance (3–5 AM ET). During that window no
market will be live.

## Roadmap

- [x] Config, risk settings, auth, REST client, market discovery, order book, fees
- [ ] Risk manager: pre-trade gate with per-check reasons, persisted state (fail closed,
      atomic writes), manual halt file, reduce-only exits when halted, kill-switch latch
- [ ] BTC spot feed (Coinbase websocket) + realized volatility
- [ ] Signal: probability of finishing above the strike, plus momentum/imbalance tilt, EV after fees
- [ ] Sizing: quarter-Kelly on the fee-adjusted price, skip below $2, cap at $4
- [ ] Paper fill engine (conservative fills against the real book, fees, settlement) + SQLite trade log
- [ ] Edge report: Brier score, edge vs. book; no live trading before 200+ paper trades
- [ ] Kalshi websocket order book (sequence-gap detection, snapshot resync, reconnect)
- [ ] Phase 2: better model (optional Polymarket cross-check), live trading on demo, then production

Design ideas borrowed from other open-source Kalshi bots are documented in
[docs/REFERENCES.md](docs/REFERENCES.md).

## Disclaimer

For education and experimentation. Trading event contracts can lose your whole stake.
