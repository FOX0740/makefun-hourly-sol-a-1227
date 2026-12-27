[![make.fun · u-anhtan7d123-hourly-solana-trading-bb48c7e2](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/FOX0740/makefun-hourly-sol-a-1227/rank.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/FOX0740/makefun-hourly-sol-a-1227/reward.svg)](https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2?utm_source=github&utm_medium=readme&utm_campaign=u-anhtan7d123-hourly-solana-trading-bb48c7e2)

# Hourly Solana Trading — breakout momentum, vol-gated

Entry for https://make.fun/bounty/u-anhtan7d123-hourly-solana-trading-bb48c7e2

A deterministic paper-trading bot for the hourly bars-replay
universe. It buys only confirmed strength — a 16-bar breakout with
EMA trend agreement and 12-bar momentum that clears a volatility
hurdle — holds at most three names sized down as volatility rises,
and exits mechanically on an 8% stop, a trailing give-back, or a
trend roll-over. Mostly cash in chop; riding leaders in a rally.

Dev `grade-local` (process driver): net PnL **-77.10 USDC** vs
buy-and-hold baseline **-869.34 USDC** on the same dev window;
20 trades, max drawdown 1.5%, guardrails met. (A relaxed entry gate
graded worse, -168.74 USDC, and was reverted.)

`main.py` is the strategy (Python standard library only);
`vendor/makefun_bars.py` is the kit's protocol shim. Paper money only.
