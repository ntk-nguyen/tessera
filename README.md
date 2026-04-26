# Tessera

> A mosaic of independent signals → one high-conviction options trade.

Tessera scores liquid US equity options setups across five orthogonal signal layers
(momentum, squeeze, options flow, IV edge, catalyst), then picks the optimal expiry
and strike for each setup. Everything is validated against a walk-forward backtest
before any capital is risked.

See [`CLAUDE.md`](./CLAUDE.md) for the full design spec.

## Quick start

```bash
# Install
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Configure
cp .env.example .env
# fill in MASSIVE_API_KEY, ANTHROPIC_API_KEY, etc.

# Seed the universe (S&P 500 + liquidity gates)
python scripts/seed_universe.py

# Run a daily scan
python scripts/live_scan.py

# Run a backtest
python scripts/run_backtest.py --start 2022-01-01 --end 2024-12-31

# Start the API
uvicorn tessera.api.main:app --reload
# Dashboard at http://localhost:8000/
```

## Layout

```
src/tessera/
  config.py           # Settings + paths
  data/               # adapters, universe, DuckDB cache
  signals/            # the five signal scorers
  scoring/            # hard gates + composite score
  selection/          # DTE + strike pickers
  risk/               # sizing + exits
  backtest/           # walk-forward engine, slippage, metrics
  api/                # FastAPI app + routes
```

## Tests

```bash
pytest -q
```

## Status

Early development. Signals implemented; backtest engine functional but minimal;
options data source still TBD (see CLAUDE.md "Open Questions").
