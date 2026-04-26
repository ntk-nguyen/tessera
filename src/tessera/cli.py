"""Top-level CLI: `tessera scan`, `tessera universe`, `tessera backtest`."""
from __future__ import annotations

import asyncio
from datetime import date

import typer

app = typer.Typer(help="Tessera — multi-signal options conviction engine.")


@app.command("universe")
def universe_cmd(
    as_of: str = typer.Option(default=None, help="ISO date (default: today)"),
):
    """Rebuild the universe + apply liquidity gates."""
    from tessera.data.universe import build_universe
    target = date.fromisoformat(as_of) if as_of else date.today()
    asyncio.run(build_universe(target))
    typer.echo(f"universe rebuilt for {target}")


@app.command("scan")
def scan_cmd(
    as_of: str = typer.Option(default=None),
    limit: int = typer.Option(default=20),
):
    """Daily scan + ranked setups."""
    import sys, runpy
    sys.argv = ["live_scan.py"]
    if as_of:
        sys.argv += ["--date", as_of]
    sys.argv += ["--limit", str(limit)]
    runpy.run_path("scripts/live_scan.py", run_name="__main__")


@app.command("backtest")
def backtest_cmd(
    start: str = typer.Option(...),
    end: str = typer.Option(...),
    tickers: str = typer.Option("AAPL,MSFT,NVDA,AMD,GOOGL,META,TSLA"),
    capital: float = typer.Option(100_000.0),
):
    """Walk-forward backtest."""
    import sys, runpy
    sys.argv = [
        "run_backtest.py", "--start", start, "--end", end,
        "--tickers", tickers, "--capital", str(capital),
    ]
    runpy.run_path("scripts/run_backtest.py", run_name="__main__")


if __name__ == "__main__":
    app()
