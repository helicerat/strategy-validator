# polymarket-paper-trader MCP server

not written by me. credit to agent-next.

source: https://github.com/agent-next/polymarket-paper-trader

## tools (30)

paper trades against live Polymarket order books. bid-ask, fill simulation, fees, all real. no live capital, but everything else is.

includes: `init_account`, `buy`, `sell`, `place_limit_order`, `cancel_order`, `get_balance`, `portfolio`, `history`, `stats`, `list_orders`, `check_orders`, `get_order_book`, `list_markets`, `search_markets`, `get_market`, `get_event`, `get_markets_by_tag`, `get_tags`, `watch_prices`, `resolve`, `resolve_all`, `reset_account`, `backtest`, `leaderboard_card`, `leaderboard_entry`, `pk_battle`, `pk_card`, `stats_card`, `share_content`, `cancel_all_orders`.

## installation

follow the install instructions in the upstream repo. last working version i used was 0.1.7.

```bash
pip install polymarket-paper-trader==0.1.7
```

## Claude Desktop config

```json
{
  "mcpServers": {
    "polymarket-paper-trader": {
      "command": "python3",
      "args": ["-m", "polymarket_paper_trader"]
    }
  }
}
```

check the upstream repo for the current config syntax.

## why it's here

it's the only piece in the pipeline that runs against live market state. the validator + adversarial check the idea. the backtest checks the implementation on historical data. paper-trader checks behavior against real, current order books before risking actual capital.
