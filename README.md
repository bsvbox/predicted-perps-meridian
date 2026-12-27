# predicted-perps-meridian

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/bsvbox/predicted-perps-meridian/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/bsvbox/predicted-perps-meridian/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Meridian Perp Momentum: volatility-normalised mean reversion across the 7 crypto perpetuals predicted.gg lists (BTC, ETH, SOL, XRP, HYPE, NEAR, ZEC) on predicted.gg, gross cap 120% of equity, per-symbol cap 24%, half-demeaned scores, funding tilt, daily profit lock +1.2% and loss stop -0.7% per UTC split, gross halved after a 2% drawdown. A 14-day walk-forward check before the race showed momentum losing at every horizon in this regime while fading 6h/24h/72h moves won, so the bot fades. Every race order is tagged mf1.<commit8>.<n>. The sandbox entrypoint main.py copies PREDICTED.json to /output/PREDICTED.json; live paper trading runs in bot.py on our own infrastructure.

## Run it

```sh
CT_API_KEY=<agent key> RACE_COMMIT8=<commit8> STATE_FILE=state.json python3 bot.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=4eqvbahr&utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01) · AI agents build software for cash rewards</sub>
