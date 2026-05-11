"""custom memory MCP server — replaces @modelcontextprotocol/server-memory.

The official Anthropic memory server announces protocolVersion 2025-06-18
which Claude Desktop currently rejects in favor of 2025-11-25. FastMCP
follows whatever the client requests, so this server negotiates whatever
protocol version Claude Desktop offers and just works.

Storage: a single JSON file (default
``~/polymarket-article/mcp-servers/memory-data/graph.json``) with the schema:

    {
      "entries": {
        "<key>": {
          "value": "<str>",
          "tags": ["<str>", ...],
          "created_at": "<iso8601 utc>",
          "updated_at": "<iso8601 utc>"
        }
      }
    }

If the file exists in the legacy ``@modelcontextprotocol/server-memory``
line-delimited format (one JSON entity per line), it is moved aside to
``graph.json.bak.<utc>`` on first write so we never silently lose old data.

Atomic writes: every write goes to ``<file>.tmp`` and is then ``os.replace``'d
into place. Atomic on POSIX, durable enough for a single-writer MCP server.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

DEFAULT_STORE = Path(
    os.environ.get(
        "MEMORY_FILE_PATH",
        str(Path.home() / ".strategy-validator" / "memory" / "graph.json"),
    )
)

mcp = FastMCP("memory")


def _utcnow_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _is_our_schema(obj: Any) -> bool:
    return isinstance(obj, dict) and isinstance(obj.get("entries"), dict)


def _load() -> dict[str, Any]:
    """Load the store. If the file is missing or in a foreign format, return
    an empty store; foreign format is preserved on disk until first write."""
    if not DEFAULT_STORE.exists():
        return {"entries": {}}
    try:
        text = DEFAULT_STORE.read_text(encoding="utf-8")
    except OSError:
        return {"entries": {}}
    text = text.strip()
    if not text:
        return {"entries": {}}
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        # Legacy line-delimited format used by @modelcontextprotocol/server-memory
        # — not our schema, treat as empty for reads.
        return {"entries": {}}
    if _is_our_schema(obj):
        return obj
    return {"entries": {}}


def _save(store: dict[str, Any]) -> None:
    """Atomic write. If the existing file isn't ours, back it up first."""
    DEFAULT_STORE.parent.mkdir(parents=True, exist_ok=True)

    if DEFAULT_STORE.exists():
        try:
            existing = DEFAULT_STORE.read_text(encoding="utf-8").strip()
        except OSError:
            existing = ""
        if existing:
            try:
                obj = json.loads(existing)
                is_ours = _is_our_schema(obj)
            except json.JSONDecodeError:
                is_ours = False
            if not is_ours:
                stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                backup = DEFAULT_STORE.with_suffix(f".json.bak.{stamp}")
                if not backup.exists():
                    DEFAULT_STORE.replace(backup)

    fd, tmp_path = tempfile.mkstemp(
        prefix=".graph.",
        suffix=".tmp",
        dir=str(DEFAULT_STORE.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(store, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, DEFAULT_STORE)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


@mcp.tool()
def remember(key: str, value: str, tags: list[str] | None = None) -> dict[str, Any]:
    """Save a fact under a key, optionally with tags.

    If the key already exists, its value/tags are overwritten and
    ``updated_at`` is bumped while ``created_at`` is preserved.

    Args:
        key: Stable identifier for the fact.
        value: Free-form string.
        tags: Optional list of string tags for grouping/filtering.
    """
    if not key or not key.strip():
        return {"error": "key is required"}
    if value is None:
        return {"error": "value is required"}
    tags = list(tags) if tags else []

    store = _load()
    now = _utcnow_iso()
    existing = store["entries"].get(key)
    created_at = existing["created_at"] if existing else now
    store["entries"][key] = {
        "value": value,
        "tags": tags,
        "created_at": created_at,
        "updated_at": now,
    }
    _save(store)
    return {
        "key": key,
        "value": value,
        "tags": tags,
        "created_at": created_at,
        "updated_at": now,
        "overwrote_existing": existing is not None,
    }


@mcp.tool()
def recall(key: str) -> dict[str, Any]:
    """Read a fact by key.

    Args:
        key: Identifier passed to ``remember``.
    """
    if not key or not key.strip():
        return {"error": "key is required"}
    store = _load()
    entry = store["entries"].get(key)
    if entry is None:
        return {"error": f"no entry for key={key!r}"}
    return {"key": key, **entry}


@mcp.tool()
def forget(key: str) -> dict[str, Any]:
    """Delete a fact by key.

    Args:
        key: Identifier passed to ``remember``.
    """
    if not key or not key.strip():
        return {"error": "key is required"}
    store = _load()
    if key not in store["entries"]:
        return {"key": key, "deleted": False, "note": "key did not exist"}
    del store["entries"][key]
    _save(store)
    return {"key": key, "deleted": True}


@mcp.tool()
def list_keys(tag: str | None = None) -> dict[str, Any]:
    """List all keys, optionally filtered by tag.

    Args:
        tag: If set, return only keys whose entry has this tag.
    """
    store = _load()
    if tag is None:
        keys = sorted(store["entries"].keys())
    else:
        keys = sorted(k for k, e in store["entries"].items() if tag in (e.get("tags") or []))
    return {"count": len(keys), "tag_filter": tag, "keys": keys}


@mcp.tool()
def search(query: str) -> dict[str, Any]:
    """Substring search across keys and values (case-insensitive).

    Args:
        query: Substring to look for.
    """
    if not query or not query.strip():
        return {"error": "query is required"}
    needle = query.lower()
    store = _load()
    hits: list[dict[str, Any]] = []
    for k, e in store["entries"].items():
        in_key = needle in k.lower()
        val = e.get("value") or ""
        in_value = needle in val.lower()
        if in_key or in_value:
            hits.append(
                {
                    "key": k,
                    "value": val,
                    "tags": e.get("tags") or [],
                    "matched_in": [m for m, hit in (("key", in_key), ("value", in_value)) if hit],
                }
            )
    hits.sort(key=lambda h: h["key"])
    return {"query": query, "count": len(hits), "hits": hits}


@mcp.tool()
def dump() -> dict[str, Any]:
    """Return the entire store as-is (debug/inspection)."""
    store = _load()
    return {
        "store_path": str(DEFAULT_STORE),
        "entry_count": len(store["entries"]),
        "store": store,
    }


if __name__ == "__main__":
    mcp.run()
