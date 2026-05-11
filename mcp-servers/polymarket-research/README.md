# polymarket-research MCP server

the heart of the discipline pipeline. market data, the strategy validator, pre-flight observation, iterative rework loop, backtest engine wrapper.

## tools (11)

market data:
- `list_markets(category, limit)` - read local markets.json snapshot
- `get_market(slug)` - live snapshot from Polymarket Gamma API
- `get_market_trades(slug, days)` - trade aggregate from Polymarket data-api

validation:
- `get_strategy_validator()` - return strategy_validator.md content
- `preflight_observe_and_suggest(observations)` - ground hypotheses in edge taxonomy

iterative rework:
- `start_rework_session(hypothesis, verdict)` - begin rework loop
- `submit_rework_iteration(session_id, h_n)` - revalidate revised hypothesis
- `get_rework_session(session_id)` - full rework history

backtest:
- `run_backtest(strategy_code, markets, ...)` - run nautilus_trader backtest
- `get_backtest_results(run_id)` - read prior run JSON
- `compare_to_reference(metrics)` - diff against reference wallet

## installation

```bash
cd mcp-servers/polymarket-research
pip install -r requirements.txt
```

## setup

the server expects a project root with this structure:

```
research-root/
├── data/
│   ├── markets.json
│   ├── reference_wallet_trades.json
│   ├── backtest_runs/
│   └── rework_sessions/
├── docs/
│   └── strategy_validator.md
├── scripts/
│   └── _mcp_run_backtest.py
└── .venv/
```

default location: `~/.strategy-validator/research/`

override with environment variable:
```bash
export POLYMARKET_RESEARCH_ROOT=/path/to/your/root
```

note: `run_backtest` runs nautilus_trader with user-supplied Python code. local-only by design. don't expose this server over the network.

## Claude Desktop config

```json
{
  "mcpServers": {
    "polymarket-research": {
      "command": "python3",
      "args": ["/path/to/strategy-validator/mcp-servers/polymarket-research/server.py"],
      "env": {
        "POLYMARKET_RESEARCH_ROOT": "/path/to/your/research-root"
      }
    }
  }
}
```

## the strategy validator

`get_strategy_validator()` returns the contents of `strategy_validator.md` at the root of this repo. that file is the discipline framework - 5 universal criteria + 6 Polymarket-specific failure modes. read it before using the server.
