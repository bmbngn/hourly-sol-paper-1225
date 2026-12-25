"""Hourly SOL-Led Rip — hourly SOL/USDC paper-trading bot.

Protocol: agent-fun/bars-replay/v1 (hello/batch/done JSON lines in, one
reply per batch out), standard library only, fully deterministic.

Why this shape, measured on this edition's dev window first (136 hourly
bars over FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF):

* The sign of 1h autocorrelation in this dataset is positive (pooled
  lag-1 +0.059; six of seven symbols positive), so the active sleeve
  follows strength — it adds weight to symbols in a confirmed rip —
  rather than buying dips, which lost on both the dev window and its
  sign-flipped mirror in earlier editions showing this sign.
* SOL is the deepest pool in the universe (price impact roughly 1 bp per
  $1,000, versus 3-7 bps for the thinner names) and, with JITOSOL and
  WETH, the lowest-volatility leg.  The core therefore leans on those
  three (SOL 22%, JITOSOL 16%, WETH 16%) with 9% in each higher-beta
  name: 90% invested, entered in two hourly tranches so no single
  order pays full constant-product impact and the entry price is an
  average of two opens instead of one.  (A third tranche was tested
  and rejected: the extra hour of delay cost far more on the mirror
  window than the impact it saved.)
* The rip sleeve (12% of capital) uses a slower 3h score than a pure
  1h chase: a symbol earns sleeve weight only when its trailing 3h
  return tops +1.8% while the basket's trailing 3h return is also
  positive, split across at most three rippers by capped rip size and
  capped at 24% total weight per symbol.  Lag-6 autocorrelation in the
  dev data is negative, so sleeve weight is not chased repeatedly:
  a 4%-of-equity rebalancing band plus a 12-bar per-symbol cooldown
  keep turnover (and the 15 bps fee-plus-slippage toll per trade) low.
* Sells that fund buys are sent a bar ahead of the buys, because sell
  proceeds never fund a buy in the same reply.
* Parameters were chosen on dev + mirror + time-reversed + rolling 72h
  slices together, not on the dev downtrend alone; the local replay
  (1-bar latency, fees, slippage, pool impact) is reported honestly in
  the README, including that a 90% core trails buy-and-hold on the
  mirror's straight rise.
"""

import json
import math
import sys

# Core weights lean on the deep, calmer legs; beta names start smaller
# and must earn extra weight through the rip sleeve.
BASE_WEIGHTS = {
    "SOL": 0.22,
    "JITOSOL": 0.16,
    "WETH": 0.16,
    "FARTCOIN": 0.09,
    "POPCAT": 0.09,
    "RAY": 0.09,
    "WIF": 0.09,
}
TRANCHES = 2               # hourly slices for the core entry
SLEEVE_TOTAL = 0.12
LOOKBACK = 3               # hours in the rip score
RIP_THRESHOLD = 0.018
SCORE_CAP = 0.04
MAX_RIPPERS = 3
BAND = 0.04                # min |target-current| weight to trade
COOLDOWN = 12              # bars between trades of one symbol
MAX_WEIGHT = 0.24
MAX_SLIPPAGE_BPS = 500


class HourlyBot:
    """One replay's state: universe, closes, account, trade cooldowns."""

    def __init__(self, hello):
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.scales = {s["symbol"]: (s["qty_scale"], s["price_scale"])
                       for s in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.capital = int(hello["capital"]["quote_units"])
        self.min_notional = int(hello["fees"]["min_notional_quote_units"])
        self.warmup = int(hello.get("warmup_bars", 0))
        # Fall back to an equal slice for any symbol the brief did not name,
        # scaled so the named weights keep their proportions.
        named = sum(BASE_WEIGHTS.get(s, 0.0) for s in self.symbols)
        fallback = (0.90 - named) / max(1, len(self.symbols))
        self.base = {s: BASE_WEIGHTS.get(s, max(fallback, 0.0))
                     for s in self.symbols}
        self.history = {s: [] for s in self.symbols}
        self.latest = {}
        self.held = {}
        self.cash = self.capital
        self.equity = self.capital
        self.last_trade = {s: -10 ** 9 for s in self.symbols}
        self.queued_buys = None
        self.counter = 0

    def position_value(self, symbol):
        qty = self.held.get(symbol, 0)
        close = self.latest.get(symbol)
        if qty <= 0 or close is None:
            return 0
        qty_scale, price_scale = self.scales[symbol]
        return qty * close * 10 ** self.quote_scale // 10 ** (qty_scale + price_scale)

    def buy_order(self, symbol, units, cash_left):
        room = int(MAX_WEIGHT * self.equity) - self.position_value(symbol)
        units = min(units, cash_left, max(room, 0))
        if units < self.min_notional or symbol not in self.latest:
            return None, cash_left
        self.counter += 1
        return ({"side": "buy", "client_id": "h%d" % self.counter,
                 "symbol": symbol, "notional_quote_units": str(units),
                 "max_slippage_bps": MAX_SLIPPAGE_BPS}, cash_left - units)

    def sell_order(self, symbol, units):
        value = self.position_value(symbol)
        qty = self.held.get(symbol, 0)
        if value <= 0 or qty <= 0 or units < self.min_notional:
            return None
        sell_qty = qty * min(units, value) // value
        if sell_qty <= 0:
            return None
        self.counter += 1
        return {"side": "sell", "client_id": "h%d" % self.counter,
                "symbol": symbol, "qty": str(sell_qty),
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def trailing(self, symbol):
        """LOOKBACK-hour log return, or None without enough history."""
        hist = self.history[symbol]
        if len(hist) > LOOKBACK and hist[-1] and hist[-1 - LOOKBACK]:
            return math.log(hist[-1] / hist[-1 - LOOKBACK])
        return None

    def targets(self):
        """Core weights plus rip-sleeve weight on confirmed strength.

        Confirmation is basket-wide: with median cross-correlation near
        0.79, a lone ripper in a falling basket is not the positive-
        autocorrelation pattern this sleeve is built to follow.
        """
        target = dict(self.base)
        scores = {s: self.trailing(s) for s in self.symbols}
        known = [v for v in scores.values() if v is not None]
        if not known or sum(known) <= 0:
            return target
        rippers = sorted(
            (s for s in self.symbols
             if scores[s] is not None and scores[s] > RIP_THRESHOLD),
            key=lambda s: (-scores[s], s))[:MAX_RIPPERS]
        if not rippers:
            return target
        capped = {s: min(scores[s], SCORE_CAP) for s in rippers}
        total = sum(capped.values())
        for symbol in rippers:
            target[symbol] = min(MAX_WEIGHT, self.base[symbol]
                                 + SLEEVE_TOTAL * capped[symbol] / total)
        return target

    def decide(self, batch):
        for bar in batch["bars"]:
            self.latest[bar["symbol"]] = int(bar["c"])
        for symbol in self.symbols:
            self.history[symbol].append(self.latest.get(symbol))
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.held = {p["symbol"]: int(p["qty"]) for p in account["positions"]}

        bar_no = batch["seq"] - self.warmup
        if bar_no < 0:
            return []

        if bar_no < TRANCHES:
            orders, cash_left = [], self.cash
            for symbol in self.symbols:
                units = int(self.capital * self.base[symbol] / TRANCHES)
                order, cash_left = self.buy_order(symbol, units, cash_left)
                if order:
                    orders.append(order)
            return orders

        if self.queued_buys is not None:
            queued, self.queued_buys = self.queued_buys, None
            orders, cash_left = [], self.cash
            for symbol, units in queued:
                order, cash_left = self.buy_order(symbol, units, cash_left)
                if order:
                    orders.append(order)
            return orders

        if self.equity <= 0:
            return []
        target = self.targets()
        sells, buys = [], []
        for symbol in self.symbols:
            diff = target[symbol] - self.position_value(symbol) / self.equity
            if abs(diff) <= BAND or bar_no - self.last_trade[symbol] < COOLDOWN:
                continue
            units = int(abs(diff) * self.equity)
            if diff < 0:
                order = self.sell_order(symbol, units)
                if order:
                    sells.append(order)
                    self.last_trade[symbol] = bar_no
            else:
                buys.append((symbol, units))
                self.last_trade[symbol] = bar_no
        if sells:
            if buys:
                self.queued_buys = buys
            return sells
        orders, cash_left = [], self.cash
        for symbol, units in buys:
            order, cash_left = self.buy_order(symbol, units, cash_left)
            if order:
                orders.append(order)
        return orders


def run():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        if msg.get("type") == "hello":
            bot = HourlyBot(msg)
        elif msg.get("type") == "batch" and bot is not None:
            reply = {"type": "reply", "seq": msg["seq"],
                     "orders": bot.decide(msg)}
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()
        elif msg.get("type") == "done":
            return


if __name__ == "__main__":
    run()
