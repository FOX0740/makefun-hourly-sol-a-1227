"""Hourly Solana trading bot: breakout momentum with a vol gate.

Paper money only, on the kit's hourly bars-replay universe (seven
Solana-ecosystem symbols, long only, 25% max weight, 10 bps fee).
The final window is 72 hourly bars with no warm-up, so the bot must
form a view from the bars it is given and still clear the guardrail
of at least eight trades without churning fees.

Idea
----
Buy strength, but only confirmed strength.  A symbol qualifies when
three things agree: it is breaking out (close at or near the highest
close of the prior 16 bars), its trend agrees (fast EMA above slow
EMA), and its 12-bar momentum is large relative to its own realised
volatility, so a jumpy memecoin needs a bigger move than SOL to earn
the same slot.  At most three names are held, sized down as their
volatility rises, which keeps the bot mostly in cash in a choppy or
falling tape -- exactly where an equal-weight buy-and-hold baseline
bleeds -- while still riding a broad rally through its leaders.

Exits are mechanical and checked every bar: a hard stop 8% under
cost, a trailing give-back exit once a position has run, and a trend
exit when the fast EMA rolls under the slow one with negative short
momentum.  Every 12 bars the book is rotated toward the current top
qualifiers.  If nothing qualifies at the first decision point, a
small two-name starter position in the least-weak symbols keeps the
bot participating (and trading) without committing real exposure;
the same exits govern it.  No new buys late in the window, so fees
are never paid for a position with no time to work.

Deterministic: no clock, no randomness, no network, standard
library only.  Orders decided on a bar fill at the next open; sell
proceeds never fund a same-reply buy, so a bar that sells defers its
buys to the next bar's fresh evaluation.
"""

import math
import os
import sys

# The kit's protocol shim lives in vendor/ next to this file; make it
# importable regardless of the working directory the grader uses
# (the grader runs ``python3 -P -s /bot/main.py``).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

# --- Strategy parameters -------------------------------------------
FAST = 8                # fast EMA span, bars
SLOW = 20               # slow EMA span, bars
BREAKOUT_BARS = 16      # prior closes a breakout must clear
MOM_BARS = 12           # momentum lookback, bars
SHORT_MOM = 4           # short momentum for the trend exit
VOL_BARS = 16           # realised-volatility lookback, bars
MIN_HISTORY = 13        # closes needed before judging a symbol
MAX_HELD = 3            # most positions held at once
BASE_WEIGHT = 0.23      # target weight of a calm qualifier
EVAL_EVERY = 4          # bars between entry evaluations
ROTATE_EVERY = 12       # bars between book rotations
STOP_FRAC = 0.92        # sell below 92% of cost
TRAIL_FRAC = 0.92       # sell 8% under the best close since entry
LAST_BUY_BAR = 62       # no new buys at/after this traded bar (of 72)
SLIPPAGE_BPS = 250      # max slippage tolerated per order
MAX_IMPACT_BPS = 150    # skip a buy whose pool impact exceeds this

# --- Mutable run state ---------------------------------------------
history = {}            # symbol -> list of closes, oldest first
peak = {}               # symbol -> best close seen while held
entered_at = {}         # symbol -> traded bar first seen held
last_rotate = -10 ** 9  # traded bar of the last rotation


def ema(values, span):
    """Exponential moving average seeded with the first value."""
    k = 2.0 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out += k * (v - out)
    return out


def realised_vol(closes):
    """Per-bar volatility from recent log returns, floored."""
    rets = [math.log(closes[i] / closes[i - 1])
            for i in range(max(1, len(closes) - VOL_BARS), len(closes))
            if closes[i - 1] > 0]
    if len(rets) < 4:
        return 0.01
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    return max(math.sqrt(var), 0.0015)


def view(closes):
    """Summarise a symbol: (qualifies, score, volatility, momentum).

    ``score`` is 12-bar momentum per unit of volatility, so steady
    climbers outrank erratic ones.  Qualification needs a breakout,
    trend agreement, and momentum that clears half a volatility-
    scaled hurdle over the lookback.
    """
    price = closes[-1]
    vol = realised_vol(closes)
    mom = price / closes[-1 - MOM_BARS] - 1.0
    prior_high = max(closes[-1 - BREAKOUT_BARS:-1])
    # A relaxed gate (0.995 / 0.35) was dev-graded and did worse
    # (-169 vs -77 USDC): the extra entries were churn, not trend.
    # The strict gate stays; low exposure is the point in chop.
    breakout = price >= prior_high * 0.998
    trend = ema(closes, FAST) > ema(closes, SLOW)
    hurdle = 0.5 * vol * math.sqrt(MOM_BARS)
    qualifies = breakout and trend and mom > hurdle
    return qualifies, mom / vol, vol, mom


def target_weight(vol):
    """Position weight for a qualifier, scaled down as vol rises."""
    if vol > 0.035:
        return 0.10
    if vol > 0.02:
        return 0.15
    return BASE_WEIGHT


def exit_reason(state, sym, holding, closes):
    """Why a held position should be sold now, or None to hold."""
    value = state.value(sym, holding.qty)
    if holding.cost > 0 and value < holding.cost * STOP_FRAC:
        return "stop"
    best = peak.get(sym, closes[-1])
    if closes[-1] < best * TRAIL_FRAC and value > holding.cost:
        return "trail"
    if len(closes) > SHORT_MOM:
        short_mom = closes[-1] / closes[-1 - SHORT_MOM] - 1.0
        if ema(closes, FAST) < ema(closes, SLOW) and short_mom < 0:
            return "trend"
    return None


def on_batch(state, batch):
    """Record closes, run exits, then entries/rotation if due."""
    global last_rotate
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(float(int(bar["c"])))
    if state.warming_up:
        return []
    traded = state.seq - state.warmup_bars
    equity = state.equity
    if equity <= 0:
        return []
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    max_orders = state.hello["caps"]["max_orders_per_bar"]

    # Track peaks / entry bars for held names; forget the rest.
    for sym in list(peak):
        if sym not in state.positions:
            del peak[sym]
            entered_at.pop(sym, None)
    for sym in state.positions:
        closes = history.get(sym, [])
        if closes:
            peak[sym] = max(peak.get(sym, closes[-1]), closes[-1])
        entered_at.setdefault(sym, traded)

    views = {}
    for sym, closes in history.items():
        if len(closes) >= MIN_HISTORY and state.close(sym) is not None:
            views[sym] = view(closes)
    ranked = sorted(views.items(), key=lambda kv: kv[1][1], reverse=True)
    qualified = [s for s, v in ranked if v[0]][:MAX_HELD]

    # 1) Mechanical exits, every bar.
    orders = []
    sold = set()
    for sym, holding in list(state.positions.items()):
        closes = history.get(sym, [])
        if closes and exit_reason(state, sym, holding, closes):
            orders.append({"side": "sell", "symbol": sym,
                           "qty": holding.qty,
                           "max_slippage_bps": SLIPPAGE_BPS})
            sold.add(sym)

    # 2) Rotation: on schedule, drop held names that no longer
    #    qualify while better qualifiers exist.
    if traded - last_rotate >= ROTATE_EVERY and qualified:
        last_rotate = traded
        for sym, holding in list(state.positions.items()):
            if sym not in sold and sym not in qualified:
                orders.append({"side": "sell", "symbol": sym,
                               "qty": holding.qty,
                               "max_slippage_bps": SLIPPAGE_BPS})
                sold.add(sym)
    if sold:
        # Proceeds land at the next open; buy on a later bar instead.
        return orders[:max_orders]

    # 3) Entries, on evaluation bars only, never late in the window.
    if traded >= LAST_BUY_BAR or traded % EVAL_EVERY != 0:
        return orders[:max_orders]
    room = MAX_HELD - len(state.positions)
    if room <= 0:
        return orders[:max_orders]
    want = [s for s in qualified if s not in state.positions][:room]
    weights = {s: target_weight(views[s][2]) for s in want}
    if not want and not state.positions and ranked:
        # Starter position: the two least-weak names, small, only if
        # they are not in free fall.  Keeps trade count and upside
        # participation without committing to a falling tape.
        starters = [s for s, v in ranked if v[3] > -0.02][:2]
        want = starters
        weights = {s: 0.12 for s in starters}
    cash = state.cash
    for sym in want:
        held = state.positions.get(sym)
        held_value = state.value(sym, held.qty) if held else 0
        delta = int(weights[sym] * equity) - held_value
        amount = int(min(delta, cash, state.weight_room(sym)) * 0.995)
        if amount < min_notional:
            continue
        impact = state.impact_bps(sym, amount)
        if impact is not None and impact > MAX_IMPACT_BPS:
            continue
        orders.append({"side": "buy", "symbol": sym,
                       "notional_quote_units": amount,
                       "max_slippage_bps": SLIPPAGE_BPS})
        cash -= amount
    return orders[:max_orders]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
