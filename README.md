# AskYourDB

Ask your business database a question in plain English or Roman Urdu. You get back the answer, the SQL that produced it, the rows, and a chart.

The same safe database tools are available two ways:

- **MCP server** (Streamable HTTP at `/mcp`, or stdio), so Claude Desktop, Claude Code or any MCP client can query the database directly.
- **REST API and web app.** FastAPI runs its own agent loop on Claude or OpenAI, and a React app shows the answer, SQL, table, chart, cost and history.

Every query goes through the same safety layer: a read-only database role, a SQL validator, a table and column allowlist, PII masking, row and time limits, and a query log.

> Screenshots: _to be added from the first run with real API keys (`docs/screenshots/`)._

## How it works

```mermaid
flowchart LR
    subgraph Clients
        D[Claude Desktop / Claude Code<br/>MCP Inspector]
        W[React app]
    end

    subgraph AskYourDB["AskYourDB (FastAPI)"]
        MCP["/mcp<br/>MCP server"]
        API["POST /ask<br/>GET /history"]
        AG["Agent loop<br/>≤ 6 tool calls"]
        T["Database tools<br/>list_tables · describe_table · sample_rows<br/>run_query · explain_query"]
        V["Safety layer<br/>sqlglot rules · allowlist · PII mask · LIMIT"]
    end

    LLM[("Claude or OpenAI")]
    RO[("Postgres<br/>read-only role")]
    APP[("Postgres<br/>owner role:<br/>history, query log")]

    D -- MCP --> MCP
    W -- HTTP --> API
    API --> AG
    AG <--> LLM
    MCP --> T
    AG --> T
    T --> V --> RO
    T -. every query .-> APP
    API -. each question .-> APP
```

1. The agent sends the model the database schema (tables, columns, comments, foreign keys) and the question.
2. The model calls the same tools an MCP client would. It explores the schema, runs a query, and fixes it if the safety layer blocks it.
3. It ends by submitting the answer and a chart type (bar, line, pie or table). The server checks the chart choice against the actual result.
4. The response carries the answer, final SQL, rows, chart, token counts and cost in USD. Each question is saved to the history.

## Quick start

You need Docker. Copy the example settings, put your API key(s) in `.env`, and start everything:

```bash
cp .env.example .env          # then change the passwords and set ANTHROPIC_API_KEY and/or OPENAI_API_KEY
docker compose up -d --build  # Postgres + app; the first start loads ~20,000 fake orders
```

Then open http://localhost:8000. The MCP endpoint is http://localhost:8000/mcp, and the API docs are at http://localhost:8000/docs.

## Safety rules

Questions come from users and SQL comes from a model, so neither is trusted. Every query (MCP, agent or API) passes all of these:

| Rule | How |
|---|---|
| Read-only | Queries run as `askyourdb_reader`, a role with `SELECT` on the retail tables only, `default_transaction_read_only = on`, and no access to the history or query log |
| One `SELECT` only | sqlglot parses the query; anything but a single `SELECT` is refused, including writes hidden in a CTE, `SELECT … INTO` and `FOR UPDATE` |
| No dangerous functions | `pg_*` (sleep, file and settings functions), `set_config`, `dblink`, `query_to_xml`, `nextval` and similar are blocked |
| No system catalogs | `pg_catalog` and `information_schema` are off limits |
| Allowlist | Only the tables and columns in [`config/policy.toml`](config/policy.toml) exist; a hidden column gets the same error as a missing one |
| PII masking | `customers.email` and `customers.phone` come back as `[masked]`, also inside `WHERE`, `GROUP BY` and joins, so they can't be guessed by filtering |
| Limits | `LIMIT 200` added when missing (1000 at most), 5 s statement timeout, 1 MB result cap, 10,000-character SQL cap |
| Logged | Every query, blocked ones too, goes to `query_log` with its duration and row count |

A blocked query isn't an error for the user. The reason goes back to the model so it can fix the query, and the web app shows it (for example *"Only SELECT queries are allowed; this is a DELETE statement."*).

## Cost per question

Measured with [`scripts/measure_costs.py`](scripts/measure_costs.py) on the five demo questions. It calls the real APIs, so it asks for `--yes` first:

```bash
uv run python scripts/measure_costs.py --providers anthropic openai --yes
```

| Provider | Model | Mode | Average per question | Most expensive |
|---|---|---|---|---|
| Anthropic | claude-haiku-5-5 | normal | _to be measured_ | |
| Anthropic | claude-sonnet-5-6 | hard | _to be measured_ | |
| OpenAI | gpt-6-luna | normal | _to be measured_ | |
| OpenAI | gpt-6.2-sol | hard | _to be measured_ | |

Prices per million tokens are in [`config/prices.toml`](config/prices.toml). Each `/ask` logs its input, cache-write, cache-read and output tokens and its cost. On Anthropic the system prompt, tools and conversation are cached, so the later turns of a question mostly read from the cache.

## Settings

All settings come from environment variables or `.env`; see [`.env.example`](.env.example).

| Variable | What it does |
|---|---|
| `DATABASE_URL` | Read-only role used for every query |
| `APP_DATABASE_URL` | Owner role: migrations, seed data, history, query log |
| `LLM_PROVIDER` | `anthropic` or `openai`, used when a request doesn't name one |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | Provider keys (see below for Anthropic without a key) |
| `ANTHROPIC_MODEL`, `ANTHROPIC_HARD_MODEL` | Default `claude-haiku-5-5` and `claude-sonnet-5-6` |
| `OPENAI_MODEL`, `OPENAI_HARD_MODEL` | Default `gpt-6-luna` and `gpt-6.2-sol` |
| `*_EFFORT`, `*_HARD_EFFORT` | Reasoning effort per provider and mode |
| `AGENT_MAX_TOOL_CALLS` | Database tool calls per question, default 6 |
| `LLM_MAX_RETRIES` | Retries on 429, 5xx and timeouts, with backoff (done by the SDKs) |
| `PRICES_FILE` | Price table, default `config/prices.toml` |
| `MCP_TOKEN` | If set, `/mcp` needs `Authorization: Bearer <token>` |
| `MCP_ALLOWED_HOSTS` | Extra `Host` headers accepted at `/mcp`; empty means localhost only |

For local development, the Anthropic SDK can also use a browser sign-in instead of a key:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

The Docker container can't see that sign-in, so set `ANTHROPIC_API_KEY` in `.env` when you use `docker compose`.

## Connect an MCP client

Start the server first (`docker compose up -d` or `uv run askyourdb`).

**MCP Inspector**

```bash
npx @modelcontextprotocol/inspector --cli http://localhost:8000/mcp --transport http --method tools/list
```

For the web UI, run `npx @modelcontextprotocol/inspector`, choose **Streamable HTTP** and enter `http://localhost:8000/mcp`.

**Claude Code**

```bash
claude mcp add --transport http askyourdb http://localhost:8000/mcp
# or over stdio, no server needed:
claude mcp add askyourdb-local -- uv --directory /path/to/askyourdb-mcp-fastapi run askyourdb-mcp
```

If you set `MCP_TOKEN`, add `--header "Authorization: Bearer <token>"` to the HTTP one.

**Claude Desktop** (stdio). Add this to `claude_desktop_config.json` (Windows: `%APPDATA%\Claude\`, macOS: `~/Library/Application Support/Claude/`) and restart Claude Desktop:

```json
{
  "mcpServers": {
    "askyourdb": {
      "command": "uv",
      "args": ["--directory", "/path/to/askyourdb-mcp-fastapi", "run", "askyourdb-mcp"]
    }
  }
}
```

If Claude Desktop can't find `uv`, use its full path (`where uv` on Windows, `which uv` elsewhere).

The server offers:
- **Tools:** `list_tables`, `describe_table`, `sample_rows` (at most 5), `run_query`, `explain_query`
- **Resource:** `schema://summary`
- **Prompt:** `analyze_question`

## Point it at your own database

AskYourDB works with any PostgreSQL database. Your database is only ever read; the history and query log live in a separate app database (the compose Postgres is fine for that).

1. **Create a read-only role** on your database:

   ```sql
   CREATE ROLE askyourdb_reader LOGIN PASSWORD 'a-long-random-password';
   GRANT CONNECT ON DATABASE yourdb TO askyourdb_reader;
   GRANT USAGE ON SCHEMA public TO askyourdb_reader;
   GRANT SELECT ON customers, orders, products TO askyourdb_reader;  -- only what you want to expose
   ALTER ROLE askyourdb_reader SET default_transaction_read_only = on;
   ALTER ROLE askyourdb_reader SET statement_timeout = '5s';
   ```

2. **Set the connection strings.** Point `DATABASE_URL` at your database with that role. Keep `APP_DATABASE_URL` on the app database, and set `SEED_DEMO_DATA=false` so the demo data isn't loaded.

3. **List what may be read** in [`config/policy.toml`](config/policy.toml): the tables and columns under `[tables]`, and personal data under `pii_columns`. Anything not listed doesn't exist as far as the tools and the model are concerned.

4. **Add comments to your tables and columns** (`COMMENT ON COLUMN orders.total_amount IS 'Order total in USD, after discounts'`). The model reads them with the schema, and good comments matter more than anything else for correct answers.

The read-only role in step 1 is the real guarantee: even if the validator missed something, the database itself refuses to write.

## Development

Needs [uv](https://docs.astral.sh/uv/), Node 24 and Docker.

```bash
uv sync
docker compose up -d db
uv run alembic upgrade head
uv run askyourdb-seed               # 20,000 orders ending today; --reset to reload
uv run askyourdb                    # API + MCP on http://localhost:8000

cd web && npm install && npm run dev  # web app on http://localhost:5173, proxies the API
```

`uv run askyourdb-mcp` runs the MCP server over stdio.

**Tests.** None of them call a paid API; the agent tests use a scripted fake provider.

```bash
uv run pytest            # unit tests on SQLite
uv run pytest -m pg      # against the Postgres container (needs the steps above)
uv run ruff check .
cd web && npm test       # Vitest + React Testing Library
```

## Project layout

```
config/            policy.toml (allowlist, PII, limits), prices.toml
migrations/        Alembic: retail schema, read-only role, ask_history
src/askyourdb/
  safety/          SQL validator (sqlglot)
  tools.py         the shared database tools
  mcp_server.py    MCP tools, resource and prompt; stdio entry point
  llm/             providers (Anthropic, OpenAI, fake), agent loop, prompts, pricing
  api/             POST /ask, GET /history
  seed.py          fake retail data (Faker, fixed seed)
web/               React + Vite + TypeScript, Tailwind, TanStack Query, Recharts
scripts/           measure_costs.py
```

All data is fake. Names come from Faker, and email addresses use reserved example domains such as `example.com`.

## License

MIT
