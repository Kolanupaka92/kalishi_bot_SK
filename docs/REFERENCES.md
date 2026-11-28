# Reference repositories

These are open-source Kalshi bots we studied (shallow-cloned and read on 2026-11-28;
none were run). We borrow **ideas**, not code. Four of them are MIT-licensed, so any
code we adapt later must keep their copyright notice. Two have no license file, so we
take ideas only from those.

| Repo | Lang / license | Last commit | Relevance to us |
|---|---|---|---|
| [ryanfrigo/kalshi-ai-trading-bot](https://github.com/ryanfrigo/kalshi-ai-trading-bot) | Python, MIT | 2026-11 | **High**: risk governor, edge measurement, websocket robustness |
| [Viprasol-Tech/kalshi-trading-bot](https://github.com/Viprasol-Tech/kalshi-trading-bot) | Python, MIT | 2026-11 | **High**: clean structure, websocket auth, fractional-Kelly sizing, backtester |
| [OctagonAI/kalshi-trading-bot-cli](https://github.com/OctagonAI/kalshi-trading-bot-cli) | TypeScript, MIT | 2026-10 | Medium: multi-check risk gate design |
| [CarlosIbCu/polymarket-kalshi-btc-arbitrage-bot](https://github.com/CarlosIbCu/polymarket-kalshi-btc-arbitrage-bot) | Python, MIT | 2026-05 | Medium: a Polymarket BTC price as a cross-check signal |
| [suislanchez/polymarket-kalshi-weather-bot](https://github.com/suislanchez/polymarket-kalshi-weather-bot) | Python, no license | 2026-03 | Low: Kelly fraction 0.15 + cap (ideas only) |
| [yllvar/Kalshi-Quant-TeleBot](https://github.com/yllvar/Kalshi-Quant-TeleBot) | Python + JS, no license | 2026-01 | Low: Telegram alerts idea (ideas only) |

## What we are adopting

### Risk manager (from ryanfrigo `src/risk/risk_governor.py`, Octagon `src/risk/gate.ts`)
- **Fail closed.** If the saved risk state is missing or corrupt, the bot halts instead of
  resetting to a clean slate. A crash or restart must never reset the daily loss.
- **Atomic state writes** (write to a temp file, then rename), so a crash mid-write can't
  corrupt the state.
- **Manual halt flag file.** Creating `data/runtime/TRADING_HALTED` stops all new entries
  at once. That gives you an emergency stop from any terminal.
- **Reduce-only exits stay allowed when halted.** After the daily limit trips, the bot can
  still *sell* positions it holds to cut losses, but it can't open new ones. The kill-switch
  (−$45) blocks everything.
- **Check-list result.** Every pre-trade check returns `{name, passed, reason}` and all
  results are logged. That makes it obvious *why* a trade was skipped.
- **Audit log** (`governor_audit.jsonl`) of every halt and resume.

Our gate's checks: per-market $4, total open $18, daily loss $18 (realized + open),
kill-switch $45, manual halt, stale data, max spread, min depth, time-to-close window,
max orders per window.

### Position sizing (from Viprasol `risk/manager.py`, suislanchez `core/signals.py`)
- **Fractional Kelly** for a binary contract: `f = (p_model − price) / (1 − price)`, using
  **quarter-Kelly**, with the price *including fees*.
- Then clamp the stake to our hard caps: **skip** if the stake is below $2 (the edge is too
  small to be worth fees), and **cap** it at $4.
- Example: model 55% vs. price 50¢ on $100 gives f = 0.10, quarter-Kelly = 2.5%, so a
  $2.50 stake, which lands inside our $2–4 band.

### Edge measurement (from ryanfrigo `src/agent/edge.py`)
This is the most important idea for us. Use it to decide when, or whether, to go live:
- **Brier score / log loss** of our probabilities against outcomes (is the model calibrated?).
- **`edge_vs_book = realized win rate − mean entry price`.** Did we beat the price we paid?
  ~0 means the market was right and we have no edge.
- **Refuse to claim edge on small samples.** They use n<10; we'll require **n ≥ 200 paper
  trades** before Phase 2 live trading, since 15-minute bets are noisy.
- Only count trades that settled *after* entry (no look-ahead).

### WebSocket (from ryanfrigo `src/clients/kalshi_ws.py`, Viprasol `exchange/websocket.py`)
- Auth headers go on the **handshake**, signed with `GET` + `/trade-api/ws/v2`.
- `orderbook_delta` messages carry a per-subscription `seq`. **On a sequence gap, discard
  the local book and wait for a fresh snapshot**, and never trade on a book with a gap.
- Reconnect with exponential backoff, then resubscribe. Sequence state resets on reconnect.

### Paper trading log (from ryanfrigo `src/paper/tracker.py`)
- SQLite table of every signal and trade: entry price, model probability, reasoning,
  outcome, P&L and settlement time. It feeds the edge report.

### Cross-market signal (from CarlosIbCu `arbitrage_bot.py`)
- Polymarket also lists short-horizon BTC up/down markets. Its price can be a **read-only
  input** to our model (a second opinion on the probability), not an arbitrage. See the caveats below.

## Pitfalls seen in these repos (we avoid them)
- **Optimistic paper fills.** Viprasol's backtester fills instantly at the quoted price.
  Ours fills only against real book depth, and resting orders fill only when the price
  trades through them.
- **"Risk-free" arbitrage that ignores fees and settlement sources.** CarlosIbCu checks
  `cost < $1.00` with no fees. Kalshi settles on CF Benchmarks BRTI while Polymarket uses a
  different price source, so the strikes and outcomes can differ. It is not risk-free.
- **Kelly with a minimum size floor.** yllvar sizes at least 1–2% even with no edge, and its
  formula isn't true Kelly. We size zero when there is no edge after fees.
- **Limits defined but not enforced.** ryanfrigo's own notes say their settings had loss limits
  that were never checked in the order path, which is why they built the governor. Our risk
  manager is a mandatory gate, with tests proving every order passes through it.
- **Legacy integer-cent fields.** Several repos read `yes_ask` in cents. Kalshi now sends
  `*_dollars` / `*_fp` strings. We parse those, with a legacy fallback.
