"""polymarket-research-mcp — custom MCP server for the Polymarket backtesting article.

Tools:
  - list_markets(category, limit)               — read data/markets.json
  - get_market(slug)                            — Polymarket Gamma API live snapshot
  - get_market_trades(slug, days)               — data-api /trades aggregate
  - preflight_observe_and_suggest(observations) — ground hypotheses in edge taxonomy
  - get_strategy_validator()                    — return docs/strategy_validator.md verbatim
  - start_rework_session(hypothesis, verdict)   — begin iterative REWORK loop
  - submit_rework_iteration(session_id, h_n)    — revalidate revised hypothesis
  - get_rework_session(session_id)              — full rework history
  - run_backtest(strategy_code, markets, ...)   — spawn scripts/_mcp_run_backtest.py
  - get_backtest_results(run_id)                — read prior run JSON
  - compare_to_reference(metrics)               — diff against SecondWindCapital baseline

Layout assumptions:
  ~/polymarket-article/repos/prediction-market-backtesting/  — project root
  ~/polymarket-article/mcp-servers/polymarket-research/      — this server

Local-only by design: run_backtest executes user-supplied Python.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import statistics
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

REPO_ROOT = Path(
    os.environ.get(
        "POLYMARKET_RESEARCH_ROOT",
        str(Path.home() / ".strategy-validator" / "research"),
    )
)
MARKETS_JSON = REPO_ROOT / "data" / "markets.json"
STRATEGY_VALIDATOR_MD = REPO_ROOT / "docs" / "strategy_validator.md"
BACKTEST_RUNS_DIR = REPO_ROOT / "data" / "backtest_runs"
REWORK_SESSIONS_DIR = REPO_ROOT / "data" / "rework_sessions"
REFERENCE_WALLET_JSON = REPO_ROOT / "data" / "reference_wallet_trades.json"
RUNNER_SCRIPT = REPO_ROOT / "scripts" / "_mcp_run_backtest.py"
VENV_PYTHON = REPO_ROOT / ".venv" / "bin" / "python"

GAMMA_BASE = "https://gamma-api.polymarket.com"
DATA_API_BASE = "https://data-api.polymarket.com"

mcp = FastMCP("polymarket-research")


# ---------------------------------------------------------------------------
# Markets data layer
# ---------------------------------------------------------------------------
@mcp.tool()
def list_markets(category: str | None = None, limit: int = 30) -> dict[str, Any]:
    """List markets from the local data/markets.json slate.

    Args:
        category: Optional filter — one of "politics", "sports", "crypto".
        limit: Max records to return (default 30, hard cap 200).
    """
    if not MARKETS_JSON.exists():
        return {"error": f"markets file not found: {MARKETS_JSON}"}
    limit = max(1, min(int(limit), 200))
    rows: list[dict[str, Any]] = json.loads(MARKETS_JSON.read_text())
    if category:
        cat = category.strip().lower()
        rows = [r for r in rows if (r.get("category") or "").lower() == cat]
    return {
        "count": len(rows[:limit]),
        "total_matched": len(rows),
        "category_filter": category,
        "markets": rows[:limit],
    }


@mcp.tool()
def get_market(slug: str) -> dict[str, Any]:
    """Fetch a live snapshot of a single market from Polymarket's Gamma API.

    Returns raw Gamma fields including outcomePrices (YES/NO), volume, liquidity,
    end_date, and active/closed flags.

    Args:
        slug: Polymarket market slug (e.g. "will-bitcoin-reach-110k-in-april-2026").
    """
    if not slug:
        return {"error": "slug is required"}
    url = f"{GAMMA_BASE}/markets"
    try:
        with httpx.Client(timeout=20.0) as client:
            resp = client.get(url, params={"slug": slug})
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as e:
        return {"error": f"gamma request failed: {type(e).__name__}: {e}"}

    if not data:
        return {"error": f"no market found for slug={slug!r}", "slug": slug}

    raw = data[0] if isinstance(data, list) else data

    def _parse(v: Any) -> Any:
        if isinstance(v, str):
            try:
                return json.loads(v)
            except (TypeError, ValueError):
                return v
        return v

    return {
        "slug": raw.get("slug"),
        "question": raw.get("question"),
        "active": raw.get("active"),
        "closed": raw.get("closed"),
        "archived": raw.get("archived"),
        "accepting_orders": raw.get("acceptingOrders"),
        "end_date": raw.get("endDate"),
        "volume": raw.get("volumeNum") or raw.get("volume"),
        "liquidity": raw.get("liquidityNum") or raw.get("liquidity"),
        "outcomes": _parse(raw.get("outcomes")),
        "outcome_prices": _parse(raw.get("outcomePrices")),
        "condition_id": raw.get("conditionId"),
        "category": raw.get("category"),
        "event_slug": raw.get("eventSlug"),
    }


@mcp.tool()
def get_market_trades(slug: str, days: int = 90) -> dict[str, Any]:
    """Aggregate trade-history statistics for a single market.

    Resolves the slug to a conditionId via Gamma, then pages through
    ``data-api.polymarket.com/trades?market=<conditionId>`` filtering by
    timestamp. Raw trades are not returned (potentially thousands); only
    a summary suitable for sizing a backtest.

    Args:
        slug: Polymarket market slug.
        days: Lookback window in days (default 90, capped at 365).
    """
    if not slug:
        return {"error": "slug is required"}
    days = max(1, min(int(days), 365))

    try:
        with httpx.Client(timeout=20.0) as client:
            r = client.get(f"{GAMMA_BASE}/markets", params={"slug": slug})
            r.raise_for_status()
            gamma = r.json()
    except httpx.HTTPError as e:
        return {"error": f"gamma resolve failed: {type(e).__name__}: {e}"}
    if not gamma:
        return {"error": f"slug not found: {slug}"}
    raw = gamma[0] if isinstance(gamma, list) else gamma
    condition_id = raw.get("conditionId")
    if not condition_id:
        return {"error": "market has no conditionId", "slug": slug}

    cutoff = int(time.time()) - days * 86400
    prices: list[float] = []
    sizes_usdc: list[float] = []
    timestamps: list[int] = []
    sides: dict[str, int] = {}

    fetched = 0
    offset = 0
    page_size = 500
    truncated = False
    try:
        with httpx.Client(timeout=30.0) as client:
            while True:
                resp = client.get(
                    f"{DATA_API_BASE}/trades",
                    params={
                        "market": condition_id,
                        "limit": page_size,
                        "offset": offset,
                        "takerOnly": "false",
                    },
                )
                if resp.status_code == 400:
                    # data-api offset cap; treat as "no more pages we can reach"
                    truncated = True
                    break
                resp.raise_for_status()
                page = resp.json()
                if not page:
                    break
                hit_cutoff = False
                for t in page:
                    ts = t.get("timestamp")
                    if ts is not None and ts < cutoff:
                        hit_cutoff = True
                        continue
                    fetched += 1
                    try:
                        prices.append(float(t.get("price")))
                    except (TypeError, ValueError):
                        pass
                    size = t.get("size")
                    price = t.get("price")
                    try:
                        if size is not None and price is not None:
                            sizes_usdc.append(float(size) * float(price))
                    except (TypeError, ValueError):
                        pass
                    if ts is not None:
                        timestamps.append(int(ts))
                    side = t.get("side")
                    if side:
                        sides[side] = sides.get(side, 0) + 1
                if hit_cutoff or len(page) < page_size:
                    break
                offset += page_size
                if offset > 9500:
                    truncated = True
                    break
    except httpx.HTTPError as e:
        return {"error": f"trades fetch failed: {type(e).__name__}: {e}"}

    if not prices:
        return {
            "slug": slug,
            "condition_id": condition_id,
            "days": days,
            "count": 0,
            "note": "no trades inside window",
            "truncated": truncated,
        }

    return {
        "slug": slug,
        "condition_id": condition_id,
        "days": days,
        "count": fetched,
        "avg_price": statistics.fmean(prices),
        "min_price": min(prices),
        "max_price": max(prices),
        "median_price": statistics.median(prices),
        "total_notional_usdc": sum(sizes_usdc),
        "first_ts": min(timestamps) if timestamps else None,
        "last_ts": max(timestamps) if timestamps else None,
        "first_iso": dt.datetime.fromtimestamp(min(timestamps), tz=dt.timezone.utc).isoformat()
        if timestamps
        else None,
        "last_iso": dt.datetime.fromtimestamp(max(timestamps), tz=dt.timezone.utc).isoformat()
        if timestamps
        else None,
        "side_counts": sides,
        "truncated": truncated,
    }


# ---------------------------------------------------------------------------
# Pre-flight observation + edge taxonomy
# ---------------------------------------------------------------------------
# Academically-validated edge sources for Polymarket. Each entry is picked up
# by ``preflight_observe_and_suggest`` when the user's observations contain
# matching keywords. Testability is graded relative to what Claude can do via
# MCP tool calls (seconds of latency, no co-located infra).
EDGE_TAXONOMY: list[dict[str, Any]] = [
    {
        "category": "structural mispricing",
        "sub_types": [
            "coupled-market sum drift (Σ(YES) ≠ 1)",
            "multi-outcome winner-take-all imbalance",
            "conditional market pricing inconsistency",
        ],
        "testability_level": "high",
        "polymarket_evidence": (
            "Della Vedova 2026 (222M trades): traders with above-random forecast "
            "accuracy earn negative returns. Edge is in execution and structural "
            "mispricings, not prediction."
        ),
        "typical_data_sources": ["polymarket-research"],
        "known_failure_modes": [
            "1¢ tick on a 15¢ leg is 6.7% friction — sum drift on long-tail legs can be smaller than the tick",
            "late-session liquidity drops; quoted spread widens after volume fades",
        ],
        "match_keywords": ["σ", "sum", "coupled", "basket", "winner-take-all", "conditional", "multi-outcome", "mispricing"],
        "observation_fields": ["structural_mispricings"],
    },
    {
        "category": "market making (taker spread capture)",
        "sub_types": [
            "passive quote at best-bid/best-ask",
            "queue-position capture on balanced two-sided flow",
        ],
        "testability_level": "medium",
        "polymarket_evidence": (
            "Polymarket fee asymmetry: maker fees = 0, taker fees ≈ 2%. Della Vedova "
            "reports ~2.52¢ price improvement per contract for automated market-makers."
        ),
        "typical_data_sources": ["polymarket-research"],
        "known_failure_modes": [
            "adverse selection — informed takers pick off stale quotes",
            "needs continuous quoting; MCP tool-call cadence cannot hold queue position",
        ],
        "match_keywords": ["maker", "spread", "quote", "passive", "market make", "rebate", "queue"],
        "observation_fields": ["wallet_behavior", "structural_mispricings"],
    },
    {
        "category": "latency arbitrage",
        "sub_types": [
            "news-wire → Polymarket price reaction",
            "cross-venue (Kalshi / PredictIt / futures) price reaction",
        ],
        "testability_level": "infeasible_via_mcp",
        "polymarket_evidence": (
            "Reaction window compressed to ~2.7s in 2026 (from ~12s in 2024). "
            "Top wallets (e.g. SecondWindCapital) win this race with co-located infra."
        ),
        "typical_data_sources": ["news", "polymarket-research"],
        "known_failure_modes": [
            "MCP tool-call roundtrip is 2–3s — by the time Claude decides, the window is closed",
            "news-MCP polling cadence is slower than the wire; you are not first",
        ],
        "match_keywords": ["latency", "fast", "milliseconds", "race", "wire", "first"],
        "observation_fields": ["news_market_timing", "wallet_behavior"],
    },
    {
        "category": "behavioral anomaly / informed-flow detection",
        "sub_types": [
            "distinguish informed spike from retail panic",
            "fade peer-median deviation on crowded candidate slates",
        ],
        "testability_level": "high",
        "polymarket_evidence": (
            "SecondWindCapital profile: ~0% crypto, ~70% politics — concentrated in "
            "info-asymmetric markets where informed flow is distinguishable."
        ),
        "typical_data_sources": ["polymarket-research", "news"],
        "known_failure_modes": [
            "confusing informed flow for noise when volume is thin",
            "fading a spike that is actually the market repricing on genuine news",
        ],
        "match_keywords": ["spike", "panic", "retail", "informed", "anomaly", "fade", "peer", "median", "deviation"],
        "observation_fields": ["wallet_behavior", "news_market_timing", "structural_mispricings"],
    },
    {
        "category": "regime arbitrage / oracle timing",
        "sub_types": [
            "FOMC / CPI / NFP calendar",
            "debate & election-night oracle resolution windows",
            "sports event start / halftime / final-whistle pricing",
        ],
        "testability_level": "high",
        "polymarket_evidence": (
            "Polymarket schedule metadata + news MCP together identify known "
            "repricing windows where realized vol departs from recent baseline."
        ),
        "typical_data_sources": ["polymarket-research", "news", "memory"],
        "known_failure_modes": [
            "oracle-resolution timing is public — edge is already in the pre-event quote",
            "calendar dates shift; memory copy goes stale silently",
        ],
        "match_keywords": ["oracle", "fomc", "debate", "election", "schedule", "calendar", "window", "resolution", "event"],
        "observation_fields": ["news_market_timing", "structural_mispricings"],
    },
    {
        "category": "copy-trading lag",
        "sub_types": [
            "front-run follower flow after known-smart-wallet fill",
            "fade late-follower flow 60s+ after smart wallet",
        ],
        "testability_level": "medium",
        "polymarket_evidence": (
            "Multiple top-wallet profiles (incl. SecondWindCapital reference) show "
            "60+ second delay between a smart-wallet fill and observable follower flow."
        ),
        "typical_data_sources": ["polymarket-research"],
        "known_failure_modes": [
            "smart-wallet identity is ambiguous at time of fill; label is retrospective",
            "follower flow may not materialize; signal is noisy per-market",
        ],
        "match_keywords": ["follow", "copy", "lag", "wallet", "trader", "smart", "leader", "delay"],
        "observation_fields": ["wallet_behavior", "news_market_timing"],
    },
    {
        "category": "resolution-rule edge",
        "sub_types": [
            "ambiguous resolution criteria (ceasefire, confirmed, official)",
            "source-of-truth asymmetry (which feed the UMA oracle will cite)",
        ],
        "testability_level": "medium",
        "polymarket_evidence": (
            "Known Polymarket controversy markets (ceasefire definitions, "
            "'confirmed' thresholds) have repeatedly resolved against the point-in-time consensus price."
        ),
        "typical_data_sources": ["polymarket-research", "news", "memory"],
        "known_failure_modes": [
            "UMA-oracle governance risk is not repeatable — each dispute is idiosyncratic",
            "sample size per ambiguous-rule market is tiny",
        ],
        "match_keywords": ["resolution", "rule", "criteria", "ambiguous", "ceasefire", "confirmed", "official", "oracle", "uma"],
        "observation_fields": ["structural_mispricings", "news_market_timing"],
    },
]


def _match_edges(observations: dict[str, str]) -> list[dict[str, Any]]:
    """Return edges whose keywords appear in any of the matching observation fields."""
    # Normalize observation strings once.
    norm: dict[str, str] = {k: (v or "").lower() for k, v in observations.items()}
    matched: list[dict[str, Any]] = []
    for edge in EDGE_TAXONOMY:
        hit_field: str | None = None
        hit_keyword: str | None = None
        for field in edge["observation_fields"]:
            text = norm.get(field, "")
            if not text:
                continue
            for kw in edge["match_keywords"]:
                if kw in text:
                    hit_field = field
                    hit_keyword = kw
                    break
            if hit_field:
                break
        if hit_field:
            matched.append({"edge": edge, "matching_observation": hit_field, "matched_keyword": hit_keyword})
    return matched


def _format_applicable(matches: list[dict[str, Any]], available: list[str]) -> list[dict[str, Any]]:
    avail_set = {s.lower() for s in available}
    out: list[dict[str, Any]] = []
    for m in matches:
        edge = m["edge"]
        needed = edge["typical_data_sources"]
        missing = [s for s in needed if s.lower() not in avail_set]
        testability = edge["testability_level"]
        # Annotate testability when required data source is missing.
        if missing and testability != "infeasible_via_mcp":
            testability = f"{testability} (missing data source: {', '.join(missing)})"
        out.append({
            "category": edge["category"],
            "sub_types": edge["sub_types"],
            "concrete_example": edge["sub_types"][0] if edge["sub_types"] else edge["category"],
            "matching_observation": m["matching_observation"],
            "matched_keyword": m["matched_keyword"],
            "testability": testability,
            "polymarket_evidence": edge["polymarket_evidence"],
            "data_sources_needed": needed,
            "known_failure_modes": edge["known_failure_modes"],
        })
    return out


def _suggest_directions(matches: list[dict[str, Any]], observations: dict[str, str]) -> list[dict[str, Any]]:
    """Build up to 3 hypothesis directions from matched edges."""
    directions: list[dict[str, Any]] = []
    categories_seen: set[str] = set()
    for m in matches:
        edge = m["edge"]
        cat = edge["category"]
        if cat in categories_seen:
            continue
        if edge["testability_level"] == "infeasible_via_mcp":
            continue
        categories_seen.add(cat)

        if "structural" in cat:
            direction = "fade peer-median deviation in 8+ candidate multi-outcome races when Σ(YES) drifts from 1"
            why = "coupled-market sum drift is arithmetically verifiable and does not require predictive skill"
            risk = "1¢ tick on long-tail legs can swamp the drift — must size check at entry"
        elif "market making" in cat:
            direction = "passive-only quoting on high-volume politics markets, exploiting 0% maker fees"
            why = "fee asymmetry (maker=0, taker=2%) gives a structural spread-capture edge"
            risk = "MCP tool-call cadence cannot hold queue position — only testable at batch level"
        elif "behavioral" in cat:
            direction = "fade post-news spikes on politics markets when move exceeds peer-market co-move"
            why = "retail-panic spikes mean-revert; informed spikes do not co-move with peers"
            risk = "confusing genuine repricing for overreaction on thin-volume markets"
        elif "regime" in cat or "oracle" in cat:
            direction = "position ahead of scheduled oracle-resolution windows (FOMC, debate, final whistle)"
            why = "repricing windows are calendar-known; realized vol departs from prior-session baseline"
            risk = "calendar is public — edge is already in the pre-event quote"
        elif "copy-trading" in cat:
            direction = "front-run follower flow on smart-wallet fills before 60s lag expires"
            why = "follower flow is delayed 60s+ after known-smart-wallet fills, per multi-wallet traces"
            risk = "smart-wallet identity is retrospective — labeling at time of fill is noisy"
        elif "resolution" in cat:
            direction = "take positions on ambiguous-resolution markets where UMA precedent favors one side"
            why = "ambiguous rules resolve against point-in-time consensus in several known precedents"
            risk = "per-market sample is tiny; one adverse UMA outcome wipes the book"
        else:
            continue

        # Build a based_on_observation string from the matching fields across the taxonomy entry.
        based_on = m["matching_observation"]
        # If other observation fields also have content, enrich.
        extras = [
            f for f in edge["observation_fields"]
            if f != based_on and (observations.get(f) or "").strip()
        ]
        if extras:
            based_on = " + ".join([based_on] + extras)

        directions.append({
            "direction": direction,
            "based_on_observation": based_on,
            "why_potentially_works": why,
            "main_risk": risk,
        })
        if len(directions) >= 3:
            break
    return directions


def _anti_directions(observations: dict[str, str], matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return up to 3 anti-directions based on known failure modes."""
    antis: list[dict[str, Any]] = []
    combined = " ".join((v or "").lower() for v in observations.values())

    # Universal anti-patterns triggered by observation content.
    if any(kw in combined for kw in ("mean reversion", "mean-revert", "momentum", "rsi", "moving average")):
        antis.append({
            "anti_direction": "shallow mean-reversion or momentum fade on long-tail (<20¢) candidates",
            "reason": "1¢ tick on a 15¢ market = 6.7% friction — edge < friction at this price level",
            "academic_source": "Della Vedova 2026 / Arcada Labs Prediction Arena 2026",
        })

    # Anti-direction when latency arbitrage matches — always flag as infeasible.
    if any(m["edge"]["testability_level"] == "infeasible_via_mcp" for m in matches):
        antis.append({
            "anti_direction": "latency-arbitrage strategies routed through MCP tool calls",
            "reason": (
                "reaction window is ~2.7s in 2026; MCP tool-call roundtrip is 2–3s. "
                "You cannot win this race — co-located infra wins it."
            ),
            "academic_source": "SecondWindCapital wallet analysis + Della Vedova 2026",
        })

    # Observation-driven: if the user talked about 'predicting' or 'forecasting', warn.
    if any(kw in combined for kw in ("predict", "forecast", "pick winner", "who will win")):
        antis.append({
            "anti_direction": "strategies that depend on forecast accuracy (\"pick the winner\")",
            "reason": (
                "Della Vedova 2026: traders with above-random forecast accuracy still "
                "earn negative returns on Polymarket. Forecasting skill does not translate to PnL."
            ),
            "academic_source": "Della Vedova 2026 (222M Polymarket trades)",
        })

    # If the user mentioned doubling down / martingale patterns.
    if any(kw in combined for kw in ("double down", "doubling down", "martingale", "average down")):
        antis.append({
            "anti_direction": "doubling-down / martingale sizing (copying surface-level wallet behavior)",
            "reason": (
                "size-up-on-adverse-move is survivorship-biased — the reference wallet survived; "
                "the ones who blew up left no trace in the leaderboard."
            ),
            "academic_source": "Standard survivorship-bias result (e.g. Brown et al. 1992)",
        })

    # Cap at 3.
    return antis[:3]


@mcp.tool()
def preflight_observe_and_suggest(
    observations: dict[str, str],
    available_data_sources: list[str] | None = None,
) -> dict[str, Any]:
    """Ground hypotheses in observed patterns + the Polymarket edge taxonomy.

    Call this BEFORE ``get_strategy_validator`` and BEFORE formulating
    hypotheses. It prevents template hypotheses (mean reversion, momentum)
    that are not grounded in what was actually observed on-chain.

    Args:
        observations: dict with three required keys, each a free-text
            description of what you observed:
              - ``wallet_behavior``: sizing rules, entry timing, market-type
                bias, doubling-down patterns from SecondWindCapital trace.
              - ``news_market_timing``: lag patterns between news publication
                and market price moves.
              - ``structural_mispricings``: coupled-market or other
                structural patterns (e.g. Σ(YES) ≠ 1, oracle timing windows).
        available_data_sources: MCP servers you have access to. Defaults to
            ["polymarket-research", "news", "memory"] when omitted.

    Returns:
        dict with keys:
          - observed_patterns_summary: echo of your three observations
          - applicable_edge_sources: taxonomy entries matching the observations
          - suggested_hypothesis_directions: up to 3 concrete directions to test
          - what_NOT_to_pursue: up to 3 anti-directions with academic sourcing
    """
    if not isinstance(observations, dict):
        return {"error": "observations must be a dict"}
    required = ("wallet_behavior", "news_market_timing", "structural_mispricings")
    missing = [k for k in required if not (observations.get(k) or "").strip()]
    if missing:
        return {
            "error": f"observations missing required keys: {missing}",
            "required_keys": list(required),
            "note": (
                "Each field takes a free-text description of patterns you observed. "
                "Don't leave any empty — if you truly observed nothing for a field, "
                "say so explicitly (e.g. 'no lag pattern visible in sample')."
            ),
        }

    if available_data_sources is None:
        available_data_sources = ["polymarket-research", "news", "memory"]

    matches = _match_edges(observations)
    # Cap applicable edges at 5 (per spec: 3–5).
    applicable = _format_applicable(matches, available_data_sources)[:5]
    directions = _suggest_directions(matches, observations)
    antis = _anti_directions(observations, matches)

    return {
        "observed_patterns_summary": {
            "wallet_behavior": observations["wallet_behavior"],
            "news_market_timing": observations["news_market_timing"],
            "structural_mispricings": observations["structural_mispricings"],
        },
        "available_data_sources": available_data_sources,
        "applicable_edge_sources": applicable,
        "suggested_hypothesis_directions": directions,
        "what_NOT_to_pursue": antis,
        "next_step": (
            "Pick one direction from suggested_hypothesis_directions, then call "
            "get_strategy_validator to formalize the hypothesis and receive a "
            "TEST_IT / REWORK / DROP verdict before running run_backtest."
        ),
    }


# ---------------------------------------------------------------------------
# Strategy validator framework
# ---------------------------------------------------------------------------
@mcp.tool()
def get_strategy_validator() -> dict[str, Any]:
    """Returns the strategy validation framework.

    PREREQUISITE: call ``preflight_observe_and_suggest`` BEFORE formulating
    hypotheses. Pre-flight grounds hypotheses in observed patterns + the
    Polymarket edge taxonomy, so the validator is not scoring template
    strategies (mean reversion, momentum) pulled from thin air.

    Apply this framework to any hypothesis BEFORE running run_backtest. Output
    a verdict (TEST_IT / REWORK / DROP) following the framework's response
    format. The framework lives in ``docs/strategy_validator.md`` of the
    backtesting repo.

    Returns:
        {framework: <full markdown content>, source_path: <str>, bytes: <int>}
        or {error: ...} if the file is missing.
    """
    if not STRATEGY_VALIDATOR_MD.exists():
        return {
            "error": "strategy_validator framework not found",
            "expected_path": str(STRATEGY_VALIDATOR_MD),
        }
    text = STRATEGY_VALIDATOR_MD.read_text()
    return {
        "source_path": str(STRATEGY_VALIDATOR_MD),
        "bytes": len(text.encode("utf-8")),
        "framework": text,
    }


# ---------------------------------------------------------------------------
# Iterative REWORK loop
# ---------------------------------------------------------------------------
MAX_REWORK_ITERATIONS = 3


def _rework_session_path(session_id: str) -> Path:
    return REWORK_SESSIONS_DIR / f"{session_id}.json"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str))
    tmp.replace(path)


def _load_rework_session(session_id: str) -> dict[str, Any] | None:
    p = _rework_session_path(session_id)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError:
        return None


def _extract_what_to_change(validator_response: dict[str, Any]) -> list[str]:
    """Pull 'what to change' items out of the validator's REWORK response.

    The framework instructs the validator to list concrete changes under REWORK,
    but the shape is free-form markdown or a structured dict — accept both.
    """
    if not isinstance(validator_response, dict):
        return []

    for key in ("what_to_change", "changes", "rework_items"):
        val = validator_response.get(key)
        if isinstance(val, list) and val:
            return [str(x) for x in val]
        if isinstance(val, str) and val.strip():
            return [val.strip()]

    # Fallback: try to parse a reasoning / body field for bullet points.
    for key in ("reasoning", "body", "response", "verdict_text"):
        val = validator_response.get(key)
        if isinstance(val, str) and val.strip():
            bullets = [
                line.lstrip("-*• ").strip()
                for line in val.splitlines()
                if line.lstrip().startswith(("-", "*", "•"))
            ]
            bullets = [b for b in bullets if b]
            if bullets:
                return bullets
    return []


def _default_rework_directions(what_to_change: list[str]) -> list[dict[str, str]]:
    """Return 3 orthogonal refinement directions for a REWORK'd hypothesis."""
    return [
        {
            "direction": "tighten the filter threshold from default-loose to a data-grounded floor",
            "rationale": (
                "Validator REWORK usually means the signal exists but fires too often — "
                "a tighter threshold calibrated on observed distribution raises signal-to-friction ratio."
            ),
        },
        {
            "direction": "swap target market cohort to higher-spread / higher-volume markets where edge survives friction",
            "rationale": (
                "1¢ tick on 15¢ markets is 6.7% friction — same hypothesis on 40¢–60¢ mid-price "
                "markets has ~2–3x lower friction floor and a fighting chance."
            ),
        },
        {
            "direction": "add explicit kill criteria for adverse-selection and regime-change scenarios",
            "rationale": (
                "Without an exit rule for when the edge disappears, the backtest can't distinguish "
                "a real edge from a regime-specific fluke — pre-declaring kill criteria makes the test falsifiable."
            ),
        },
    ]


def _classify_verdict(hypothesis: str) -> tuple[str, str]:
    """Heuristic validator for use inside the rework loop.

    This is a pragmatic stand-in for running the full validator framework — we
    don't call an LLM from inside the MCP server. The heuristic reads for signs
    that the revised hypothesis has become concrete enough to backtest:
      - explicit entry / exit / size specs → more likely TEST_IT
      - explicit kill criteria → more likely TEST_IT
      - pure restatement / still-vague phrasing → REWORK
      - forecasting-dependent or latency-dependent framing → DROP

    Callers (i.e. the user of the MCP tool) remain responsible for honest
    assessment; this heuristic provides a tractable programmatic verdict so the
    iteration bookkeeping works without requiring a nested LLM call.
    """
    text = (hypothesis or "").lower()
    if not text.strip():
        return "REWORK", "empty hypothesis text"

    # Hard DROP signals: depends on predictive skill or infra Claude can't provide.
    if any(kw in text for kw in ("predict winner", "forecast who", "pick the winner", "sub-100ms", "colocated", "co-located")):
        return "DROP", (
            "hypothesis depends on forecast accuracy or sub-second latency infrastructure "
            "that MCP-mediated execution cannot provide"
        )

    concreteness_signals = 0
    if any(kw in text for kw in ("entry:", "entry signal", "enter when", "enter if", "trigger when")):
        concreteness_signals += 1
    if any(kw in text for kw in ("exit:", "exit when", "close when", "exit after", "take profit", "stop loss")):
        concreteness_signals += 1
    if any(kw in text for kw in ("size:", "position size", "% of capital", "%" + " of book", "sizing rule")):
        concreteness_signals += 1
    if any(kw in text for kw in ("kill", "stop if", "abandon if", "disable when", "pause if")):
        concreteness_signals += 1
    if any(kw in text for kw in ("threshold", "sigma", "bps", "spread >", "volume >", "mid-price")):
        concreteness_signals += 1

    if concreteness_signals >= 3:
        return "TEST_IT", (
            f"{concreteness_signals}/5 concreteness signals present (entry, exit, size, kill, threshold) — "
            "hypothesis is specific enough to code and backtest"
        )
    return "REWORK", (
        f"only {concreteness_signals}/5 concreteness signals present — still needs explicit "
        "entry trigger, exit trigger, size rule, kill criteria, and numeric threshold"
    )


def _diff_iterations(prev: str, current: str) -> str:
    """One-line summary of what changed, at word-set granularity."""
    prev_words = set((prev or "").lower().split())
    cur_words = set((current or "").lower().split())
    added = cur_words - prev_words
    removed = prev_words - cur_words
    added_preview = ", ".join(sorted(list(added))[:8]) if added else "∅"
    removed_preview = ", ".join(sorted(list(removed))[:8]) if removed else "∅"
    delta_chars = len(current or "") - len(prev or "")
    return (
        f"length Δ {delta_chars:+d} chars; "
        f"added terms: {added_preview}; removed terms: {removed_preview}"
    )


@mcp.tool()
def start_rework_session(
    hypothesis_v1: str,
    validator_response: dict[str, Any],
) -> dict[str, Any]:
    """Begin an iterative REWORK session for a hypothesis the validator REWORK'd.

    REWORK is not an abandon state — it's the entry point to a guided refinement
    loop of up to 3 iterations. After iteration 3, the session force-DROPs with
    full history preserved.

    Args:
        hypothesis_v1: The v1 hypothesis text that received the REWORK verdict.
        validator_response: The validator's REWORK response. Should contain
            ``what_to_change`` (list) or a reasoning field with bullet points.
    """
    if not hypothesis_v1 or not hypothesis_v1.strip():
        return {"error": "hypothesis_v1 is required"}
    if not isinstance(validator_response, dict):
        return {"error": "validator_response must be a dict"}

    what_to_change = _extract_what_to_change(validator_response)
    rework_directions = _default_rework_directions(what_to_change)

    session_id = uuid.uuid4().hex[:16]
    created_at = dt.datetime.now(dt.timezone.utc).isoformat()

    session = {
        "session_id": session_id,
        "created_at": created_at,
        "iterations": [
            {
                "n": 1,
                "hypothesis": hypothesis_v1,
                "verdict": "REWORK",
                "what_to_change": what_to_change,
                "validator_response": validator_response,
                "submitted_at": created_at,
            }
        ],
        "final_verdict": "in_progress",
        "final_iteration": 1,
    }
    _atomic_write_json(_rework_session_path(session_id), session)

    return {
        "session_id": session_id,
        "iteration": 1,
        "hypothesis_v1": hypothesis_v1,
        "what_to_change": what_to_change,
        "rework_directions": rework_directions,
        "iterations_remaining": MAX_REWORK_ITERATIONS - 1,
        "expected_output": (
            "Claude should propose hypothesis_v2 addressing one or more directions, "
            "then call submit_rework_iteration(session_id, hypothesis_v2)."
        ),
    }


@mcp.tool()
def submit_rework_iteration(
    session_id: str,
    hypothesis_v_n: str,
) -> dict[str, Any]:
    """Submit a revised hypothesis to the open rework session.

    The revised hypothesis is re-evaluated against the validator framework
    (via a concreteness heuristic — the full framework text is returned by
    ``get_strategy_validator`` for deeper review). After 3 iterations without
    reaching TEST_IT, the session force-DROPs.

    Args:
        session_id: Session id returned by ``start_rework_session``.
        hypothesis_v_n: The revised hypothesis text for this iteration.
    """
    if not session_id or not session_id.strip():
        return {"error": "session_id is required"}
    if not hypothesis_v_n or not hypothesis_v_n.strip():
        return {"error": "hypothesis_v_n is required"}

    session = _load_rework_session(session_id)
    if session is None:
        return {"error": f"session not found: {session_id}"}
    if session.get("final_verdict") in ("TEST_IT", "DROP"):
        return {
            "error": f"session already closed with final_verdict={session['final_verdict']}",
            "final_iteration": session.get("final_iteration"),
        }

    prev_iterations = session.get("iterations", [])
    next_n = len(prev_iterations) + 1
    prev_hypothesis = prev_iterations[-1]["hypothesis"] if prev_iterations else ""

    verdict, reasoning = _classify_verdict(hypothesis_v_n)
    submitted_at = dt.datetime.now(dt.timezone.utc).isoformat()
    diff_note = _diff_iterations(prev_hypothesis, hypothesis_v_n)

    # Enforce the 3-iteration cap.
    iterations_remaining = MAX_REWORK_ITERATIONS - next_n
    force_drop = False
    if next_n >= MAX_REWORK_ITERATIONS and verdict == "REWORK":
        verdict = "DROP"
        reasoning = (
            f"force-DROP after {MAX_REWORK_ITERATIONS} iterations — no version reached "
            f"TEST_IT concreteness threshold. Underlying reason: {reasoning}"
        )
        force_drop = True

    iteration_record = {
        "n": next_n,
        "hypothesis": hypothesis_v_n,
        "verdict": verdict,
        "reasoning": reasoning,
        "what_changed_from_previous": diff_note,
        "submitted_at": submitted_at,
    }
    session["iterations"].append(iteration_record)
    session["final_iteration"] = next_n

    if verdict in ("TEST_IT", "DROP"):
        session["final_verdict"] = verdict
    # else stays 'in_progress'

    _atomic_write_json(_rework_session_path(session_id), session)

    result: dict[str, Any] = {
        "session_id": session_id,
        "iteration": next_n,
        "hypothesis_v_n": hypothesis_v_n,
        "verdict": verdict,
        "reasoning": reasoning,
        "what_changed_compared_to_v_n_minus_1": diff_note,
    }

    if verdict == "REWORK":
        # Compute what still needs addressing from the heuristic signals missing.
        text = hypothesis_v_n.lower()
        missing: list[str] = []
        if not any(kw in text for kw in ("entry:", "entry signal", "enter when", "enter if", "trigger when")):
            missing.append("explicit entry trigger")
        if not any(kw in text for kw in ("exit:", "exit when", "close when", "exit after", "take profit", "stop loss")):
            missing.append("explicit exit trigger")
        if not any(kw in text for kw in ("size:", "position size", "% of capital", "% of book", "sizing rule")):
            missing.append("explicit position sizing rule")
        if not any(kw in text for kw in ("kill", "stop if", "abandon if", "disable when", "pause if")):
            missing.append("explicit kill criteria")
        if not any(kw in text for kw in ("threshold", "sigma", "bps", "spread >", "volume >", "mid-price")):
            missing.append("numeric threshold / filter")

        result["if_REWORK_again"] = {
            "iterations_remaining": iterations_remaining,
            "what_still_needs_addressing": missing,
            "rework_directions": _default_rework_directions(missing),
        }
    elif verdict == "TEST_IT":
        result["if_TEST_IT"] = {
            "promoted_to_backtest": True,
            "backtest_parameters_locked": {
                "final_hypothesis_text": hypothesis_v_n,
                "iteration_reached": next_n,
                "session_id": session_id,
            },
            "pass_criteria": {
                "note": (
                    "Re-read get_strategy_validator() output — the framework specifies "
                    "Sharpe / drawdown / trade-count thresholds under the TEST IT section. "
                    "Lock those before calling run_backtest."
                ),
            },
        }
    elif verdict == "DROP":
        result["if_DROP"] = {
            "final_verdict": True,
            "reason": reasoning,
            "force_drop_after_max_iterations": force_drop,
        }

    return result


@mcp.tool()
def get_rework_session(session_id: str) -> dict[str, Any]:
    """Return full history of a rework session: all versions, verdicts, and diffs.

    Args:
        session_id: Session id returned by ``start_rework_session``.
    """
    if not session_id or not session_id.strip():
        return {"error": "session_id is required"}
    session = _load_rework_session(session_id)
    if session is None:
        return {"error": f"session not found: {session_id}"}
    return session


# ---------------------------------------------------------------------------
# Backtest engine
# ---------------------------------------------------------------------------
def _new_run_id() -> str:
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}_{uuid.uuid4().hex[:8]}"


def _aggregate(per_market: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-market MarketResult dicts into top-level metrics.

    Sharpe-style and drawdown-style numbers are computed across the
    distribution of per-market PnLs and renamed to make that explicit:
    `pnl_distribution_sharpe` and `worst_market_drawdown_pct`.
    """
    ran = [r for r in per_market if not r.get("skipped_reason") and not r.get("error")]
    skipped = [r for r in per_market if r.get("skipped_reason")]
    errored = [r for r in per_market if r.get("error")]

    pnls = [r["pnl"] for r in ran if r.get("pnl") is not None]
    final_eqs = [r["final_equity"] for r in ran if r.get("final_equity") is not None]
    total_trades = sum(r.get("trades") or 0 for r in ran)
    fills = sum(r.get("fills") or 0 for r in ran)
    pnl = sum(pnls) if pnls else 0.0
    final_eq = sum(final_eqs) if final_eqs else 0.0

    # Per-market PnL distribution stats — explicitly NOT a time-series Sharpe.
    pnl_dist_sharpe: float | None = None
    if len(pnls) >= 2:
        mean = statistics.fmean(pnls)
        stdev = statistics.pstdev(pnls)
        pnl_dist_sharpe = (mean / stdev) if stdev > 0 else None
        if pnl_dist_sharpe is not None and not math.isfinite(pnl_dist_sharpe):
            pnl_dist_sharpe = None

    # Worst-market drawdown as % of starting cash for that market.
    worst_market_dd_pct: float | None = None
    worst_market_slug: str | None = None
    for r in ran:
        eq = r.get("final_equity")
        if eq is None:
            continue
        # Reconstruct starting cash from sibling fields when available.
        # The aggregator only sees per-market dicts; the runner records
        # `starting_cash_per_market` at the top level, which the caller
        # passes through in `_aggregate(...)` via the wrapper below.
        # Here we accept whatever each row carries; missing → skip.
        starting_cash = r.get("_starting_cash")
        if starting_cash is None:
            continue
        dd_pct = (starting_cash - eq) / starting_cash * 100.0 if starting_cash else None
        if dd_pct is None:
            continue
        if worst_market_dd_pct is None or dd_pct > worst_market_dd_pct:
            worst_market_dd_pct = dd_pct
            worst_market_slug = r.get("slug")

    return {
        "markets_run": len(ran),
        "markets_skipped": len(skipped),
        "markets_errored": len(errored),
        "total_trades": total_trades,
        "fills": fills,
        "final_eq": final_eq,
        "pnl": pnl,
        "pnl_distribution_sharpe": pnl_dist_sharpe,
        "pnl_distribution_sharpe_note": "ratio of mean(per-market PnL) to pstdev — not a time-series Sharpe",
        "worst_market_drawdown_pct": worst_market_dd_pct,
        "worst_market_drawdown_slug": worst_market_slug,
        "worst_market_drawdown_note": "max % loss vs starting cash across run markets — not an equity-curve drawdown",
    }


@mcp.tool()
def run_backtest(
    strategy_code: str,
    markets: list[str],
    capital: float = 1000.0,
    timeout_seconds: int = 600,
    max_markets: int = 5,
) -> dict[str, Any]:
    """Run a user-supplied strategy across the given Polymarket slugs.

    Spawns a subprocess (Nautilus has a process-global Rust logger so we
    can't run two engines in this server). The subprocess fetches ~90d of
    trades per market via PolymarketDataLoader and runs them through a
    BacktestEngine seeded with `capital` USDC per market.

    Args:
        strategy_code: Python source defining one Strategy subclass and one
            StrategyConfig subclass. Config must accept ``instrument_id``
            as a keyword arg; other fields use their defaults.
        markets: Polymarket market slugs to run. Capped at `max_markets`.
        capital: Starting USDC balance per market (default 1000).
        timeout_seconds: Subprocess wall-clock timeout (default 600).
        max_markets: Hard cap on the number of slugs (default 5).
    """
    if not strategy_code or not strategy_code.strip():
        return {"error": "strategy_code is required"}
    if not markets:
        return {"error": "markets list is required"}
    if not RUNNER_SCRIPT.exists():
        return {"error": f"runner script missing: {RUNNER_SCRIPT}"}
    if not VENV_PYTHON.exists():
        return {"error": f"venv python not found: {VENV_PYTHON}"}

    slugs = list(markets)[: max(1, int(max_markets))]
    capital = float(capital)
    timeout_seconds = max(30, int(timeout_seconds))

    BACKTEST_RUNS_DIR.mkdir(parents=True, exist_ok=True)
    run_id = _new_run_id()
    run_dir = BACKTEST_RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    strategy_file = run_dir / "strategy.py"
    strategy_file.write_text(strategy_code)
    results_path = run_dir / "results.json"
    meta_path = run_dir / "meta.json"

    cmd = [
        str(VENV_PYTHON),
        str(RUNNER_SCRIPT),
        "--strategy-file",
        str(strategy_file),
        "--slugs",
        ",".join(slugs),
        "--starting-cash",
        str(capital),
        "--out",
        str(results_path),
    ]

    started = dt.datetime.now(dt.timezone.utc)
    timed_out = False
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
        exit_code = proc.returncode
        stderr_tail = "\n".join(proc.stderr.splitlines()[-40:])
        stdout_tail = "\n".join(proc.stdout.splitlines()[-20:])
    except subprocess.TimeoutExpired as exc:
        exit_code = -1
        timed_out = True
        stderr_tail = (exc.stderr or b"").decode("utf-8", "replace") if isinstance(exc.stderr, (bytes, bytearray)) else (exc.stderr or "")
        stderr_tail = "\n".join(stderr_tail.splitlines()[-40:])
        stdout_tail = ""

    finished = dt.datetime.now(dt.timezone.utc)

    results: dict[str, Any] = {}
    if results_path.exists():
        try:
            results = json.loads(results_path.read_text())
        except json.JSONDecodeError as e:
            results = {"_results_parse_error": str(e)}

    per_market = results.get("results") or []
    starting_cash = results.get("starting_cash_per_market", capital)
    for r in per_market:
        r["_starting_cash"] = starting_cash
    aggregate = _aggregate(per_market)
    for r in per_market:
        r.pop("_starting_cash", None)

    meta = {
        "run_id": run_id,
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "duration_sec": (finished - started).total_seconds(),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "timeout_seconds": timeout_seconds,
        "strategy_class": results.get("strategy_class"),
        "config_class": results.get("config_class"),
        "strategy_load_error": results.get("strategy_load_error"),
        "slugs": slugs,
        "capital_per_market": capital,
        "max_markets": max_markets,
        "stderr_tail": stderr_tail,
        "stdout_tail": stdout_tail,
    }
    meta_path.write_text(json.dumps(meta, indent=2, default=str))

    return {
        "run_id": run_id,
        "run_dir": str(run_dir),
        "exit_code": exit_code,
        "timed_out": timed_out,
        "duration_sec": meta["duration_sec"],
        "strategy_class": results.get("strategy_class"),
        "config_class": results.get("config_class"),
        "strategy_load_error": results.get("strategy_load_error"),
        "starting_cash_per_market": starting_cash,
        "history_days": results.get("history_days"),
        "min_trades_threshold": results.get("min_trades_threshold"),
        "aggregate": aggregate,
        "per_market": per_market,
        "stderr_tail": stderr_tail,
    }


@mcp.tool()
def get_backtest_results(run_id: str) -> dict[str, Any]:
    """Read a previously-stored backtest run from disk.

    Args:
        run_id: Run identifier returned by `run_backtest`.
    """
    if not run_id or not run_id.strip():
        return {"error": "run_id is required"}
    run_dir = BACKTEST_RUNS_DIR / run_id
    if not run_dir.exists() or not run_dir.is_dir():
        return {"error": f"run not found: {run_id}", "expected_dir": str(run_dir)}

    out: dict[str, Any] = {"run_id": run_id, "run_dir": str(run_dir)}
    meta_path = run_dir / "meta.json"
    results_path = run_dir / "results.json"
    if meta_path.exists():
        try:
            out["meta"] = json.loads(meta_path.read_text())
        except json.JSONDecodeError as e:
            out["meta_error"] = str(e)
    if results_path.exists():
        try:
            results = json.loads(results_path.read_text())
            out["results"] = results
            per_market = results.get("results") or []
            starting_cash = results.get("starting_cash_per_market")
            for r in per_market:
                r["_starting_cash"] = starting_cash
            out["aggregate"] = _aggregate(per_market)
            for r in per_market:
                r.pop("_starting_cash", None)
        except json.JSONDecodeError as e:
            out["results_error"] = str(e)
    return out


# ---------------------------------------------------------------------------
# Reference comparison
# ---------------------------------------------------------------------------
@mcp.tool()
def compare_to_reference(metrics: dict[str, Any]) -> dict[str, Any]:
    """Compare a backtest metrics dict against the SecondWindCapital reference.

    The reference wallet is an external benchmark (top-of-leaderboard
    Polymarket trader, see docs/reference_wallet.md), NOT the agent's own
    account. The comparison is informational — used to size whether our
    strategy's behavior is in the same league or wildly different.

    `metrics` should contain at least some of:
        pnl, total_trades, markets_run, fills, final_eq,
        pnl_distribution_sharpe, worst_market_drawdown_pct,
        avg_trade_size_usdc, categories (dict[str,int]).

    Args:
        metrics: Backtest summary metrics dict.
    """
    if not REFERENCE_WALLET_JSON.exists():
        return {"error": f"reference wallet file not found: {REFERENCE_WALLET_JSON}"}
    ref = json.loads(REFERENCE_WALLET_JSON.read_text())
    summary = ref.get("summary", {})

    def _delta(ours: float | None, theirs: float | None) -> dict[str, Any]:
        if ours is None or theirs is None:
            return {"ours": ours, "theirs": theirs, "delta_abs": None, "delta_pct": None}
        delta_abs = ours - theirs
        delta_pct = (delta_abs / abs(theirs) * 100.0) if theirs else None
        return {"ours": ours, "theirs": theirs, "delta_abs": delta_abs, "delta_pct": delta_pct}

    comparisons: dict[str, dict[str, Any]] = {
        "pnl_usdc": _delta(
            metrics.get("pnl"),
            summary.get("approx_total_cashflow_pnl_usdc"),
        ),
        "total_trades": _delta(
            metrics.get("total_trades"),
            summary.get("trade_records"),
        ),
        "unique_markets": _delta(
            metrics.get("markets_run") or metrics.get("unique_markets"),
            summary.get("unique_markets"),
        ),
        "avg_trade_size_usdc": _delta(
            metrics.get("avg_trade_size_usdc"),
            summary.get("avg_trade_size_usdc"),
        ),
        "pnl_distribution_sharpe": _delta(
            metrics.get("pnl_distribution_sharpe"),
            None,  # reference wallet doesn't expose this
        ),
        "worst_market_drawdown_pct": _delta(
            metrics.get("worst_market_drawdown_pct"),
            None,
        ),
    }

    # Category coverage gap
    notes: list[str] = []
    ours_cats = metrics.get("categories") or {}
    theirs_cats = summary.get("categories_trade_counts") or {}
    coverage_gaps: list[str] = []
    for cat in ("politics", "sports", "crypto"):
        ours_n = int(ours_cats.get(cat, 0)) if isinstance(ours_cats, dict) else 0
        theirs_n = int(theirs_cats.get(cat, 0)) if isinstance(theirs_cats, dict) else 0
        if ours_n > 0 and theirs_n == 0:
            coverage_gaps.append(
                f"reference has 0 {cat} trades — cannot benchmark our {ours_n} {cat} trades"
            )
        if ours_n == 0 and theirs_n > 0:
            coverage_gaps.append(
                f"reference has {theirs_n} {cat} trades but we ran 0 — coverage hole on our side"
            )

    return {
        "external_benchmark_note": (
            "SecondWindCapital — independent reference wallet, not the agent's account"
        ),
        "reference": {
            "alias": ref.get("alias"),
            "address": ref.get("address"),
            "window": ref.get("window"),
            "categories_trade_counts": theirs_cats,
        },
        "comparisons": comparisons,
        "category_coverage_gaps": coverage_gaps,
        "notes": notes,
    }


if __name__ == "__main__":
    mcp.run()
