# Portfolio — Obsidian Ledger Investment Dashboard

Self-hosted personal investment portfolio tracker, REST API, mobile PWA, and Streamable HTTP MCP server designed to run alongside **Cashflow** (`USD` + `JPY`) in a single lightweight container backed by SQLite.

## Architecture

- **Single container (`portfolio`)**: Python 3.12 / FastAPI + SQLite (`portfolio.sqlite` in WAL mode) + APScheduler daily sync + compiled Vite/React/Tailwind v4 **Obsidian Ledger** PWA + embedded Streamable HTTP MCP server (`/mcp`).
- **Brokerage & manual data**: Read-only SnapTrade Personal API key sync (`snaptrade-python-sdk`), Yahoo Finance quotes for manual holdings, daily ECB USD/JPY FX rates (Frankfurter), frozen append-only historical valuation triggers, conservative trade activity deduplication + review queue, and a symbol asset-classification overlay (`asset_tags`).

## Quick Start

### Local Development
```bash
cp .env.example .env
# Edit APP_PASSWORD, SNAPTRADE_CLIENT_ID, and SNAPTRADE_CONSUMER_KEY

# Backend (serves REST API, /mcp, and built frontend on :8001)
cd backend
uv venv .venv && uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/uvicorn app.main:app --reload --port 8001

# Frontend dev server (proxies /api and /mcp to :8001)
cd ../frontend
npm ci && npm run dev
```

### Docker Compose (Local Build)
```bash
docker compose up -d --build
```

### TrueNAS (Prebuilt GHCR Image)
Pushes to `main` publish `ghcr.io/kalutes/portfolio_dashboard:latest` via `.github/workflows/docker-publish.yml`. Deploy [`docker-compose.truenas.yml`](docker-compose.truenas.yml) via TrueNAS Apps ("Install via YAML") or Dockge pointing `DATA_DIR` at your ZFS dataset containing `portfolio.sqlite`.

## Password Protection & Paired MCP Configuration

Set `APP_PASSWORD` to protect the web UI, REST API (`/api/*`, `/docs`), and Streamable HTTP MCP server (`/mcp`) with one shared password (leave empty to disable auth locally).

Connect **both** `cashflow` and `portfolio` MCP servers to your AI agent for unified net worth, savings rate, and asset-allocation analysis with zero double-counting:

```json
{
  "mcpServers": {
    "cashflow": {
      "url": "http://<truenas-ip>:8000/mcp",
      "headers": {
        "Authorization": "Bearer <CASHFLOW_APP_PASSWORD>"
      }
    },
    "portfolio": {
      "url": "http://<truenas-ip>:8001/mcp",
      "headers": {
        "Authorization": "Bearer <PORTFOLIO_APP_PASSWORD>"
      }
    }
  }
}
```

### MCP Tools

- **Read-only analytics**: `get_portfolio_overview`, `get_allocation`, `list_holdings`, `get_portfolio_history`, `get_historical_snapshot`, `compare_portfolio_dates`, `search_trades`, `get_monthly_trade_activity`, `get_sync_health`, `list_asset_tags`, `list_untagged_symbols`.
- **Scoped overlay writes** (never mutate synced brokerage records, frozen history, or trades): `upsert_asset_tags`, `delete_asset_tag`.

## Checks

```bash
# Backend tests (uses isolated temp SQLite fixtures only)
cd backend && .venv/bin/pytest -v

# Frontend typecheck & production build
cd frontend && npm run build
```
