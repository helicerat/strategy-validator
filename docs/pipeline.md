# the discipline pipeline

every hypothesis passes through 7 stages. each stage filters out specific failure modes before the next one starts.

## 1. pre-flight observation

agent looks at the data before formulating anything. wallet behavior, news lag, structural mispricings. tool: `preflight_observe_and_suggest(observations)` from polymarket-research.

goal: ground every hypothesis in something you can actually see, not in a trading template.

## 2. hypothesis formulation

2-3 hypotheses, each tied to a specific observation by memory key (saved via `remember()` in memory server). entry, exit, sizing, target market - all explicit. no vague "i'll go long if it looks good".

## 3. strategy validator

5 universal criteria + 6 Polymarket-specific failure modes. file: `strategy_validator.md` at repo root.

5 criteria:
- clarity
- testability
- edge significance
- risk caps
- new vs baseline

6 known failure modes (Polymarket-specific):
- long-tail mean reversion below the friction floor
- forecasting-accuracy edge (Della Vedova, 2026)
- latency arbitrage via MCP (infeasible)
- news-stale price arbitrage without historical news index
- copy-trading without lag adjustment
- multi-instrument cross-market state

verdicts: TEST_IT / REWORK / DROP.

## 4. adversarial pass

3 rounds of attacks for every hypothesis that gets TEST_IT. tool: adversarial-validator server.

- `attack_microstructure(hypothesis)` - does edge survive fees and spread?
- `attack_behavioral(hypothesis)` - who is the counterparty?
- `attack_regime_shift(hypothesis)` - what kills it in another regime?

each round must be answered with concrete numbers, not opinions. final: `survive_adversarial()` aggregator.

## 5. iterative REWORK

if validator says REWORK, the agent gets up to 3 iterations. tool: `start_rework_session()` + `submit_rework_iteration()` in polymarket-research.

v2 must change something concrete from v1. after iteration 3, force-DROP if not promoted.

## 6. backtest

only hypotheses that survive validator + adversarial reach nautilus_trader. tool: `run_backtest()` in polymarket-research.

$1000 capital, max 5 markets per run. pre-committed parameters only - any undeclared filter is a discipline failure, not discipline.

## 7. paper trading

only backtest survivors with positive metrics get deployed. tool: `init_account()` + others in polymarket-paper-trader.

$1000 paper capital per hypothesis. live order books on real Polymarket. real fees and fills, no live capital at risk.

## the rule

each hypothesis dies at a specific layer for a specific reason. that's the point. discipline isn't refusing to trade. discipline is knowing which layer caught what, and having the answer in your hand before any capital moves.
