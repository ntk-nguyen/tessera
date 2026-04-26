"""Centralized configuration for Tessera.

Settings come from environment variables (loaded from .env via pydantic-settings).
All knobs that affect strategy behavior live in `StrategyConfig` so the backtest
engine can sweep them.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment-backed settings."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Adapters
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    massive_api_key: str | None = Field(default=None, alias="MASSIVE_API_KEY")
    polygon_api_key: str | None = Field(default=None, alias="POLYGON_API_KEY")
    uw_api_key: str | None = Field(default=None, alias="UW_API_KEY")
    tradier_api_key: str | None = Field(default=None, alias="TRADIER_API_KEY")

    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    data_dir: Path = Field(
        default=PROJECT_ROOT / "data", alias="TESSERA_DATA_DIR"
    )

    @property
    def cache_db(self) -> Path:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return self.data_dir / "tessera.duckdb"


class LiquidityGates(BaseModel):
    """Hard liquidity gates per CLAUDE.md."""

    underlying_adv_min: float = 5_000_000
    spread_pct_max: float = 0.05
    open_interest_min: int = 1_000
    option_volume_min: int = 500


class IVGates(BaseModel):
    iv_rank_min: float = 15.0
    iv_rank_max: float = 85.0
    iv_rank_sweet_low: float = 25.0
    iv_rank_sweet_high: float = 65.0
    iv_rv_max: float = 1.3


class ScoringWeights(BaseModel):
    """Composite weights — final values come from backtest grid search."""

    momentum: float = 0.20
    squeeze: float = 0.25
    flow: float = 0.20
    iv_edge: float = 0.15
    catalyst: float = 0.20

    def normalized(self) -> "ScoringWeights":
        total = self.momentum + self.squeeze + self.flow + self.iv_edge + self.catalyst
        if total == 0:
            return self
        return ScoringWeights(
            momentum=self.momentum / total,
            squeeze=self.squeeze / total,
            flow=self.flow / total,
            iv_edge=self.iv_edge / total,
            catalyst=self.catalyst / total,
        )


class ConvictionTiers(BaseModel):
    a_tier_min: float = 80.0
    b_tier_min: float = 65.0
    watchlist_min: float = 50.0


class RiskConfig(BaseModel):
    a_tier_risk_pct: float = 0.015
    b_tier_risk_pct: float = 0.0075
    max_concurrent: int = 6
    max_sector_pct: float = 0.30
    correlation_cap: float = 0.7
    max_correlated_positions: int = 2

    profit_target_pct: float = 0.40
    hard_stop_pct: float = -0.40
    time_stop_dte_pct: float = 0.50  # close at this fraction of remaining DTE if no move


class StrategyConfig(BaseModel):
    """Top-level strategy knobs the backtest can sweep."""

    weights: ScoringWeights = ScoringWeights()
    tiers: ConvictionTiers = ConvictionTiers()
    liquidity: LiquidityGates = LiquidityGates()
    iv: IVGates = IVGates()
    risk: RiskConfig = RiskConfig()


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings()


@lru_cache(maxsize=1)
def strategy() -> StrategyConfig:
    return StrategyConfig()
