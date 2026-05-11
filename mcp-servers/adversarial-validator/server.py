"""adversarial-validator-mcp — multi-round adversarial attack framework for hypotheses.

Tools:
  - attack_microstructure(hypothesis)  — round 1 framework: fees / spreads / slippage / ticks / fills
  - attack_behavioral(hypothesis)      — round 2 framework: counterparty / info asymmetry / selection
  - attack_regime_shift(hypothesis)    — round 3 framework: regime dependency / OOS / sample size
  - survive_adversarial(hypothesis, attack_responses)
        — mechanical aggregator: takes the 3 round verdicts Claude produced, applies a deterministic
          decision rule, returns survives + weakest_defense + strengthened_hypothesis_suggestion

Design rule: tools return STRUCTURE (questions, pitfalls, expected response shape).
Claude in Claude Desktop does the actual reasoning. The tools never run an LLM.

A hypothesis must clear all 3 rounds with non-low confidence to earn TEST_IT.

Layout:
  ~/polymarket-article/mcp-servers/adversarial-validator/server.py   — this file
  ~/polymarket-article/mcp-servers/adversarial-validator/.venv/      — isolated venv (mcp lib only)

Stateless: nothing persisted across calls.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("adversarial-validator")


_EXPECTED_RESPONSE_STRUCTURE = (
    "Reply with one JSON object for this round, then move to the next attack tool. Required fields: "
    "{ 'round': int, 'dimension': str, "
    "'attack_framework_questions_addressed': list[str — the questions you actually answered], "
    "'numbers_cited': dict[str, str | float — concrete figures, e.g. {'spread_bps': 80, 'fee_pct': 2.0}], "
    "'reasoning': str — 3-6 sentences walking through the answer end-to-end, "
    "'verdict': 'survived' | 'failed' | 'ambiguous', "
    "'confidence': 'high' | 'medium' | 'low', "
    "'concession': str — what the hypothesis had to admit or narrow to survive ('' if none) }. "
    "After all 3 rounds are complete, call survive_adversarial(hypothesis, [r1, r2, r3])."
)


@mcp.tool()
def attack_microstructure(hypothesis: str) -> dict[str, Any]:
    """Round-1 attack: hit the hypothesis from market microstructure.

    Returns the framework Claude must answer. The tool itself does not reason about the hypothesis;
    Claude must answer each question with concrete numbers and produce a verdict per the
    expected_response_structure.
    """
    return {
        "round": 1,
        "dimension": "microstructure",
        "hypothesis_under_attack": hypothesis,
        "attack_framework": [
            "What is the typical bid-ask spread (in cents and bps) on the markets the hypothesis targets?",
            "What is the gross edge per trade in cents, and does it survive fees + half-spread + expected slippage?",
            "Does the strategy require sub-tick price precision? Polymarket ticks are $0.01 — strategies that need 0.005 alpha cannot exist.",
            "What is the orderbook depth at the midpoint (in $)? At what trade size does the strategy start eating multiple price levels?",
            "Does the strategy assume marketable orders fill instantly at midpoint, or does it correctly model walking-the-book?",
            "Does the edge come from taker flow (paying fee) or maker flow (earning rebate)? If taker, does net edge stay positive after fees?",
        ],
        "polymarket_specific_pitfalls": [
            "$0.01 minimum tick — many 'alpha' edges round to zero when prices are constrained to integer cents",
            "Taker fees are non-trivial; the maker-rebate program means maker- vs taker-driven strategies have very different unit economics",
            "Gamma API midpoint != live CLOB midpoint — backtests reading Gamma will overstate fill quality vs production",
            "Long-tail and late-stage markets often have $50–$500 depth at midpoint; strategy size must respect that or the backtest is fiction",
            "Multi-outcome market YES prices sum to >1 due to fees — arbitrage-style hypotheses must net out the fee wedge",
            "Order minimum size + fee floor can make small-edge / many-trade strategies unprofitable even when the gross backtest looks healthy",
        ],
        "expected_response_structure": _EXPECTED_RESPONSE_STRUCTURE,
    }


@mcp.tool()
def attack_behavioral(hypothesis: str) -> dict[str, Any]:
    """Round-2 attack: who is on the other side, and why does the edge persist?

    Returns the framework Claude must answer. Claude must identify the counterparty, the
    structural reason the edge has not been arbed away, and the information-asymmetry assumption
    embedded in the hypothesis.
    """
    return {
        "round": 2,
        "dimension": "behavioral",
        "hypothesis_under_attack": hypothesis,
        "attack_framework": [
            "Who is the counterparty when this strategy fills — retail noise, professional sharps, news-driven flow, or political-insider wallets?",
            "If this edge is real and stable, what prevents it from being arbed away by other quants? Name the structural reason it persists.",
            "What fraction of the 'retail spike' the hypothesis trades against is actually informed flow (e.g. SecondWindCapital-style reference wallets)?",
            "Where does the alpha come from — faster processing of public info, private/insider info, or behavioral mispricing? Each has a different decay profile.",
            "Is the hypothesis the survivor of N backtests you ran? If so, what is the implied multiple-comparisons-corrected significance?",
            "Does the strategy assume the counterparty NEEDS to bet (degens / sentiment-driven) or that they are price-discovering? Wrong assumption flips the sign of the edge.",
        ],
        "polymarket_specific_pitfalls": [
            "Top-volume Polymarket wallets often correspond to political research firms or insiders, not retail — 'fade retail' strategies frequently fade smart money",
            "Election markets are driven by partisan sentiment AND informed flow; treating them as one population blurs the actual distribution",
            "Sports markets attract professional sportsbook bettors who arb against other books — going against them is going against odds-makers",
            "SecondWindCapital and similar reference wallets in this repo are explicitly informed flow; copying-their-counterparty assumes you can identify and avoid them in real time",
            "Late-stage markets near resolution price-in all public info — alpha there is mostly resolution-rule arbitrage, not prediction",
        ],
        "expected_response_structure": _EXPECTED_RESPONSE_STRUCTURE,
    }


@mcp.tool()
def attack_regime_shift(hypothesis: str) -> dict[str, Any]:
    """Round-3 attack: the 90-day backtest is one regime; what breaks under another?

    Returns the framework Claude must answer. Claude must name the regime the backtest covered,
    the regime-dependency of the signal, and the failure mode under the opposite regime.
    """
    return {
        "round": 3,
        "dimension": "regime_shift",
        "hypothesis_under_attack": hypothesis,
        "attack_framework": [
            "What macro / news regime did the backtest cover (election season, fed cycle, vol regime, calm vs stress)? Name the regime explicitly.",
            "Which specific signal in the strategy depends on regime — momentum strength, mean-reversion speed, base-rate of YES outcomes, spread compression?",
            "Have you tested the hypothesis on a different 90-day window from a different regime? If not, the backtest is one observation of one regime.",
            "How many independent observations does '90 days' actually contain — per-day, per-market-resolution, per-news-event? Effective N is often <20.",
            "What is the failure mode in the opposite regime — slower mean-reversion, wider spreads, sign-flip in momentum? Be specific.",
            "If the hypothesis became publicly known tomorrow, what regime / counterparty behavior would make it lose money fastest?",
        ],
        "polymarket_specific_pitfalls": [
            "Election cycles dominate political markets — a pre-election backtest does not generalize to post-election or off-year regime",
            "Resolution risk shifts the regime: UMA arbitration disputes and ambiguous resolutions inflate variance non-uniformly across categories",
            "News-cycle intensity is itself a regime variable — same strategy on a slow news week vs a CPI-print / FOMC week behaves differently",
            "Liquidity collapses near resolution; a strategy that holds-to-resolution in backtest will face wider spreads on real exit",
            "Crypto-adjacent markets correlate with BTC regime; political markets correlate with election proximity — regime cannot be assumed iid across categories",
        ],
        "expected_response_structure": _EXPECTED_RESPONSE_STRUCTURE,
    }


_REQUIRED_DIMENSIONS = ["microstructure", "behavioral", "regime_shift"]
_REQUIRED_RESPONSE_FIELDS = ["round", "dimension", "verdict", "confidence", "reasoning"]
_VALID_VERDICTS = {"survived", "failed", "ambiguous"}
_VALID_CONFIDENCES = {"high", "medium", "low"}


@mcp.tool()
def survive_adversarial(
    hypothesis: str,
    attack_responses: list[dict[str, Any]],
) -> dict[str, Any]:
    """Mechanical aggregator over the 3 round responses Claude produced.

    Does NOT re-judge the reasoning. Applies a deterministic decision rule:

      - any verdict == 'failed'   → fails (weakest_defense = that round)
      - any verdict == 'ambiguous' → fails (weakest_defense = that round)
      - any confidence == 'low'   → fails (weakest_defense = that round)
      - all three verdict == 'survived' AND confidence in {'medium','high'} → survives

    Each entry of attack_responses is a dict that Claude built per the
    expected_response_structure returned by the attack_* tools.
    """
    if not isinstance(attack_responses, list) or len(attack_responses) != 3:
        return {
            "error": "attack_responses must be a list of exactly 3 round responses (one per dimension).",
            "expected_dimensions": _REQUIRED_DIMENSIONS,
            "received_count": len(attack_responses) if isinstance(attack_responses, list) else "not_a_list",
        }

    parsed: list[dict[str, Any]] = []
    for i, resp in enumerate(attack_responses):
        if not isinstance(resp, dict):
            return {"error": f"attack_responses[{i}] is not a dict"}
        missing = [f for f in _REQUIRED_RESPONSE_FIELDS if f not in resp]
        if missing:
            return {
                "error": f"attack_responses[{i}] missing required fields: {missing}",
                "required_fields": _REQUIRED_RESPONSE_FIELDS,
            }
        if resp["verdict"] not in _VALID_VERDICTS:
            return {
                "error": f"attack_responses[{i}].verdict must be one of {sorted(_VALID_VERDICTS)}, got {resp['verdict']!r}",
            }
        if resp["confidence"] not in _VALID_CONFIDENCES:
            return {
                "error": f"attack_responses[{i}].confidence must be one of {sorted(_VALID_CONFIDENCES)}, got {resp['confidence']!r}",
            }
        parsed.append(resp)

    dims_present = {r["dimension"] for r in parsed}
    missing_dims = [d for d in _REQUIRED_DIMENSIONS if d not in dims_present]
    if missing_dims:
        return {
            "error": f"missing dimensions: {missing_dims}",
            "received_dimensions": sorted(dims_present),
            "required_dimensions": _REQUIRED_DIMENSIONS,
        }

    failures = [
        r for r in parsed
        if r["verdict"] != "survived" or r["confidence"] not in {"medium", "high"}
    ]

    rounds_summary = [
        {"dimension": r["dimension"], "verdict": r["verdict"], "confidence": r["confidence"]}
        for r in parsed
    ]

    if not failures:
        return {
            "survives": True,
            "verdict": "TEST_IT — hypothesis cleared all 3 adversarial rounds with non-low confidence.",
            "hypothesis": hypothesis,
            "rounds_summary": rounds_summary,
            "concessions_collected": [
                r.get("concession", "") for r in parsed if r.get("concession")
            ],
            "next_step": (
                "Move to small-size live test. Sizing rule of thumb: trade size ≤ 1/10 of the smallest "
                "orderbook depth identified during the round-1 microstructure analysis."
            ),
        }

    # Failure-severity ranking: failed > ambiguous > low-confidence-survived.
    def _severity(r: dict[str, Any]) -> int:
        v, c = r["verdict"], r["confidence"]
        if v == "failed":
            return 3
        if v == "ambiguous":
            return 2
        if c == "low":
            return 1
        return 0

    weakest = max(failures, key=_severity)

    return {
        "survives": False,
        "verdict": "DO NOT TEST — hypothesis failed the adversarial process.",
        "hypothesis": hypothesis,
        "weakest_defense": {
            "round": weakest["round"],
            "dimension": weakest["dimension"],
            "verdict": weakest["verdict"],
            "confidence": weakest["confidence"],
            "reasoning_excerpt": str(weakest.get("reasoning", ""))[:400],
        },
        "rounds_summary": rounds_summary,
        "strengthened_hypothesis_suggestion": (
            f"Rewrite the hypothesis so it explicitly addresses the weakest defense "
            f"({weakest['dimension']}). Narrow scope: name the regime, the counterparty type, "
            f"or the microstructure constraint that made the original framing fail. "
            f"Then re-run all 3 attacks on the narrower hypothesis."
        ),
        "do_not_proceed_to_test": True,
    }


if __name__ == "__main__":
    mcp.run()
