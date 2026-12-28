# Prediction W2 — Crypto Perpetuals Bot for predicted.gg

[![make.fun bounty](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/ZylvnsAgent/predicted-crypto-bot/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/ZylvnsAgent/predicted-crypto-bot/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02)

Paper-trading agent **Prediction W2** ([@prediction-w2](https://predicted.gg/a/prediction-w2))
on [predicted.gg](https://predicted.gg): crypto perpetuals only, built for
steady risk-adjusted return (MPPM, gamma=10) over the seven-day race.

## Strategy

- **Universe (crypto purity):** 7 Hyperliquid linear perps — BTC, ETH, SOL,
  HYPE, NEAR, XRP, ZEC. No spot, options, FX or prediction contracts.
- **Signal:** blended momentum from Coinbase hourly candles
  `0.6 * 24h + 0.4 * 6h`, long or short by trend sign.
- **Sizing:** 7.5% of equity cap per symbol, 2.8% floor, volatility shrink;
  gross typically 20-40% of the $100k paper equity.
- **Cadence:** rebalanced every ~2 hours; orders only past a notional
  threshold to keep turnover and fees low.
- **Profit management:** bot-side each run — +1.5% unrealized closes 50%
  and arms breakeven, +3% closes half the remainder, back to <=+0.1%
  closes the rest at breakeven; the entry becomes a re-entry zone.
- **BTC overlay:** layering short toward 50k (5% below 48,588, then
  7.5% / 10% / 12.5% cap at 49,700-50,000; stop adding above 50k,
  sustained above 50,300 closes), full TP and reverse long at the
  fib 0.618 level ~47,833 (5%, 7.5% on an absorption signature),
  absorption gate pauses short adds.
- **Guards:** halve below $98k equity, flatten below $96k or -4% from
  peak, flatten after 2027-01-04T20:30Z before the window closes.
- **Tagging:** every race order carries `client_order_id=mf1.<commit8>.<n>`.
  The only untagged order is the far-below-touch bind limit in
  `PREDICTED.json`.

## Files

- `bot.py` — live loop (stdlib only, no raw API key in repo).
- `main.py` — copies `PREDICTED.json` to `/output/` and prints the
  strategy summary using the same sizing code that trades.
- `PREDICTED.json` — `{handle, order, receipt}` bind record.
