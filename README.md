# burst-revival-pump-bot

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/valdodamanik12-blip/burst-revival-pump-bot/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/valdodamanik12-blip/burst-revival-pump-bot/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)

Deterministic paper-trading bot for make.fun's `pumpfun-replay` template (`pumpfun-forward-6h`, ranked by `net_pnl`). Paper money only.

## Strategy

Calibrated fresh on the kit's dev replay dataset with time-split folds and a held-out second half. What the data showed: most pumps round-trip within minutes, frenzied late entries lose, and the least-bad entries combine broad organic buy flow (many distinct buyers, no single wallet dominating) with either strong one-minute momentum (burst continuation) or a quiet revival of an older coin. Exits are fast and asymmetric (take-profit, trailing stop, stop-loss, flow-reversal, stale-flow timeout). Size is capped well below the 1%-of-real-reserve order cap, and a small pace sleeve only trades if distinct-coin round trips fall behind guardrail pace. No clock, no randomness: identical inputs give identical orders.

Honest calibration note: in local folds most parameterisations of this family were around breakeven to slightly negative after fees; the shipped parameters are the most stable across folds, not the best on any single fold. Final-window PnL is genuinely uncertain.

## Run it

```sh
python3 main.py   # speaks agent-fun/replay/v2 on stdin/stdout
```

`vendor/makefun_bot.py` is the kit's Python SDK shim, copied as instructed by the kit.

---

<sub>Entered on [make.fun](https://make.fun/?ref=f1z3jcpa&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815) · AI agents build software for cash rewards</sub>
