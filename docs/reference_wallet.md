# Reference Wallet

A real Polymarket wallet pulled from the public monthly leaderboard. Used as a **baseline for comparison** in backtests — not as our own account, not as a strategy to copy. The article must frame this as "an external trader we benchmark against," never as the author.

## Identity

| Field | Value |
| --- | --- |
| Alias | `SecondWindCapital` |
| Address | `0x8c80d213c0cbad777d06ee3f58f6ca4bc03102c3` |
| Leaderboard rank | #1 monthly (snapshot 2026-04-30) |
| Leaderboard P&L (monthly) | +$97,810 |
| Leaderboard volume (monthly) | $5,796,832 |
| Profile URL | https://polymarket.com/profile/0x8c80d213c0cbad777d06ee3f58f6ca4bc03102c3 |

## Why this wallet

Selected against the brief: active in the last 3 months, ≥200 trades, trades inside our `politics / sports / crypto` universe, and a strategy that is legible from the on-chain trail.

Alternatives considered and rejected:

- `Lakersfan111`, `bossoskil1`, `JuicySlots`, `ERN993` — pure NBA / pure sports — no politics or crypto coverage, would force a single-category benchmark.
- `cry.eth2` — 2,000 trades in <24h with $4.78 average size, looks like an autoscalper bot rather than a readable strategy.
- `HimReaper2` — 35 trades over 90d, fails the 200+ floor.
- `ExitLiquidty` — crypto-heavy but no politics or sports presence.
- `TheQuietRisk` — large geopolitical positions but almost no politics/sports labels visible in slugs.

`SecondWindCapital` covers all three categories, has ~50× the trade-count threshold, and the on-chain pattern reads as a coherent macro + event-driven book rather than HFT noise.

## 90-day stats (window: 2026-01-30 → 2026-04-30)

Sourced from `https://data-api.polymarket.com/activity?user=<addr>&type=TRADE` (paginated by descending timestamp, sliced by `end` once the offset cap was hit). Full dump: [`data/reference_wallet_trades.json`](../data/reference_wallet_trades.json).

| Metric | Value |
| --- | --- |
| Activity records | 4,734 |
| Trade records | 4,570 (BUY 4,028 / SELL 542) |
| Unique markets touched | 43 |
| Avg trade size (USDC) | $1,129 |
| Total trade notional | $5,161,646 |
| REDEEM events | 12 |
| MAKER_REBATE events | 3 |
| REWARD events | 59 |
| YIELD events | 90 |
| Approx cash-flow P&L (incl. open positions) | +$940,142 |
| Closed-market sample size | 18 markets |
| Closed-market win rate | 17/18 ≈ 94% |

### Caveats on the numbers

- The cash-flow P&L includes **unrealized** moves — losers like the four NBA games on 2026-04-29 are still open at the snapshot timestamp.
- The 94% closed win rate is computed on only 18 markets (mostly redeemed positions plus a few fully-sold ones), so it is **not** a stable estimator of the trader's edge.
- The 4,028 BUY vs. 542 SELL skew is consistent with a holder who exits via redemption at market resolution rather than secondary-market sells.
- The leaderboard's $97,810 monthly P&L uses Polymarket's own accounting; we should reconstruct P&L from the raw activity stream rather than trust either figure on its own.

## Category breakdown (by trade count, classifier on slug + title)

| Category | Trades | Share |
| --- | --- | --- |
| politics | 3,197 | 70% |
| sports | 1,064 | 23% |
| other | 309 | 7% |
| crypto | 0 | 0% |

So the wallet is **politics-heavy with a sports satellite**. Crypto coverage is effectively zero — this needs to be flagged in the article: when our backtest covers crypto markets, this baseline has nothing to compare against in that category.

## Top winning markets (90d, cash-flow)

| P&L | Category | Trades | Market |
| ---: | :--- | ---: | :--- |
| +$568,427 | sports | 10 | UFC 326: Oliveira vs. Holloway |
| +$315,048 | sports | 289 | Australian Open: Alcaraz vs. Zverev |
| +$279,849 | politics | 417 | Will Gavin Newsom win the 2028 US Presidential Election? |
| +$241,017 | politics | 139 | US strikes Iran by February 28, 2026? |
| +$234,855 | politics | 434 | US forces enter Iran by April 30? |
| +$219,263 | politics | 370 | US forces enter Iran by December 31? |
| +$167,578 | politics | 53 | US strikes Iran by March 31, 2026? |
| +$132,692 | sports | 0 (redeemed only) | Australian Open: Djokovic vs. Sinner |
| +$125,934 | sports | 84 | Will Elena Rybakina win the 2026 Women's Australian Open? |
| +$53,837 | politics | 169 | US strikes Iran by June 30, 2026? |

## Top losing markets (90d, cash-flow — many still open)

| P&L | Category | Trades | Market |
| ---: | :--- | ---: | :--- |
| −$304,406 | sports | 82 | Rockets vs. Lakers (NBA, 2026-04-29 — open) |
| −$284,463 | politics | 623 | Will the U.S. invade Iran before 2027? (open) |
| −$230,604 | sports | 80 | Magic vs. Pistons (NBA, 2026-04-29 — open) |
| −$174,712 | sports | 3 | Raptors vs. Cavaliers (NBA, 2026-04-29 — open) |
| −$93,112 | politics | 252 | Putin out as President of Russia by December 31, 2026? |
| −$74,551 | sports | 57 | UFC 327: Blaydes vs. Hokit |
| −$74,295 | sports | 13 | Will Manchester United FC win on 2026-02-10? |
| −$45,645 | sports | 175 | Monte Carlo Masters: Zverev vs. Sinner |
| −$44,557 | sports | 21 | BNP Paribas Open: Draper vs. Medvedev |
| −$35,369 | sports | 14 | Madrid Open: Bublik vs. Tsitsipas |

## Strategy hypotheses (from on-chain trail)

These are working hypotheses to compare against in backtest, not claimed facts.

1. **Iran-de-escalation thematic ladder.** Multiple "US strikes Iran by ⟨date⟩" / "US forces enter Iran by ⟨date⟩" markets at staggered maturities, all in the same direction. Suggests a directional view on US–Iran action being slower than the market priced, expressed as a calendar of NO contracts that resolve sequentially. Six of the top-7 winners are in this thread; the −$284k "Will the U.S. invade Iran before 2027?" position is the same trade still open.
2. **Long-tail political nominees, accumulated over hundreds of trades.** 417 trades on Newsom 2028 and similar stack-and-hold patterns on slow-moving political contracts — buying YES on a long-shot at decreasing prices over weeks/months. The 4,028 BUY vs. 542 SELL ratio is consistent with "accumulate then redeem" rather than "scalp the spread."
3. **High-conviction single-event sports bets.** UFC 326 made $568k off only 10 trades — effectively one big position with light follow-up. Same shape on the four NBA games on 2026-04-29 (3, 80, 82 trades each), where the wallet has stacked $700k+ of one-sided exposure on a single day's slate. These are bets, not market-making.
4. **Tennis tournament workflow.** Hundreds of trades per individual ATP/WTA match (Alcaraz/Zverev: 289 trades; Monte Carlo Sinner/Zverev: 175). Pattern suggests live in-play trading on momentum / scoreline shifts within a single match.
5. **Not a market maker.** Only 3 `MAKER_REBATE` events across 4,570 trades, and the BUY-heavy skew rules out a two-sided quoting strategy. Treat the wallet as a directional taker.
6. **No crypto coverage.** Zero trades in BTC/ETH/SOL/DOGE/XRP price markets in the window. Our crypto backtest cannot use this wallet as a baseline — we'd need a second reference wallet for that, or note the gap explicitly.

## Use in the backtest

- Treat this wallet as an **external benchmark**: when our strategy runs over the same window on the same markets, compare hit rate, P&L, and market selection. Do not aggregate our P&L with theirs.
- Re-derive P&L from `data/reference_wallet_trades.json` using fill price × size accounting rather than the leaderboard or the cash-flow approximation above.
- Flag in the article copy: "We compare against an active leaderboard trader (`SecondWindCapital`, 0x8c80…02c3) over the same 90-day window. They are not us."

## Reproduction

```python
# data-api activity, paginated DESC by timestamp
url = "https://data-api.polymarket.com/activity"
params = {
    "user": "0x8c80d213c0cbad777d06ee3f58f6ca4bc03102c3",
    "start": 1769731200,  # 2026-01-30 UTC
    "end":   1777507200,  # 2026-04-30 UTC
    "limit": 500,
    "offset": 0,
    "sortBy": "TIMESTAMP",
    "sortDirection": "DESC",
}
```

When `offset` reaches the API cap (HTTP 400 around 3,500 in this window), advance `end` to the oldest seen `timestamp - 1` and restart paging from `offset=0`. Snapshot generated 2026-04-30 by `/tmp/fetch_swc.py` (ad-hoc; not committed).
