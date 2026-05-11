# news MCP server

not written by me. credit to jmanek.

source: https://github.com/jmanek/google-news-trends-mcp

## tools (5)

- `get_top_news()` - top headlines from Google News
- `get_trending_terms()` - currently trending search terms
- `get_news_by_keyword(keyword)` - search news by keyword
- `get_news_by_topic(topic)` - news for a topic category
- `get_news_by_location(location)` - news for a location

## installation

```bash
pip install google-news-trends-mcp
```

## known issues

in my experiment runs, this server occasionally hangs on `get_top_news` and `get_news_by_keyword`. workaround: skip news-based observations and document the unavailability as a finding. one of the 5 servers being unstable is the reality of running this stack today.

## Claude Desktop config

```json
{
  "mcpServers": {
    "news": {
      "command": "uvx",
      "args": ["google-news-trends-mcp"]
    }
  }
}
```

if you don't have `uvx`, see the original repo for alternative install methods.
