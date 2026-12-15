"""Pump.fun 6H paper sprint bot (agent-fun/replay/v2, Python).

Strategy, built fresh for this sprint and calibrated on the kit's dev
replay dataset with time-split folds (see README):

Two entry sleeves, both demanding broad, organic buy flow rather than a
single wallet pushing price:
  A) Burst continuation - price already up strongly in the last minute
     with many distinct buyers and little sell flow; ride a short burst.
  B) Organic revival - an older coin, well off its peak, attracting
     many distinct small buyers again with modest momentum.
Exits are fast and asymmetric: take profit / trailing stop / stop loss /
flow reversal / stale-flow timeout, because in the dev data most pumps
round-trip within minutes. Position size is capped well below the
1%-of-real-reserve order cap. A small-size "pace" sleeve only activates
if distinct-coin round trips are behind the pace the guardrails need.
Deterministic: no clock, no randomness; ties break by mint address.
"""

import collections
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot

SOL = 1_000_000_000
FEE = 0.0125  # protocol+creator fallback, for valuation only

# --- tuned parameters (dev-data folds; see README) ---
SIZE_CAP_SOL = 0.06
REVIVAL_SIZE_SOL = 0.04
MIN_BUY_SOL = 0.011
TP = 0.25
SL = 0.15
TRAIL_ARM = 0.15
TRAIL = 0.10
MAX_HOLD = 600
REV_RATIO = 1.5
REV_MIN_SOL = 0.3
STALE_SEC = 75
MAX_PER_MINT = 2
COOLDOWN = 300
SLIPPAGE_BPS = 1200


class Track:
    __slots__ = ("created", "first_seen", "creator", "creator_sold", "trades",
                 "hist", "peak", "complete", "last_buy_t")

    def __init__(self, t):
        self.created = None
        self.first_seen = t
        self.creator = None
        self.creator_sold = False
        self.trades = collections.deque()   # (t, is_buy, sol, user)
        self.hist = collections.deque()     # (t, price)
        self.peak = 0.0
        self.complete = False
        self.last_buy_t = t


tracks = {}
positions_meta = {}   # mint -> dict(entry_t, peak_price)
traded_count = collections.Counter()
distinct_traded = set()
last_sell_t = {}
start_t = None
now_t = 0


def price_of(curve):
    if curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def features(tr, t):
    recent = [x for x in tr.trades if x[0] > t - 120]
    buys = [x for x in recent if x[1]]
    bv = sum(x[2] for x in buys)
    sv = sum(x[2] for x in recent if not x[1])
    buyers = {x[3] for x in buys}
    by_user = {}
    for _, _, sol, user in buys:
        by_user[user] = by_user.get(user, 0.0) + sol
    top = (max(by_user.values()) / bv) if bv and by_user else 1.0
    uniq = len(buyers) / max(len(buys), 1)
    return bv, sv, len(buyers), top, uniq


def momentum(tr, t, pr, window=60):
    old = None
    for tt, pp in tr.hist:
        if tt <= t - window:
            old = pp
        else:
            break
    if old is None and tr.hist:
        old = tr.hist[0][1]
    return (pr / old - 1.0) if old else 0.0


def on_batch(state, batch):
    global start_t, now_t
    orders = []
    touched = []
    for e in batch["events"]:
        t = int(e.get("timestamp") or now_t)
        now_t = max(now_t, t)
        mint = e["mint"]
        tr = tracks.get(mint)
        if tr is None:
            tr = tracks[mint] = Track(t)
        if e["event"] == "CreateEvent":
            tr.created = t
            tr.creator = e.get("creator")
        elif e["event"] == "CompleteEvent":
            tr.complete = True
        elif e["event"] == "TradeEvent":
            sol = int(e["sol_amount"]) / SOL
            tr.trades.append((t, bool(e["is_buy"]), sol, e["user"]))
            if e["is_buy"]:
                tr.last_buy_t = t
                touched.append(mint)
            elif e["user"] == tr.creator:
                tr.creator_sold = True
        curve = state.curves.get(mint)
        if curve is not None:
            pr = price_of(curve)
            if pr > 0:
                tr.peak = max(tr.peak, pr)
                tr.hist.append((t, pr))
        while tr.trades and tr.trades[0][0] < now_t - 600:
            tr.trades.popleft()
        while tr.hist and tr.hist[0][0] < now_t - 600:
            tr.hist.popleft()
    if start_t is None:
        start_t = now_t
    t = now_t

    # --- exits ---
    for mint, holding in list(state.positions.items()):
        curve = state.curves.get(mint)
        tr = tracks.get(mint)
        if curve is None or tr is None:
            continue
        meta = positions_meta.setdefault(mint, {"entry_t": t, "peak": price_of(curve)})
        pr = price_of(curve)
        meta["peak"] = max(meta["peak"], pr)
        value = (curve.virtual_quote_reserves * holding.token_amount
                 / max(curve.virtual_token_reserves + holding.token_amount, 1)) * (1 - FEE)
        pnl = value / max(holding.cost_lamports, 1) - 1.0
        hold = t - meta["entry_t"]
        bv60 = sum(s for tt, b, s, _ in tr.trades if b and tt > t - 60)
        sv60 = sum(s for tt, b, s, _ in tr.trades if not b and tt > t - 60)
        why = (
            pnl >= TP or pnl <= -SL
            or (pnl > TRAIL_ARM and pr < meta["peak"] * (1 - TRAIL))
            or hold > MAX_HOLD
            or (hold > 60 and sv60 > bv60 * REV_RATIO and sv60 > REV_MIN_SOL)
            or (hold > 90 and t - tr.last_buy_t > STALE_SEC)
            or tr.complete
        )
        if why and not any(p.order["side"] == "sell" and p.order["mint"] == mint
                           for p in state.pending.values()):
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": 2000})
            last_sell_t[mint] = t
            positions_meta.pop(mint, None)

    # --- entries ---
    open_slots = state.hello["caps"]["max_open_positions"] - state.committed_position_count()
    if open_slots <= 0 or len(orders) >= state.hello["caps"]["max_orders_per_batch"]:
        return orders
    elapsed_h = max((t - start_t) / 3600.0, 0.0)
    pace_needed = elapsed_h > 1.0 and len(distinct_traded) < elapsed_h * 4.0 - 2
    candidates = []
    for mint in dict.fromkeys(touched):
        if mint in state.positions or traded_count[mint] >= MAX_PER_MINT:
            continue
        if t - last_sell_t.get(mint, -10**9) < COOLDOWN:
            continue
        tr = tracks[mint]
        curve = state.curves.get(mint)
        if curve is None or tr.complete or tr.creator_sold:
            continue
        real = curve.real_quote_reserves / SOL
        pr = price_of(curve)
        if pr <= 0:
            continue
        age = t - (tr.created if tr.created is not None else tr.first_seen)
        bv, sv, buyers, top, uniq = features(tr, t)
        mom = momentum(tr, t, pr, 60)
        dd = 1.0 - pr / tr.peak if tr.peak else 0.0
        sleeve = None
        score = 0.0
        # A) burst continuation
        if (15 <= age <= 3600 and 3 <= real <= 40 and buyers >= 8 and bv >= 0.5
                and sv <= 0.6 * bv and 0.5 <= mom <= 5.0 and dd <= 0.4):
            sleeve, score = "burst", 2.0 + min(mom, 2.0) + buyers / 50.0
        # B) organic revival
        elif (120 <= age <= 7200 and 2 <= real <= 60 and buyers >= 8 and bv >= 0.3
                and sv <= 0.5 * bv and 0.0 <= mom <= 0.4 and top <= 0.35 and uniq >= 0.7):
            sleeve, score = "revival", 1.0 + buyers / 50.0 + mom
        # C) pace sleeve (guardrail insurance, small size)
        elif (pace_needed and age >= 120 and 2 <= real <= 40 and buyers >= 4
                and bv >= 0.2 and sv <= 0.7 * bv and -0.05 <= mom <= 0.4 and dd <= 0.6):
            sleeve, score = "pace", 0.1 + buyers / 100.0
        if sleeve:
            candidates.append((-score, mint, sleeve, real))
    candidates.sort()
    cash = state.free_cash_lamports() / SOL
    for _neg, mint, sleeve, real in candidates:
        if open_slots <= 0 or len(orders) >= state.hello["caps"]["max_orders_per_batch"]:
            break
        cap = state.max_buy_lamports(mint) / SOL
        sleeve_cap = {"burst": SIZE_CAP_SOL, "revival": REVIVAL_SIZE_SOL, "pace": 0.02}[sleeve]
        size = min(cap * 0.99, sleeve_cap, cash * 0.2)
        if size < MIN_BUY_SOL:
            continue
        orders.append({"side": "buy", "mint": mint,
                       "quote_lamports": int(size * SOL),
                       "max_slippage_bps": SLIPPAGE_BPS})
        traded_count[mint] += 1
        distinct_traded.add(mint)
        positions_meta[mint] = {"entry_t": t, "peak": price_of(state.curves[mint])}
        cash -= size
        open_slots -= 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
