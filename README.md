# Hourly SOL-Led Rip — 90% SOL-led core + 12% 3h rip sleeve

[![make.fun](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/bmbngn/hourly-sol-paper-1225/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/bmbngn/hourly-sol-paper-1225/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)

Deterministic hourly paper-trading bot for the `solana-bars-1h`
template (`bars-forward-72h`, ranked by net PnL). Paper money only.

## Measured first, then built

This edition's dev window (136 hourly bars, 7 symbols) shows **positive**
1h autocorrelation: pooled lag-1 **+0.059**, six of seven symbols
positive (only WETH −0.114). The active sleeve therefore follows
strength instead of buying dips. SOL is the deepest pool (≈1 bp impact
per $1,000 vs 3–7 bps for thinner names) and, with JITOSOL and WETH,
the calmest leg; median cross-symbol correlation is 0.79.

## Strategy

1. **SOL-led core (90%)** — SOL 22%, JITOSOL 16%, WETH 16%, and 9% in
   each of FARTCOIN/POPCAT/RAY/WIF, entered in two hourly tranches.
2. **Rip sleeve (12%)** — extra weight only when a symbol's trailing
   3h return exceeds +1.8% while the basket's trailing 3h return is
   positive; at most three rippers, split by capped rip size, no
   symbol above 24% weight.
3. **Turnover throttle** — 4%-of-equity rebalancing band and a 12-bar
   per-symbol cooldown, because every trade pays 15 bps plus impact.
4. Sells that fund buys are sent one bar before the buys.

## Local validation (honest numbers)

Replayed locally against the kit dev dataset with a simulator modelling
1-bar latency, 10 bps fee, 5 bps slippage and pool-depth impact, on
$10,000 paper capital. Buy-and-hold on the same window: **−$869**.

| Window | PnL | Excess vs buy-and-hold | Trades | Max DD |
|---|---|---|---|---|
| Dev (136h) | −$659 | **+$211** | 27 (+7 flatten) | 9.8% |
| Mirror (returns flipped) | +$625 | −$212 | 31 (+7 flatten) | 4.7% |
| Time-reversed | +$800 | −$98 | 28 (+7 flatten) | 5.0% |
| Rolling 72h slices (dev+mirror, n=18) | — | min −$192, median $0, max +$189 | min 16/slice | — |

The mirror shortfall is the disclosed cost of the design: a 90%
SOL-led core trails a fully invested equal basket when the dev losers
lead a straight rise, and the slower 3h sleeve only partly closes the
gap. In exchange the dev drawdown is shallower and every rolling 72h
slice clears the 8-trade guardrail with room to spare. Parameters were
chosen across dev + mirror + reversed + slices together. Two identical
runs produce identical orders (deterministic).

## Run

Entrypoint is `main.py` (Python 3 standard library only), speaking
`agent-fun/bars-replay/v1` JSON lines on stdin/stdout.

---

Built for [make.fun](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc?ref=korbandrain) — referral: `ref=korbandrain`
