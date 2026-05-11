# adversarial-validator MCP server

3 rounds of structured attacks against any hypothesis that survived the strategy validator. each round produces a framework, not a verdict - the agent must answer with concrete numbers.

## tools (4)

- `attack_microstructure(hypothesis)` - does edge survive fees, spread, slippage?
- `attack_behavioral(hypothesis)` - who is the counterparty? why does the edge persist?
- `attack_regime_shift(hypothesis)` - what kills it in a different regime?
- `survive_adversarial(hypothesis, attack_responses)` - aggregate verdict across 3 rounds

## design principle

the server is a framework, not intelligence. it returns the structured questions the agent must answer. the agent does the actual reasoning with concrete numbers, evidence sources, and concessions.

each attack round expects:
- `attack_framework_questions_addressed` - which framework questions were answered
- `numbers_cited` - concrete data backing the response
- `reasoning` - how the numbers connect to the hypothesis
- `verdict` - survived / killed
- `confidence` - low / medium / high
- `concession` - what's the hypothesis explicitly NOT robust to

## installation

```bash
cd mcp-servers/adversarial-validator
pip install -r requirements.txt
```

## Claude Desktop config

```json
{
  "mcpServers": {
    "adversarial-validator": {
      "command": "python3",
      "args": ["/path/to/strategy-validator/mcp-servers/adversarial-validator/server.py"]
    }
  }
}
```

## why 3 rounds, not 1

microstructure, behavioral, and regime-shift catch different failure modes. a strategy can be fine on fees but have no counterparty. it can be fine on counterparty but die in the next regime. forcing all 3 questions makes each hypothesis explicit about what regime it actually lives in.
