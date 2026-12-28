"""Prediction W2: crypto perpetuals bot for predicted.gg (make.fun week 02).

Momentum across 7 Hyperliquid perps (BTC/ETH/SOL/HYPE/NEAR/XRP/ZEC),
7.5% equity cap per symbol, 2.8% floor, gross roughly 20-40%.
Profit management bot-side each run: partial TP 50% at +1.5% unrealized
with breakeven armed, half the remainder at +3%, BE close at <=+0.1%
with entry-zone re-entry. BTC overlay: layering short toward 50k
(5% <48,588 / 7.5% / 10% / 12.5% cap at 49,700-50,000, stop adding
above 50k, sustained >50,300 closes), full TP + reverse long at the
fib 0.618 level ~47,833, absorption gate pauses short adds.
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
LAYER_TIERS = [(49700, 0.125), (49200, 0.10), (48588, 0.075), (0, 0.05)]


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


def candles(base, limit=30):
    url = ("https://api.exchange.coinbase.com/products/%s-USD/candles"
           "?granularity=3600" % base)
    req = urllib.request.Request(url, headers={"User-Agent": "prediction-w2/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        rows = json.load(resp)
    rows = sorted(rows, key=lambda x: x[0])[-limit:]
    return [{"t": r[0], "low": r[1], "high": r[2], "open": r[3],
             "close": r[4], "vol": r[5]} for r in rows]


def signal(base):
    """Return (price, momentum, hourly vol, candles) or (None,)*4."""
    try:
        cs = candles(base)
        closes = [c["close"] for c in cs]
        if len(closes) < 25:
            return None, None, None, cs
        r24 = closes[-1] / closes[-25] - 1
        r6 = closes[-1] / closes[-7] - 1
        rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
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
    log("btc px %s absorption %s mode %s" % (btc_price, absorb,
                                             btc_state.get("mode")))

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
            if mode == "layer" and btc_price <= FIB_TP:
                w = MAX_WEIGHT if absorb else 0.05
                btc_state.update(mode="reverse", rev_weight=w,
                                 below=0)
                target = equity * w
                log("BTC fib TP %.0f -> reverse long %.1f%%"
                    % (btc_price, w * 100))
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
            # BE-armed: never top up outside entry zone
            if st["be"] and held and abs(target) > abs(held_usd):
                in_zone = (st["zone"] and abs(price / st["zone"] - 1) <= 0.005
                           and mom is not None
                           and (mom > 0) == (held_usd > 0))
                if not in_zone:
                    target = held_usd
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
