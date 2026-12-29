# Portfolio — Agent Guidelines

## Private financial data

Never put personal account names, identifiers, number suffixes, balances, transaction records, credentials, or user-specific accounting rules in tracked source files, tests, documentation, or deployment templates. Store account exclusions, trade account links, manual holdings, asset tags, and other personal configuration only in the private SQLite database (`data/portfolio.sqlite`). Tests must use synthetic fixtures in temporary directories. Keep production exports and audit findings under ignored `data/`; inspect `git diff` for personal data before finishing work.

## Architecture & Conventions

- Single-container FastAPI + SQLite + Vite/React/Tailwind v4 ("Obsidian Ledger") PWA + embedded Streamable HTTP MCP server (`/mcp`), matching `/home/kalutes/cashflow`.
- Frozen daily historical valuations (`portfolio_values`, `portfolio_holdings`) are append-only and protected by SQLite triggers; never drop or bypass those triggers.
- Core synced brokerage facts and historical records are read-only via MCP; MCP writes are strictly scoped to the `asset_tags` classification overlay.
