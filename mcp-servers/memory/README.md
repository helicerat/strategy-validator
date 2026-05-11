# memory MCP server

simple key-value store with timestamps. holds what the agent learns across sessions.

## tools (6)

- `remember(key, value)` - save under a named key
- `recall(key)` - retrieve a stored value
- `forget(key)` - delete a key
- `list_keys(prefix)` - list all stored keys, optionally filtered
- `search(query)` - full-text search across values
- `dump()` - return everything

## installation

```bash
cd mcp-servers/memory
pip install -r requirements.txt
```

## storage location

default: `~/.strategy-validator/memory/graph.json`

override with environment variable:
```bash
export MEMORY_FILE_PATH=/path/to/your/graph.json
```

## Claude Desktop config

```json
{
  "mcpServers": {
    "memory": {
      "command": "python3",
      "args": ["/path/to/strategy-validator/mcp-servers/memory/server.py"]
    }
  }
}
```

on Windows + WSL, wrap with `wsl.exe -d Ubuntu bash -c "python3 /path/to/server.py"`.

## why it exists

without persistent memory, every new chat starts blind. the discipline pipeline saves observations, verdicts, rework history under named keys so a later session can pick up the thread.
