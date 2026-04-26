"""DuckDB cache layer.

All upstream calls (bars, options chains, IV history, flow, calendar) flow
through here. The cache is keyed by (provider, asset, as_of) so a backtest
can replay a session deterministically without re-hitting the network.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Iterator

import duckdb
import polars as pl

from tessera.config import settings


SCHEMA = """
CREATE TABLE IF NOT EXISTS bars (
    provider VARCHAR,
    ticker   VARCHAR,
    ts       TIMESTAMP,
    open     DOUBLE,
    high     DOUBLE,
    low      DOUBLE,
    close    DOUBLE,
    volume   DOUBLE,
    PRIMARY KEY (provider, ticker, ts)
);

CREATE TABLE IF NOT EXISTS chain_snapshots (
    provider   VARCHAR,
    ticker     VARCHAR,
    as_of      DATE,
    expiry     DATE,
    strike     DOUBLE,
    type       VARCHAR,
    bid        DOUBLE,
    ask        DOUBLE,
    iv         DOUBLE,
    delta      DOUBLE,
    gamma      DOUBLE,
    theta      DOUBLE,
    vega       DOUBLE,
    volume     BIGINT,
    open_interest BIGINT,
    PRIMARY KEY (provider, ticker, as_of, expiry, strike, type)
);

CREATE TABLE IF NOT EXISTS iv_history (
    provider VARCHAR,
    ticker   VARCHAR,
    date     DATE,
    iv30     DOUBLE,
    iv_rank  DOUBLE,
    PRIMARY KEY (provider, ticker, date)
);

CREATE TABLE IF NOT EXISTS flow (
    provider VARCHAR,
    ticker   VARCHAR,
    as_of    DATE,
    call_premium DOUBLE,
    put_premium  DOUBLE,
    sweep_count  INT,
    block_count  INT,
    repeated_uoa_sessions INT,
    PRIMARY KEY (provider, ticker, as_of)
);

CREATE TABLE IF NOT EXISTS earnings (
    ticker      VARCHAR,
    event_date  DATE,
    when_field  VARCHAR,
    eps_est     DOUBLE,
    eps_actual  DOUBLE,
    PRIMARY KEY (ticker, event_date)
);

CREATE TABLE IF NOT EXISTS universe (
    as_of  DATE,
    ticker VARCHAR,
    sector VARCHAR,
    in_sp500 BOOLEAN,
    passes_liquidity BOOLEAN,
    adv DOUBLE,
    PRIMARY KEY (as_of, ticker)
);

CREATE TABLE IF NOT EXISTS scan_results (
    as_of      DATE,
    ticker     VARCHAR,
    score      DOUBLE,
    tier       VARCHAR,
    direction  VARCHAR,
    expiry     DATE,
    strike     DOUBLE,
    type       VARCHAR,
    momentum   DOUBLE,
    squeeze    DOUBLE,
    flow       DOUBLE,
    iv_edge    DOUBLE,
    catalyst   DOUBLE,
    thesis     TEXT,
    PRIMARY KEY (as_of, ticker)
);
"""


class Cache:
    def __init__(self, path: Path | None = None):
        self.path = path or settings().cache_db
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _init_schema(self) -> None:
        with self.connect() as con:
            con.execute(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[duckdb.DuckDBPyConnection]:
        con = duckdb.connect(str(self.path))
        try:
            yield con
        finally:
            con.close()

    # --- Bars ---------------------------------------------------------------

    def upsert_bars(self, provider: str, ticker: str, df: pl.DataFrame) -> None:
        if df.is_empty():
            return
        rows = df.with_columns(
            pl.lit(provider).alias("provider"),
            pl.lit(ticker).alias("ticker"),
        ).select(["provider", "ticker", "ts", "open", "high", "low", "close", "volume"])
        with self.connect() as con:
            con.register("incoming", rows.to_pandas())
            con.execute(
                """
                INSERT OR REPLACE INTO bars
                SELECT * FROM incoming
                """
            )
            con.unregister("incoming")

    def get_bars(
        self, provider: str, ticker: str, start: date, end: date
    ) -> pl.DataFrame:
        with self.connect() as con:
            df = con.execute(
                """
                SELECT ts, open, high, low, close, volume
                FROM bars
                WHERE provider = ? AND ticker = ? AND ts BETWEEN ? AND ?
                ORDER BY ts
                """,
                [provider, ticker, start, end],
            ).pl()
        return df

    # --- Universe -----------------------------------------------------------

    def write_universe(
        self, as_of: date, members: list[dict]
    ) -> None:
        if not members:
            return
        df = pl.DataFrame(members).with_columns(pl.lit(as_of).alias("as_of"))
        with self.connect() as con:
            con.register("u", df.to_pandas())
            con.execute("DELETE FROM universe WHERE as_of = ?", [as_of])
            con.execute(
                "INSERT INTO universe SELECT as_of, ticker, sector, in_sp500, passes_liquidity, adv FROM u"
            )
            con.unregister("u")

    def read_universe(self, as_of: date, only_passing: bool = True) -> pl.DataFrame:
        with self.connect() as con:
            q = "SELECT * FROM universe WHERE as_of = ?"
            if only_passing:
                q += " AND passes_liquidity = TRUE"
            return con.execute(q + " ORDER BY ticker", [as_of]).pl()

    # --- Scan results -------------------------------------------------------

    def write_scan(self, as_of: date, rows: list[dict]) -> None:
        if not rows:
            return
        df = pl.DataFrame(rows).with_columns(pl.lit(as_of).alias("as_of"))
        with self.connect() as con:
            con.register("s", df.to_pandas())
            con.execute("DELETE FROM scan_results WHERE as_of = ?", [as_of])
            con.execute(
                """
                INSERT INTO scan_results
                SELECT as_of, ticker, score, tier, direction, expiry, strike, type,
                       momentum, squeeze, flow, iv_edge, catalyst, thesis
                FROM s
                """
            )
            con.unregister("s")

    def read_scan(self, as_of: date) -> pl.DataFrame:
        with self.connect() as con:
            return con.execute(
                "SELECT * FROM scan_results WHERE as_of = ? ORDER BY score DESC",
                [as_of],
            ).pl()
