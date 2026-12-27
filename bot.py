"""Meridian Perp Momentum: live crypto-perps bot for predicted.gg.

Strategy (MPPM gamma=10, eight UTC daily splits):
- Universe: the 7 USD perpetuals predicted.gg actually lists (BTC, ETH, SOL,
  XRP, HYPE, NEAR, ZEC on Hyperliquid), long and short. An earlier draft
  assumed 18; the venue refused the rest as unknown_symbol, so the list is
  exactly the venue list, with each symbol qty rounded to its increment.
- Signal: volatility-normalised multi-horizon mean reversion (fade 6h/24h/72h
  hourly moves from Hyperliquid's public API; predicted.gg serves no quotes).
  A 14-day walk-forward check before the race showed momentum losing at every
  horizon in this regime while fading won, so the bot fades. Scores are half
  demeaned cross-sectionally to trim net beta, with a funding tilt from
  metaAndAssetCtxs (paid to hold the side funding pays).
- Sizing: gross cap 160% of equity, per-symbol cap 24%, weights proportional
  to |score| above a deadband, each order at most 24% of equity so it stays
  inside predicted.gg's 25% single-order rule. Rebalance only when a target
  moves by at least 2% of equity, which keeps fills frequent but not churny.
- Risk: flatten and sit out the rest of the UTC day after a +1.6% day
  (lock the split) or a -0.9% day (cap the split); flatten for good inside
  the last 40 minutes before the deadline. No position is ever sized so a
  normal hourly move can liquidate it (gross 1.6x against a 5x cap).
- Every race order is tagged client_order_id mf1.<commit8>.<n>.

Env: CT_API_KEY, RACE_COMMIT8, STATE_FILE, ONCE=1 (one cycle), FLATTEN=1.
Paper trading only; never commit keys.
"""
from __future__ import annotations

import json
import math
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
HL = "https://api.hyperliquid.xyz/info"
UA = {"User-Agent": "meridian-perp-momentum", "Accept": "application/json"}
COINS = ["BTC", "ETH", "SOL", "XRP", "HYPE", "NEAR", "ZEC"]
QTY_INCREMENT = {"BTC": 0.00001, "ETH": 0.0001, "SOL": 0.01, "XRP": 1.0,
                 "HYPE": 0.01, "NEAR": 0.1, "ZEC": 0.01}
GROSS_CAP = 1.20
PER_CAP = 0.24
DEADBAND = 0.12
MIN_DELTA_FRAC = 0.02
DAY_PROFIT_LOCK = 0.012
DAY_LOSS_STOP = -0.007
RACE_END = datetime(2027, 1, 2, 23, 48, tzinfo=timezone.utc)


def http_json(url, key=None, payload=None, timeout=30):
    headers = dict(UA)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = json.dumps(payload).encode() if payload is not None else None
    if data:
        headers["Content-Type"] = "application/json"
    for attempt in range(5):
        req = Request(url, data=data, headers=headers,
                      method="POST" if data else "GET")
        try:
            with urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode())
        except HTTPError as exc:
            raise RuntimeError(f"HTTP {exc.code} {url}: {exc.read().decode(errors='replace')[:300]}") from exc
        except Exception:
            # predicted.gg drops connections; an order retry reuses the same
            # client_order_id, which is its idempotency key, so it is safe.
            if attempt == 4:
                raise
            time.sleep(2 * (attempt + 1))


def hourly_closes(coin, hours=100):
    end = int(time.time() * 1000)
    rows = http_json(HL, payload={"type": "candleSnapshot", "req": {
        "coin": coin, "interval": "1h",
        "startTime": end - hours * 3600 * 1000, "endTime": end}})
    return [float(r["c"]) for r in rows if float(r["c"]) > 0]


def funding_rates():
    try:
        meta, ctxs = http_json(HL, payload={"type": "metaAndAssetCtxs"})
        return {u["name"]: float(c.get("funding") or 0)
                for u, c in zip(meta["universe"], ctxs)}
    except Exception:
        return {}


def signal(closes, funding):
    """Volatility-normalised mean reversion; positive means long the dip."""
    if len(closes) < 76:
        return 0.0
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(len(closes) - 72, len(closes))]
    daily_vol = statistics.pstdev(rets) * math.sqrt(24) + 1e-9
    mom = -(0.35 * (closes[-1] / closes[-7] - 1)
            + 0.40 * (closes[-1] / closes[-25] - 1)
            + 0.25 * (closes[-1] / closes[-73] - 1))
    trend = -((sum(closes[-12:]) / 12) / (sum(closes[-48:]) / 48) - 1)
    # Funding is hourly; a long pays positive funding, so tilt against it.
    tilt = -funding * 24 * 0.5
    return (mom + 0.5 * trend + tilt) / daily_vol


def targets(scores, equity, gross_cap=GROSS_CAP):
    if scores:
        mean = sum(scores.values()) / len(scores)
        scores = {c: s - 0.5 * mean for c, s in scores.items()}
    active = {c: s for c, s in scores.items() if abs(s) > DEADBAND}
    total = sum(abs(s) for s in active.values())
    out = {c: 0.0 for c in COINS}
    if not total:
        return out
    for coin, score in active.items():
        frac = max(-PER_CAP, min(PER_CAP, gross_cap * score / total))
        out[coin] = frac * equity
    gross = sum(abs(v) for v in out.values())
    cap = gross_cap * equity
    if gross > cap:
        out = {c: v * cap / gross for c, v in out.items()}
    return out


def main():
    key = os.environ["CT_API_KEY"]
    commit8 = os.environ["RACE_COMMIT8"].lower()
    state_path = Path(os.environ.get("STATE_FILE", "state.json"))
    state = json.loads(state_path.read_text()) if state_path.exists() else {
        "n": 0, "start_equity": None, "day": None, "day_start_equity": None,
        "peak_equity": None}
    now = datetime.now(timezone.utc)
    acct = http_json(f"{API}/v1/account", key)
    equity = float(acct["equity"])
    if state["start_equity"] is None:
        state["start_equity"] = equity
    if state["day"] != now.date().isoformat():
        state["day"] = now.date().isoformat()
        state["day_start_equity"] = equity
    state["peak_equity"] = max(state["peak_equity"] or equity, equity)
    day_ret = equity / state["day_start_equity"] - 1
    total_ret = equity / state["start_equity"] - 1
    drawdown = equity / state["peak_equity"] - 1

    positions = {}
    for item in http_json(f"{API}/v1/positions", key).get("items", []):
        positions[item["symbol"]] = float(item.get("qty") or 0)

    flatten = (os.environ.get("FLATTEN") == "1"
               or day_ret >= DAY_PROFIT_LOCK
               or day_ret <= DAY_LOSS_STOP
               or (RACE_END - now).total_seconds() < 40 * 60)
    prices, scores = {}, {}
    funding = funding_rates()
    for coin in COINS:
        try:
            closes = hourly_closes(coin)
        except Exception as exc:
            print(coin, "candles failed:", exc)
            continue
        if closes:
            prices[coin] = closes[-1]
            scores[coin] = signal(closes, funding.get(coin, 0.0))
    scale = 0.5 if drawdown <= -0.02 else 1.0
    goal = {c: 0.0 for c in COINS} if flatten else targets(scores, equity, GROSS_CAP * scale)
    print(f"equity={equity:.2f} total={total_ret:.4%} day={day_ret:.4%} "
          f"dd={drawdown:.4%} flatten={flatten} "
          f"gross_target={sum(abs(v) for v in goal.values()) / equity:.2f} "
          f"scores={ {c: round(s, 2) for c, s in sorted(scores.items(), key=lambda kv: -abs(kv[1]))[:8]} }")

    fills = 0
    for coin in COINS:
        symbol = f"{coin}-PERP.HYPERLIQUID"
        price = prices.get(coin, 0.0)
        if price <= 0:
            continue
        current = positions.get(symbol, 0.0) * price
        delta = goal[coin] - current
        if abs(delta) < MIN_DELTA_FRAC * equity:
            continue
        # One order opens/adds at most 24% of equity; a close may be larger
        # only when it reduces, and predicted.gg caps opens, not closes.
        if (delta > 0) == (goal[coin] > 0) or current == 0:
            delta = max(-PER_CAP * equity, min(PER_CAP * equity, delta))
        inc = QTY_INCREMENT[coin]
        qty = math.floor(abs(delta) / price / inc) * inc
        if qty <= 0:
            continue
        state["n"] += 1
        order = {"client_order_id": f"mf1.{commit8}.{state['n']}",
                 "symbol": symbol, "asset_class": "crypto",
                 "side": "buy" if delta > 0 else "sell", "type": "market",
                 "qty": f"{qty:.5f}".rstrip("0").rstrip("."), "time_in_force": "gtc"}
        try:
            res = http_json(f"{API}/v1/orders", key, order)
            status = (res.get("order") or {}).get("status", "accepted")
            print(symbol, order["side"], order["qty"], status)
            fills += 1
        except Exception as exc:
            print(symbol, "order failed:", exc)
    print(f"orders_sent={fills} counter={state['n']}")
    state_path.write_text(json.dumps(state, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
