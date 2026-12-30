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
  sustained above 50,300 closes; absorption gate pauses short
  adds), full TP of the short at the fib 0.618 level ~47,833 into
  the lower POI approach, then flat — no blind reverse long. The
  reverse long (~5%, 7.5% on absorption, 2.5% half-size cap until
  FOMC Minutes Thu 2026-12-31 02:00 WIB pass) opens only after the
  POI 46,100–47,499 is tested AND a reversal pattern confirms on
  completed Coinbase hourly candles (double bottom: two swing lows
  within ~0.5% in ~72h, close reclaiming the neckline; or a
  quasimodo proxy: lower low, higher high, higher low holding
  at/above the POI bottom, close reclaiming above 47,500 — a
  mechanical proxy, not visual chart reading). An hourly close
  below 46,100 invalidates the bounce outlook until a reclaim above
  47,500 with a fresh pattern.
- **Volatility-regime filter:** markets cycle compression ->
  expansion -> distribution -> compression. In compression (narrow
  box, ATR flat/low, Bollinger Bandwidth squeezed) breakout systems
  have negative expectancy: pokes outside the range get absorbed
  and pulled back to the mean (fakeout traps). Mechanical proxy on
  Coinbase hourly BTC: compression when ATR(14) < 0.85x its ~14d
  median AND Bollinger Bandwidth (20,2) below the 25th percentile
  of ~14d (calibrated 2026-12-30: ATR ratio 0.805, bandwidth 6th
  percentile). In compression, alts never open/flip/add on momentum;
  legacy positions keep TP/BE and trims only, and new entries are
  range-extreme fades from flat (own 72h range top/bottom 10%,
  floor 2.8% equity, midpoint target, hourly close outside the
  range invalidates) or stay flat mid-range. The BTC layer/POI plan
  is already mean-reversion and is kept as is. Regime readings
  are logged every run.
- **Regime-shift state machine:** fading a real volatility
  expansion is the fastest way to blow the account, but a fakeout
  must not flip the playbook. Compression bounds (48h high/low,
  frozen in state) break only on three aligned confirmations on a
  completed hourly candle: ATR and bandwidth both rising vs 6h
  ago and exited their squeeze thresholds, candle body close
  decisively outside the range (0.1% buffer, wick pokes never
  count), and spot volume >= 1.5x its ~14d median (Coinbase
  hourly proxy). Confirmed expansion kills mean-reversion
  immediately (alt fades closed, no new fades) but momentum
  entries wait for a shallow retest of the broken boundary
  (within 0.5%, hourly close holding) or trend continuation
  >=12h later -- never chase the first candle; a close back
  inside before any retest is a failed breakout, back to
  compression. Expansion never opens/flips against its
  direction; re-compression (ATR ratio < 0.80, bandwidth < 20th
  percentile) restores compression rules. In confirmed upside
  expansion the BTC layering short never adds (hold/TP only);
  downside expansion leaves the POI pattern gate unchanged.
  State and the three confirmation readings are logged per run.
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
