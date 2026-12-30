"""Prediction W2: crypto perpetuals bot for predicted.gg (make.fun week 02).

Momentum across 7 Hyperliquid perps (BTC/ETH/SOL/HYPE/NEAR/XRP/ZEC),
7.5% equity cap per symbol, 2.8% floor, gross roughly 20-40%.
Profit management bot-side each run: partial TP 50% at +1.5% unrealized
with breakeven armed, half the remainder at +3%, BE close at <=+0.1%
with entry-zone re-entry. BTC overlay: layering short toward 50k
(5% <48,588 / 7.5% / 10% / 12.5% cap at 49,700-50,000, stop adding
above 50k, sustained >50,300 closes), full TP of the short at the
fib 0.618 level ~47,833 into the POI approach, then flat -- NO blind
reverse long (owner outlook 2026-12-30). Reverse long (~5%, 7.5% on
absorption, 2.5% half-size cap until FOMC Minutes Thu 2026-12-31
02:00 WIB pass) only after the lower POI 46,100-47,499 is tested AND
a reversal pattern confirms on completed Coinbase hourly candles
(double bottom / quasimodo proxy, mechanical -- see
reversal_pattern). Hourly CLOSE below 46,100 invalidates the bounce
outlook until a reclaim above 47,500 with a fresh pattern.
Absorption gate pauses short adds.
Volatility-regime filter (owner education 2026-12-30, Cryptocium
"Compression" playbook): in compression (narrow box, ATR flat/low,
Bollinger Bandwidth squeezed) breakout systems have negative
expectancy -- pokes outside the range are absorbed and pulled back
to the mean (fakeout traps). Mechanical proxy on Coinbase hourly
BTC: COMPRESSION when ATR(14) < 0.85x its ~14d median AND Bollinger
Bandwidth (20,2) below the 25th percentile of ~14d (calibrated
2026-12-30: ATR ratio 0.805, bandwidth 6th percentile). In
compression alts may not open/flip/add on momentum; legacy positions
keep TP/BE and trims only; new entries are range-extreme fades from
flat (own 72h range top/bottom 10%, floor 2.8% equity, midpoint
target, hourly-close-outside-range invalidation) or stay flat
mid-range. BTC layering/POI plan is already mean-reversion, kept.
Expansion resumes momentum unchanged. Regime logged every run;
candle-read failure = unknown regime, momentum kept (fail-open).
Drawdown guard halves below $98k, flattens below $96k / -4% peak.
Flattens after 2027-01-04T20:30Z (window closes 21:54Z).
Orders tagged mf1.<commit8>.<n>; never sends position_effect.
The raw API key never appears here: a local connector helper attaches
a surrogate credential swapped in only for predicted.gg.
"""
import json
import math
import os
import statistics
import subprocess
import time
import urllib.request
from datetime import datetime, timezone

HELPER = os.path.expanduser(
    "~/workspace/custom-connectors/custom.predicted-crypto/bin/api.py")
PROVIDER = "custom.predicted-crypto"
WORKDIR = os.path.expanduser("~/workspace/makefun/predicted-crypto/work")
STATE_PATH = os.path.join(WORKDIR, "state.json")
LOG_PATH = os.path.join(WORKDIR, "bot.log")

UNIVERSE = {  # base: (symbol, qty decimals)
    "BTC": ("BTC-PERP.HYPERLIQUID", 5),
    "ETH": ("ETH-PERP.HYPERLIQUID", 4),
    "SOL": ("SOL-PERP.HYPERLIQUID", 2),
    "HYPE": ("HYPE-PERP.HYPERLIQUID", 2),
    "NEAR": ("NEAR-PERP.HYPERLIQUID", 1),
    "XRP": ("XRP-PERP.HYPERLIQUID", 0),
    "ZEC": ("ZEC-PERP.HYPERLIQUID", 2),
}
MAX_WEIGHT = 0.075
MIN_WEIGHT = 0.028
FLATTEN_AFTER = "2027-01-04T20:30:00Z"
FIB_TP = 47833.0
POI2_LO = 46100.0           # lower POI bottom (461xx)
POI2_HI = 47499.0           # lower POI top (474xx)
POI2_RECLAIM = 47500.0
FOMC_MINUTES_TS = 1798657200  # 2026-12-30T19:00Z = Thu 02:00 WIB
REV_WEIGHT_FOMC = 0.025     # half-size cap until FOMC Minutes pass
LAYER_TIERS = [(49700, 0.125), (49200, 0.10), (48588, 0.075), (0, 0.05)]
# Volatility-regime filter (owner education 2026-12-30).
REGIME_ATR_RATIO_MAX = 0.85
REGIME_BBW_PCT_MAX = 25.0
FADE_RANGE_HOURS = 72
FADE_EXTREME = 0.10
FADE_WEIGHT = 0.028         # fade size = floor tier, never cap
FADE_MIN_WIDTH = 0.015


def log(msg):
    line = "%s %s" % (datetime.now(timezone.utc).isoformat(), msg)
    print(line, flush=True)
    os.makedirs(WORKDIR, exist_ok=True)
    with open(LOG_PATH, "a") as f:
        f.write(line + "\n")


def api(method, path, body=None):
    args = ["python3", HELPER, PROVIDER, method, path]
    if body is not None:
        args.append(json.dumps(body))
    r = subprocess.run(args, capture_output=True, text=True, timeout=60)
    return json.loads(r.stdout)


def candles(base, limit=360):  # ~14d for regime filter; chunked fetch
    end = int(time.time())
    by_t = {}
    remaining = limit
    while remaining > 0:
        chunk = min(remaining, 300)
        start = end - chunk * 3600
        url = ("https://api.exchange.coinbase.com/products/%s-USD/candles"
               "?granularity=3600&start=%d&end=%d" % (base, start, end))
        req = urllib.request.Request(
            url, headers={"User-Agent": "prediction-w2/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            for r in json.load(resp):
                by_t[r[0]] = r
        end = start
        remaining -= chunk
    rows = [by_t[t] for t in sorted(by_t)][-limit:]
    return [{"t": r[0], "low": r[1], "high": r[2], "open": r[3],
             "close": r[4], "vol": r[5]} for r in rows]


def _swings(cs, kind):
    """Swing low/high indices: extreme within +/-2 candles."""
    out = []
    for i in range(len(cs)):
        lo, hi = max(0, i - 2), min(len(cs), i + 3)
        if kind == "low" and cs[i]["low"] == min(c["low"] for c in cs[lo:hi]):
            out.append(i)
        if kind == "high" and cs[i]["high"] == max(c["high"] for c in cs[lo:hi]):
            out.append(i)
    return out


def reversal_pattern(cs, since_t=0):
    """Reversal-pattern proxy on completed hourly candles (dicts with
    t/low/high/open/close), last ~72h. Honest limitation: this is a
    mechanical proxy for chart patterns, not visual chart reading --
    swing points are +/-2-candle extremes and confirmation is a
    completed hourly close, checked bot-side every ~2h run.

    Double bottom: two swing lows within 0.5% of each other, both
    testing the POI (low <= 47,499), separated by >=6h with an
    intervening swing high (neckline) >=0.8% above the lows, and the
    last completed close reclaiming above the neckline.
    Quasimodo proxy: swing low, swing high, LOWER low testing the
    POI, HIGHER high, then a HIGHER low holding at/above the POI
    bottom, with the last completed close reclaiming above 47,500.
    since_t: only patterns whose confirming structure starts after
    this timestamp count (fresh pattern after an invalidation).
    Returns (label or None, detail dict)."""
    cs = [c for c in cs if c["t"] + 3600 <= time.time()][-72:]
    if len(cs) < 12:
        return None, {"reason": "not enough completed candles"}
    close = cs[-1]["close"]
    lows = _swings(cs, "low")
    highs = _swings(cs, "high")
    # Double bottom
    for a in range(len(lows)):
        for b in range(a + 1, len(lows)):
            i, j = lows[a], lows[b]
            if cs[i]["t"] <= since_t or j - i < 6:
                continue
            l1, l2 = cs[i]["low"], cs[j]["low"]
            if l1 > POI2_HI or l2 > POI2_HI:
                continue  # POI never tested
            if abs(l2 / l1 - 1.0) > 0.005:
                continue
            neck = max(cs[k]["high"] for k in range(i, j + 1))
            if neck < max(l1, l2) * 1.008:
                continue
            if close > neck:
                return "double_bottom", {"lows": [l1, l2],
                                          "neckline": neck,
                                          "close": close}
    # Quasimodo proxy: L1 -> H1 -> lower L2 (POI) -> higher H2 ->
    # higher L3 holding >= POI bottom -> close reclaims 47,500.
    if close > POI2_RECLAIM:
        for i1 in lows:
            if cs[i1]["t"] <= since_t:
                continue
            for h1 in highs:
                if h1 <= i1:
                    continue
                for i2 in lows:
                    if i2 <= h1 or cs[i2]["low"] >= cs[i1]["low"]:
                        continue
                    if cs[i2]["low"] > POI2_HI:
                        continue  # POI never tested
                    for h2 in highs:
                        if h2 <= i2 or cs[h2]["high"] <= cs[h1]["high"]:
                            continue
                        for i3 in lows:
                            if i3 <= h2:
                                continue
                            l3 = cs[i3]["low"]
                            if l3 > cs[i2]["low"] * 1.002 \
                                    and l3 >= POI2_LO:
                                return "quasimodo", {
                                    "lows": [cs[i1]["low"],
                                             cs[i2]["low"], l3],
                                    "highs": [cs[h1]["high"],
                                              cs[h2]["high"]],
                                    "close": close}
    return None, {"close": close,
                  "poi_tested": min(c["low"] for c in cs) <= POI2_HI}


def poi_gate(cs, layer):
    """Gate dict from hourly candle dicts + persisted BTC state."""
    done = [c for c in cs if c["t"] + 3600 <= time.time()]
    last_close = done[-1]["close"] if done else None
    invalid_close = bool(done) and last_close < POI2_LO
    since = 0
    if (layer or {}).get("poi_invalid"):
        since = float((layer or {}).get("poi_invalid_since", 0) or 0)
    pattern, detail = reversal_pattern(cs, since_t=since)
    return {"pattern": pattern, "pattern_detail": detail,
            "invalid_close": invalid_close,
            "invalid_since": done[-1]["t"] if invalid_close else None,
            "last_close": last_close,
            "fomc_cap": time.time() < FOMC_MINUTES_TS}



def regime_decision(cs):
    """Volatility regime from hourly candle dicts (oldest first).
    COMPRESSION when ATR(14) < 0.85x its ~14d median AND Bollinger
    Bandwidth (20,2) below the 25th percentile of ~14d. Completed
    candles only; "unknown" on short data."""
    done = [c for c in (cs or []) if c["t"] + 3600 <= time.time()]
    if len(done) < 60:
        return {"label": "unknown", "atr_ratio": None, "bbw_pct": None}
    trs = []
    for i in range(1, len(done)):
        h, l, pc = done[i]["high"], done[i]["low"], done[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    atrs = [sum(trs[i - 13:i + 1]) / 14.0 for i in range(13, len(trs))]
    closes = [c["close"] for c in done]
    bbws = []
    for i in range(19, len(closes)):
        w = closes[i - 19:i + 1]
        mean = sum(w) / 20.0
        sd = math.sqrt(sum((x - mean) ** 2 for x in w) / 20.0)
        bbws.append(4.0 * sd / mean if mean > 0 else 0.0)
    atr_now, bbw_now = atrs[-1], bbws[-1]
    atr_med = statistics.median(atrs[-336:]) or atr_now or 1.0
    bbw_hist = bbws[-336:]
    bbw_pct = 100.0 * sum(1 for x in bbw_hist if x <= bbw_now) \
        / len(bbw_hist)
    atr_ratio = atr_now / atr_med if atr_med > 0 else 1.0
    label = "compression" if (atr_ratio < REGIME_ATR_RATIO_MAX
                              and bbw_pct < REGIME_BBW_PCT_MAX) \
        else "expansion"
    return {"label": label, "atr": round(atr_now, 1),
            "atr_median": round(atr_med, 1),
            "atr_ratio": round(atr_ratio, 3),
            "bbw": round(bbw_now, 4), "bbw_pct": round(bbw_pct, 1)}


def range_stats(cs, hours=FADE_RANGE_HOURS):
    """Own-symbol hourly range (completed candles) or None."""
    done = [c for c in (cs or []) if c["t"] + 3600 <= time.time()]
    done = done[-hours:]
    if len(done) < 24:
        return None
    hi = max(c["high"] for c in done)
    lo = min(c["low"] for c in done)
    if hi <= lo or lo <= 0:
        return None
    return {"hi": hi, "lo": lo, "mid": 0.5 * (hi + lo),
            "width": hi / lo - 1.0, "last_close": done[-1]["close"]}


def compression_target(price, held_usd, momentum_target, fade, stats,
                       equity, scale, pm_factor=1.0):
    """Pure alt target in COMPRESSION. No momentum opens/flips/adds
    (fakeout trap): legacy holds/trims only; new entries are
    range-extreme fades from flat at floor size, midpoint target,
    hourly-close-outside-range invalidation. pm_factor scales a
    held fade so TP1/TP2 trims still execute."""
    fade = dict(fade or {})
    if fade and held_usd == 0:
        return 0.0, None, "compression: fade closed, stay flat"
    if fade and (held_usd > 0) != (fade.get("side", 0) > 0):
        fade = {}
    if fade:
        side = fade["side"]
        last_close = (stats or {}).get("last_close", price)
        if (side < 0 and last_close > fade["hi"]) or \
                (side > 0 and last_close < fade["lo"]):
            return 0.0, None, \
                "compression fade invalidated: 1H close outside range"
        if (side < 0 and price <= fade["mid"]) or \
                (side > 0 and price >= fade["mid"]):
            return 0.0, None, "compression fade target: midpoint reached"
        return held_usd * pm_factor, fade, \
            "compression fade hold (TP/BE only)"
    if held_usd != 0:
        if momentum_target != 0 and \
                (momentum_target > 0) == (held_usd > 0) and \
                abs(momentum_target) < abs(held_usd):
            return momentum_target, None, \
                "compression: trim toward target, no flip/add"
        return held_usd * pm_factor, None, \
            "compression: hold legacy, momentum flip/add blocked"
    if not stats or stats["width"] < FADE_MIN_WIDTH:
        return 0.0, None, "compression: stay flat (range too narrow)"
    pos = (price - stats["lo"]) / (stats["hi"] - stats["lo"])
    if pos >= 1.0 - FADE_EXTREME:
        fade = {"side": -1, "hi": stats["hi"], "lo": stats["lo"],
                "mid": stats["mid"]}
        return -equity * FADE_WEIGHT * scale, fade, \
            "compression fade SHORT range high (pos %.2f)" % pos
    if pos <= FADE_EXTREME:
        fade = {"side": 1, "hi": stats["hi"], "lo": stats["lo"],
                "mid": stats["mid"]}
        return equity * FADE_WEIGHT * scale, fade, \
            "compression fade LONG range low (pos %.2f)" % pos
    return 0.0, None, "compression: stay flat mid-range (pos %.2f)" % pos


def alt_target(regime_label, price, held_usd, momentum_target, fade,
               stats, equity, scale, pm_factor=1.0):
    """Compression filters momentum; expansion/unknown keep it."""
    if regime_label == "compression" and scale > 0:
        return compression_target(price, held_usd, momentum_target,
                                  fade, stats, equity, scale, pm_factor)
    if held_usd == 0 or (fade and (held_usd > 0)
                         != (fade.get("side", 0) > 0)):
        fade = None
    return momentum_target, fade, None


def signal(base):
    """Return (price, momentum, hourly vol, candles) or (None,)*4."""
    try:
        cs = candles(base)
        closes = [c["close"] for c in cs]
        if len(closes) < 25:
            return None, None, None, cs
        r24 = closes[-1] / closes[-25] - 1
        r6 = closes[-1] / closes[-7] - 1
        rets = [closes[i] / closes[i - 1] - 1
                for i in range(max(1, len(closes) - 79), len(closes))]
        vol = statistics.pstdev(rets) if len(rets) > 2 else 0.005
        return closes[-1], 0.6 * r24 + 0.4 * r6, vol, cs
    except Exception as exc:
        log("signal %s failed: %s" % (base, exc))
        return None, None, None, []


def target_weight(mom, vol):
    if mom is None:
        return 0.0
    w = MAX_WEIGHT * math.tanh(abs(mom) / 0.015)
    w = max(MIN_WEIGHT, min(MAX_WEIGHT, w))
    if vol and vol > 0.006:
        w *= max(0.4, 0.006 / vol)
    return math.copysign(w, mom if mom != 0 else 1)


def absorption(cs):
    """Heavy selling absorbed: red-volume share high, volume elevated,
    but price closes off the lows / rebounds."""
    if len(cs) < 24:
        return False
    win = cs[-6:]
    tot = sum(c["vol"] for c in win) or 1
    red = sum(c["vol"] for c in win if c["close"] < c["open"]) / tot
    med = statistics.median([c["vol"] for c in cs[-24:]]) or 1
    vol_ratio = (tot / 6) / med
    lo = min(c["low"] for c in win)
    hi = max(c["high"] for c in win)
    close = win[-1]["close"]
    close_pos = (close - lo) / (hi - lo) if hi > lo else 0.5
    rebound = close / lo - 1 if lo else 0
    return (red >= 0.60 and vol_ratio >= 1.2
            and (close_pos >= 0.5 or rebound >= 0.0015))


def layer_weight(price):
    for lo, w in LAYER_TIERS:
        if price >= lo:
            return w
    return 0.05


def load_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except Exception:
        return {"seq": 0, "peak": 100000.0, "pm": {}, "btc": {"mode": "layer"}}


def save_state(state):
    os.makedirs(WORKDIR, exist_ok=True)
    with open(STATE_PATH, "w") as f:
        json.dump(state, f, indent=1)


def main():
    state = load_state()
    commit8 = os.environ.get("MF_COMMIT8") or state.get("commit8", "")
    if not commit8:
        log("ABORT no commit8 (set MF_COMMIT8) - refusing untagged orders")
        return
    state["commit8"] = commit8
    acct = api("GET", "/v1/account")
    equity = float(acct["equity"])
    state["peak"] = max(state.get("peak", equity), equity)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    scale, reason = 1.0, "normal"
    if equity < 96000 or equity < 0.96 * state["peak"]:
        scale, reason = 0.0, "drawdown guard: flatten"
    elif equity < 98000:
        scale, reason = 0.5, "drawdown guard: halve"
    if now >= FLATTEN_AFTER:
        scale, reason = 0.0, "window end: flatten"
    log("run equity %.2f peak %.2f scale %.2f (%s)"
        % (equity, state["peak"], scale, reason))

    pos = {}
    for it in api("GET", "/v1/positions").get("items", []):
        pos[it["symbol"]] = it
    log("positions %s" % {s: float(p["qty"]) for s, p in pos.items()})

    orders_sent = 0

    def send(symbol, delta_usd, price, decimals, why):
        nonlocal orders_sent
        if price <= 0 or abs(delta_usd) < 20:
            return False
        qty = round(abs(delta_usd) / price, decimals)
        if qty <= 0:
            return False
        state["seq"] = state.get("seq", 0) + 1
        order = {"client_order_id": "mf1.%s.%d" % (commit8, state["seq"]),
                 "symbol": symbol, "asset_class": "crypto",
                 "side": "buy" if delta_usd > 0 else "sell",
                 "qty": str(qty), "type": "market", "time_in_force": "gtc"}
        resp = api("POST", "/v1/orders", order)
        ok = "order" in resp
        orders_sent += 1
        log("order %s %s qty %s (~$%.0f) %s -> %s"
            % (order["side"], symbol, qty, abs(delta_usd), why,
               resp.get("order", resp).get("status", resp)))
        return ok

    pm = state.setdefault("pm", {})
    btc_state = state.setdefault("btc", {"mode": "layer"})
    signals = {base: signal(base) for base in UNIVERSE}
    btc_price = signals["BTC"][0]
    if btc_price is None and "BTC-PERP.HYPERLIQUID" in pos:
        btc_price = float(pos["BTC-PERP.HYPERLIQUID"]["mark_price"])
    absorb = absorption(signals["BTC"][3]) if signals["BTC"][3] else False
    gate = poi_gate(signals["BTC"][3], btc_state)
    log("btc px %s absorption %s mode %s" % (btc_price, absorb,
                                             btc_state.get("mode")))
    log("btc poi gate pattern %s invalid_close %s last_close %s "
        "fomc_cap %s %s" % (gate.get("pattern"),
                            gate.get("invalid_close"),
                            gate.get("last_close"), gate.get("fomc_cap"),
                            json.dumps(gate.get("pattern_detail", {}),
                                       default=str)))
    regime = regime_decision(signals["BTC"][3])
    log("regime %s atr_ratio %s bbw_pct %s atr %s atr_median %s bbw %s"
        % (regime["label"], regime.get("atr_ratio"),
           regime.get("bbw_pct"), regime.get("atr"),
           regime.get("atr_median"), regime.get("bbw")))
    state["regime"] = regime
    fade_all = state.setdefault("fade", {})

    for base, (symbol, decimals) in UNIVERSE.items():
        price, mom, vol, _ = signals[base]
        held = pos.get(symbol)
        held_usd = float(held["market_value"]) if held else 0.0
        if price is None:
            price = float(held["mark_price"]) if held else 0
        if not price:
            continue
        entry = float(held["avg_cost"]) if held else 0.0
        cost = abs(float(held["cost_basis"])) if held else 0.0
        pnl = (float(held["unrealized_pnl"]) / cost) if held and cost else 0.0
        st = pm.setdefault(symbol, {"stage": 0, "be": False, "zone": None})

        # --- profit management ---
        pm_factor = {0: 1.0, 1: 0.5, 2: 0.25}.get(st["stage"], 1.0)
        if held and scale > 0:
            if st["be"] and pnl <= 0.001 and st["stage"] > 0:
                if send(symbol, -held_usd, price, decimals, "BE close"):
                    st.update(stage=0, be=False, zone=entry)
                    held_usd = 0.0
                    pm_factor = 1.0
                    if base == "BTC" and btc_state.get("mode") == "reverse":
                        btc_state["mode"] = "done"
                log("%s BE close pnl %+.2f%% zone %s" % (base, pnl * 100, entry))
                continue
            if st["stage"] == 0 and pnl >= 0.015:
                st.update(stage=1, be=True)
                pm_factor = 0.5
                log("%s TP1 pnl %+.2f%% BE armed" % (base, pnl * 100))
            elif st["stage"] == 1 and pnl >= 0.03:
                st.update(stage=2, be=True)
                pm_factor = 0.25
                log("%s TP2 pnl %+.2f%%" % (base, pnl * 100))

        # --- target ---
        if base == "BTC" and scale > 0 and btc_price:
            mode = btc_state.get("mode", "layer")
            # Cycle reset first: back above rejection = fresh layering.
            if mode in ("poi_wait", "done") and btc_price >= 48588:
                btc_state.update(mode="layer", above=0,
                                 poi_invalid=False, poi_invalid_since=0)
                mode = "layer"
                log("BTC cycle reset >=48588 -> layering short")
            if gate.get("invalid_close") and mode in (
                    "layer", "poi_wait", "reverse"):
                btc_state["poi_invalid"] = True
                btc_state["poi_invalid_since"] = \
                    gate.get("invalid_since") or 0
                if mode == "reverse":
                    btc_state["mode"] = "done"
                    mode = "done"
                    log("BTC reverse invalidated: 1H close below POI "
                        "46100, close long")
            if mode in ("layer", "poi_wait") and (
                    btc_price <= FIB_TP or gate.get("pattern")
                    or mode == "poi_wait"):
                # Full TP at fib, then flat waiting for POI test +
                # reversal pattern (no blind reverse, 2026-12-30).
                btc_state["mode"] = "poi_wait"
                pattern = gate.get("pattern")
                blocked = btc_state.get("poi_invalid") and not (
                    pattern and (gate.get("last_close") or 0)
                    > POI2_RECLAIM)
                if pattern and not blocked:
                    w = MAX_WEIGHT if absorb else 0.05
                    if gate.get("fomc_cap"):
                        w = min(w, REV_WEIGHT_FOMC)
                    btc_state.update(mode="reverse", rev_weight=w,
                                     below=0, poi_invalid=False,
                                     poi_invalid_since=0)
                    target = equity * w
                    log("BTC REVERSE long %.1f%% (%s confirmed%s)"
                        % (w * 100, pattern,
                           ", FOMC half-size" if gate.get("fomc_cap")
                           else ""))
                else:
                    target = 0.0
                    log("BTC fib TP / poi_wait: flat, %s"
                        % ("POI outlook invalid (1H close <46100), "
                           "wait reclaim >47500 + fresh pattern"
                           if blocked else
                           "wait POI 46100-47499 test + pattern"))
            elif mode == "layer":
                if btc_price > 50300:
                    btc_state["above"] = btc_state.get("above", 0) + 1
                else:
                    btc_state["above"] = 0
                if btc_state.get("above", 0) >= 2:
                    btc_state["mode"] = "wait"
                    target = 0.0
                    log("BTC layer invalidated >50300 sustained, close")
                elif btc_price > 50000:
                    target = min(held_usd, 0.0) if held_usd < 0 else 0.0
                    log("BTC >50k stop adding, hold short")
                else:
                    target = -equity * layer_weight(btc_price) * pm_factor
                    if absorb and target < held_usd:
                        target = held_usd
                        log("BTC absorption: pause short adds")
            elif mode == "reverse":
                if btc_price >= 48588:
                    btc_state.update(mode="layer", above=0)
                    target = -equity * layer_weight(btc_price)
                    log("BTC cycle reset >=48588 -> layering short")
                elif btc_price < 47200:
                    btc_state["below"] = btc_state.get("below", 0) + 1
                    if btc_state["below"] >= 2:
                        btc_state["mode"] = "done"
                        target = 0.0
                        log("BTC reverse invalidated <47200 sustained")
                    else:
                        target = equity * btc_state.get("rev_weight", 0.05)
                else:
                    btc_state["below"] = 0
                    target = equity * btc_state.get("rev_weight", 0.05) * pm_factor
            elif mode == "wait":
                if btc_price < 50000:
                    btc_state["mode"] = "layer"
                    target = -equity * layer_weight(btc_price)
                else:
                    target = 0.0
            else:  # done
                if btc_price >= 48588:
                    btc_state.update(mode="layer", above=0)
                    target = -equity * layer_weight(btc_price)
                    log("BTC new cycle >=48588 -> layering short")
                else:
                    target = 0.0
            target *= scale
        else:
            target = equity * target_weight(mom, vol) * pm_factor * scale
            # BE-armed: never top up outside entry zone (zone
            # re-entry is a momentum entry: blocked in compression)
            if st["be"] and held and abs(target) > abs(held_usd):
                in_zone = (st["zone"] and abs(price / st["zone"] - 1) <= 0.005
                           and mom is not None
                           and (mom > 0) == (held_usd > 0)
                           and regime["label"] != "compression")
                if not in_zone:
                    target = held_usd
            # Compression filter: no momentum flip/add on alts; fade
            # extremes or stay flat. BTC plan is already
            # mean-reversion (fade-high layer / fade-low POI).
            target, new_fade, regime_label = alt_target(
                regime["label"], price, held_usd, target,
                fade_all.get(symbol),
                range_stats(signals[base][3]), equity, scale, pm_factor)
            if new_fade:
                fade_all[symbol] = new_fade
            else:
                fade_all.pop(symbol, None)
            if regime_label:
                log("%s %s" % (base, regime_label))
        if held and (target == 0 or (target > 0) != (held_usd > 0)):
            st.update(stage=0, be=False)
        delta = target - held_usd
        thresh = max(750.0, 0.25 * abs(target)) if scale > 0 else 20.0
        if base == "BTC":
            thresh = min(thresh, 400.0)
        log("%s px %.4f mom %s target $%.0f held $%.0f delta $%.0f"
            % (base, price, ("%.2f%%" % (mom * 100)) if mom is not None else "?",
               target, held_usd, delta))
        if abs(delta) >= thresh:
            send(symbol, delta, price, decimals, "rebalance")

    acct2 = api("GET", "/v1/account")
    pos2 = api("GET", "/v1/positions").get("items", [])
    gross = sum(abs(float(p["market_value"])) for p in pos2)
    eq2 = float(acct2["equity"])
    log("done orders_sent %d equity %.2f positions %d gross %.1f%%"
        % (orders_sent, eq2, len(pos2), 100 * gross / eq2 if eq2 else 0))
    save_state(state)


if __name__ == "__main__":
    main()
