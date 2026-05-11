# strategy-validator

a discipline pipeline for AI agents that trade Polymarket.

5 MCP servers + a markdown skill that runs every hypothesis through 5 checks before backtest, then 3 rounds of adversarial attacks, then iterative rework if needed, then backtest, then paper trading.

written for Claude Desktop. portable to any MCP-capable client.

## what's in here

```
strategy-validator/
├── strategy_validator.md            <- the file. universal framework + 6 Polymarket-specific failure modes
├── docs/
│   ├── pipeline.md                  <- 7-stage discipline pipeline reference
│   └── reference_wallet.md          <- SecondWindCapital trader profile (used as comparison baseline)
└── mcp-servers/
    ├── memory/                      <- key-value store across sessions (mine, 6 tools)
    ├── polymarket-research/         <- market data, validator, rework loop, backtest (mine, 11 tools)
    ├── adversarial-validator/       <- 3-round attacks (mine, 4 tools)
    ├── news/                        <- credit to jmanek/google-news-trends-mcp (5 tools)
    └── polymarket-paper-trader/     <- credit to agent-next (30 tools)
```

86 tools across 5 servers. the actual product is `strategy_validator.md`. the servers are wiring.

## the discipline pipeline

each hypothesis passes through 7 stages. each stage filters out specific failure modes.

1. **pre-flight observation** - look at the data first. wallet behavior, news lag, structural mispricings
2. **hypothesis formulation** - tied to specific observations by memory key
3. **strategy validator** - 5 universal criteria + 6 Polymarket-specific failure modes
4. **adversarial pass** - 3 rounds: microstructure, behavioral, regime-shift
5. **iterative REWORK** - up to 3 iterations if validator says REWORK
6. **backtest** - only survivors reach nautilus_trader
7. **paper trading** - only backtest winners with positive metrics

see `docs/pipeline.md` for the full reference.

## the rule

discipline isn't refusing to trade. it's knowing which layer caught what, and having the answer in your hand before any capital moves.

## installation

each server has its own README with install steps. quick version:

```bash
git clone https://github.com/[your-handle]/strategy-validator
cd strategy-validator

# install the 3 servers in this repo
for s in memory polymarket-research adversarial-validator; do
  pip install -r mcp-servers/$s/requirements.txt
done

# install the 2 external servers
pip install polymarket-paper-trader
uvx --help && echo "uvx ready for news server" || echo "install uvx first"
```

## Claude Desktop config

add to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "memory": {
      "command": "python3",
      "args": ["/path/to/strategy-validator/mcp-servers/memory/server.py"]
    },
    "polymarket-research": {
      "command": "python3",
      "args": ["/path/to/strategy-validator/mcp-servers/polymarket-research/server.py"],
      "env": {
        "POLYMARKET_RESEARCH_ROOT": "/path/to/your/research-root"
      }
    },
    "adversarial-validator": {
      "command": "python3",
      "args": ["/path/to/strategy-validator/mcp-servers/adversarial-validator/server.py"]
    },
    "news": {
      "command": "uvx",
      "args": ["google-news-trends-mcp"]
    },
    "polymarket-paper-trader": {
      "command": "python3",
      "args": ["-m", "polymarket_paper_trader"]
    }
  }
}
```

on Windows + WSL, wrap each `python3 ...` with `wsl.exe -d Ubuntu bash -c "..."`.

## how to use strategy_validator.md

drop the file into your agent's context as a skill or system prompt. when the agent wants to test a trading hypothesis, it should call `get_strategy_validator()` from the polymarket-research server (or just reference the file directly), apply the 5 criteria literally, output a verdict with all required fields.

the file is opinionated. it tells the agent not to please you. it tells the agent to distinguish correlation from causation. it tells the agent that "edge that looks 90% likely to work" is not the same as "edge that you can defend with concrete numbers".

read `strategy_validator.md` end to end before using it. it's 230 lines.

## research root setup

the polymarket-research server expects this directory structure at `POLYMARKET_RESEARCH_ROOT` (default `~/.strategy-validator/research/`):

```
research-root/
├── data/
│   ├── markets.json                          <- snapshot of active markets
│   ├── reference_wallet_trades.json          <- comparison baseline data
│   ├── backtest_runs/                        <- backtest outputs
│   └── rework_sessions/                      <- iterative rework history
├── docs/
│   └── strategy_validator.md                 <- copy of the validator file
├── scripts/
│   └── _mcp_run_backtest.py                  <- nautilus_trader runner
└── .venv/                                    <- python env with nautilus_trader
```

minimal setup: copy `strategy_validator.md` into `research-root/docs/`. the other paths are only needed if you want backtest and rework features.

## attribution

3 servers in this repo are mine. 2 are not:

- `news/` - https://github.com/jmanek/google-news-trends-mcp
- `polymarket-paper-trader/` - https://github.com/agent-next/polymarket-paper-trader

each external server README points to its source. install them from upstream, not from this repo.

## article

this repo is the system from `[link to article]`. read the article for context on why each piece exists. read this README for how to run it.

## license

MIT. do what you want with it.

## contact

build something on top of this and i'd want to see it. https://t.me/+Yjby7nyX6h00NzY6
