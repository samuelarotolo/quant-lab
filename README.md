# quant-lab

A self-hosted research workbench for quantitative trading. You chat with a Claude-powered coding agent that writes, runs and iterates on research code (data pipelines, backtests, statistical studies, Pine Script strategies) in a per-project workspace. All code runs in locked-down sandbox containers.

> **Educational and research use only. Nothing in this project is financial advice.** Backtests and simulations are not predictions of future results.

## Features

**Agent workspace**
- Chat pane with streamed responses, tool-call cards, a token-usage footer, and cancel support. The agent loop uses prompt caching and caps how many iterations a turn can run.
- Agent tools: `read_file`, `write_file`, `edit_file`, `glob`, `grep`, `run_python`, `run_shell`, `fetch_market_data`, `lint_pine`, `search_pine_examples`, plus optional TradingView tools (see below).
- A versioned virtual file system for each project, backed by Postgres and S3. Every write creates a new version. Git-like **snapshots** can be diffed and restored; a restore writes new versions and never rewinds history.
- Monaco editor with edit-conflict detection, a file explorer, a Jupyter notebook viewer, and an xterm run terminal that streams execution output.

**Sandboxed execution**
- Code runs in sibling Docker containers built from `sandbox/Dockerfile` (Python 3.12 with numpy, pandas, scipy, statsmodels, scikit-learn, vectorbt, ta, duckdb and matplotlib).
- Each container runs as a non-root user with a read-only root filesystem and memory, CPU, process-count and wall-clock limits (defaults: 2 GB, 2 CPUs, 256 processes, 300 s). At most 3 sandboxes run at once.
- Sandboxes sit on an internal-only Docker network: they can reach the backend's data API and nothing else, including the internet.
- `.ipynb` notebooks can be executed headlessly inside the sandbox.

**Data layer**
- A provider abstraction with normalized Arrow schemas, cached as Parquet partitions in MinIO and listed in a dataset catalog (browse, preview, delete).
- Providers: **Yahoo Finance** (no key), **SEC EDGAR** filings (no key), **FRED** macro series, **Alpaca** equities bars (free key), **Polygon** aggregates (paid), and **Databento** CME futures bars, trades and top-of-book (paid). Providers without keys are reported as unavailable instead of failing.
- Sandbox scripts read data through the bundled `quantlab` client:
  ```python
  import quantlab as ql
  spy = ql.ohlcv("SPY", granularity="1d", start="2020-01-01")
  dgs10 = ql.fred("DGS10")
  filings = ql.edgar_filings("AAPL", form="10-K")
  ```

**Pine Script tooling**
- A rule-based Pine v6 linter that catches legacy v4/v5 API usage, a missing version pragma, unbalanced delimiters, `plot` calls in local scope, and similar mistakes.
- Searchable seed library of Pine examples: semantic search with Voyage embeddings in pgvector, falling back to Postgres full-text search when no Voyage key is set.
- Optional **TradingView bridge**: when `TRADINGVIEW_MCP_URL` points to a running tradingview-mcp HTTP server, the agent gets a curated set of tools for real Pine compilation and error readback, strategy-tester results, chart control and live quotes.

**Copilot (trade-log analysis)**
- Upload a trade log as a CSV (up to 20 MB). Column mappings are suggested automatically and can be adjusted.
- Analyses run in the sandbox and produce performance metrics, a strategy grade, plain and regime-aware Monte Carlo resampling, feature correlations, and a prop-firm evaluation simulator with configurable rules.

## Architecture

```
Caddy :3100 ─┬─ /api/*  → backend  (FastAPI, SSE streaming)
             └─ /*      → frontend (Next.js 15, React 19, Zustand)

backend ── Postgres 16 + pgvector  (projects, VFS, agent sessions, catalog)
        ── MinIO                   (file blobs, Parquet data cache)
        ── Docker socket           → sandbox containers on internal sandbox_net
        ── Anthropic API           (agent)
```

| Path | Contents |
|---|---|
| `backend/app/agent` | Agent loop, tool registry, tools, system prompts |
| `backend/app/vfs` | Versioned file store, snapshots, workspace materialization |
| `backend/app/sandbox` | Container manager and run orchestration |
| `backend/app/data` | Providers, Parquet cache, query service |
| `backend/app/pine` | Pine linter and example library |
| `backend/app/routers` | REST + SSE endpoints |
| `frontend/src` | Next.js app (projects, workspace, copilot, login) |
| `sandbox/` | Sandbox image and the `quantlab` client package |

## Getting started

Requirements: Docker with Compose, plus an Anthropic API key.

```bash
cp .env.example .env
# Set APP_PASSWORD, SECRET_KEY (openssl rand -hex 32) and ANTHROPIC_API_KEY.
# Data-provider keys are optional.
make up          # builds the sandbox image, starts the stack, runs migrations
make seed-pine   # optional: load the Pine example library
```

Open http://localhost:3100 and log in with `APP_PASSWORD`.

Other targets: `make down`, `make logs`, `make test` (backend pytest), `make psql`, `make migrate`, `make gen-api-types`.

### TradingView bridge (optional)

`make tv-bridge` starts a tradingview-mcp HTTP server on the host (a separate project, not included here). The target expects the server to be checked out at `~/tradingview-mcp` and TradingView Desktop to be installed. Then set `TRADINGVIEW_MCP_URL=http://host.docker.internal:8974/mcp` in `.env`.

## Security notes

quant-lab is built as a **single-user, local** tool.

- Authentication is one shared password with a signed session cookie.
- The backend mounts `/var/run/docker.sock` to launch sandboxes, which gives it root-equivalent access to the host.
- `docker-compose.yml` falls back to default Postgres and MinIO credentials (`quantlab` / `quantlab-secret`). Set your own in `.env` before running anywhere but your own machine.
- Caddy serves plain HTTP. Don't expose it to the internet without adding TLS and stronger authentication.
- Never commit `.env`; it's covered by `.gitignore`.

## License

[MIT](LICENSE)
