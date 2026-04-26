# Tessera

> A mosaic of independent signals → one high-conviction options trade.

## Vision

Most options "scanners" are single-signal toys. Tessera is a multi-signal **conviction engine** for liquid US equity options. It scores setups across five orthogonal signal layers, lets the filter pick the optimal expiry and strike for each setup, and validates everything against a rigorous walk-forward backtest before a dollar gets risked.

**Target performance** (the real test, not vibes):
- Win rate: 75-85% on passing setups
- Average winner: +30-50% on premium
- Average loser: -30-40% on premium (disciplined cuts, no -100% surprises)
- Expectancy per trade: +15-25% of capital risked
- Max drawdown: <15% of allocated capital

These are validation thresholds. If the backtest can't hit them out-of-sample, the strategy doesn't ship.

---

## Universe

- **Liquid S&P 500 names** with optionable chains
- Hard liquidity gates per ticker:
  - Underlying ADV >5M shares
  - Bid-ask spread <5% of mid on target strike
  - Open interest >1,000 on target strike
  - Daily option volume >500 on target strike
- Dynamic universe — re-eval membership weekly, not just at S&P rebalance dates

---

## The Five Signals

Each signal produces a normalized score 0-100. Signals are **orthogonal** by design — they capture different aspects of a setup, so when they all light up together, the conviction is real.

### 1. Momentum (`signals/momentum.py`)

Direction + strength of trend on the underlying.

- **RSI(14)**: target 55-72 (rising but not exhausted)
- **ADX(14)**: target >22 (trend has actual force)
- **MA stack**: price > 8 EMA > 21 EMA > 50 SMA for bullish, inverse for bearish
- **MACD histogram**: rising for >3 sessions
- **Score**: weighted blend, with hard floor (price must be on the right side of 21 EMA)

### 2. Squeeze (`signals/squeeze.py`)

The TTM Squeeze (John Carter) — Bollinger Bands inside Keltner Channels means volatility is compressing and energy is building.

- **Squeeze ON**: BB(20, 2.0) inside KC(20, 1.5 ATR) — coiled spring
- **Squeeze just released**: BB exits KC — fire signal
- **Momentum oscillator** (Carter's): direction of expected release
- **Sweet spot**: squeeze on for 6+ sessions, then released in last 1-3 sessions, momentum oscillator confirming direction
- **Score**: time-in-squeeze × release-recency × oscillator alignment

This is the **timing** signal. Momentum says where, squeeze says *when*.

### 3. Options Flow / UOA (`signals/flow.py`)

Institutional positioning via unusual options activity.

- **Sources**: Unusual Whales API (primary), Flowalgo (secondary if budget)
- **Signals tracked**:
  - Net premium imbalance (calls - puts) over rolling 5 sessions
  - Sweep detection (aggressive multi-exchange fills)
  - Block trades >$1M premium
  - Repeated UOA in same direction across multiple sessions
- **Direction match**: flow must align with momentum direction (calls bought aggressively + bullish momentum = score boost; mismatch = score penalty)
- **Score**: flow_strength × direction_alignment × recency_decay

### 4. IV Edge (`signals/iv_edge.py`)

Are we buying premium that's fairly priced relative to expected realized vol?

- **IV Rank** (current IV vs trailing 52-week range, not IV percentile)
- **IV vs Realized**: front-month IV / 20-day realized vol ratio
- **Term structure**: contango (front < back) preferred for directional buys
- **Hard gates**:
  - Skip if IV rank <15 (no juice — option won't expand even if right)
  - Skip if IV rank >85 (over-priced — vol crush risk dominates)
- **Sweet spot**: IV rank 25-65, IV/RV ratio <1.3 (option not pricing in full expected move)
- **Score**: distance from optimal range, penalized at extremes

### 5. Catalyst Calendar (`signals/catalyst.py`)

Known events that historically cause moves.

- **Earnings**: distance to next earnings, post-earnings drift detection
- **Sector peer earnings**: Intel earnings → AMD, NVDA read-through (the AMD trade pattern)
- **Macro**: FOMC, CPI, NFP, OPEC, major economic releases
- **Company-specific**: investor days, product launches, FDA dates (biotech)
- **Score**: catalyst proximity × historical move magnitude × directional bias from prior surprises

**Critical rule**: if catalyst is within 30 days, expiry must be **after** the catalyst date (no getting pinned by IV crush on a winning thesis).

---

## Scoring Model

Hybrid: hard gates + soft scoring.

### Hard Gates (binary — must all pass)

```
liquidity_ok AND
iv_rank_in_band(15, 85) AND
underlying_adv > 5M AND
no_earnings_inside_expiry_window AND
spread_pct < 5%
```

If any fail → setup rejected, no score computed.

### Soft Score (weighted composite)

```python
score = (
    0.20 * momentum_score +
    0.25 * squeeze_score +      # weighted highest — timing matters
    0.20 * flow_score +
    0.15 * iv_edge_score +
    0.20 * catalyst_score
)
```

**Conviction tiers**:
- 80-100: A-tier setup (full size)
- 65-79: B-tier (half size)
- 50-64: watchlist only, no trade
- <50: ignore

Weights are starting values. The backtest will tune them via grid search on the walk-forward training window — final weights come from data, not opinion.

---

## DTE & Strike Selection

The filter picks expiry and strike based on setup type. No fixed DTE.

### DTE Logic

```
if catalyst within 30 days:
    expiry = first monthly >= catalyst_date + 7
elif squeeze just released:
    expiry = 30-45 DTE  # release plays out in 5-15 sessions, want cushion
elif pure momentum, no immediate catalyst:
    expiry = 45-60 DTE  # max theta cushion for grinding moves
elif lower conviction (B-tier):
    expiry = 60-90 DTE  # buy more time, smaller size
```

### Strike Logic

- **Default delta range**: 0.30-0.50
- **A-tier conviction**: 0.40-0.50 delta (closer to ATM, max gamma)
- **B-tier**: 0.30-0.40 delta (more time, less premium at risk)
- **Avoid**: strikes with OI <1000 even if model wants them
- **Prefer**: strikes near psychological round numbers (more flow there)

---

## Risk Management

### Position Sizing
- **Max risk per trade**: 1.5% of account on A-tier, 0.75% on B-tier
- **Max concurrent positions**: 6
- **Max sector concentration**: 30% of open risk in any GICS sector
- **Correlation cap**: max 2 positions with rolling 60d correlation >0.7

### Exit Rules
- **Profit target**: 30-50% of premium (default 40%, parameterized per setup)
- **Hard stop**: -40% on premium OR underlying breaks invalidation level (whichever first)
- **Time stop**: if setup hasn't moved by 50% of remaining DTE, close at market
- **Catalyst exit**: close 1 trading day before known catalyst unless thesis is the catalyst itself

The hard stop is non-negotiable. This is the lever that pulls the win-rate distribution from 70%-with-fat-tails to 80%-with-truncated-tails.

---

## Tech Stack

Aligned with your existing patterns (Verde Cancha, Lucentra).

- **Language**: Python 3.11+
- **Backend**: FastAPI
- **Data**: Polars for speed, Pandas for compatibility where needed
- **TA library**: `pandas-ta` (don't reinvent RSI/ADX/BB/KC)
- **Storage**:
  - DuckDB for local backtest data
  - Postgres (Railway) for production signal cache
- **Backtest**: custom engine (vectorbt is tempting but options backtesting needs custom)
- **Frontend**: vanilla JS dark theme (consistent with Verde Cancha) — dashboard for live setup ranking
- **Deploy**: Railway (backend) + Cloudflare Pages (frontend)
- **AI**: Claude API for setup commentary / thesis generation per setup

### Data Source Decision (open question)

| Source | SEC | Underlying OHLCV | Options chains (live) | Options chains (history) |
|--------|-----|------------------|------------------------|---------------------------|
| Massive API | ✅ | ?  | ? | ? |
| Polygon.io | — | ✅ | ✅ | ✅ ($199/mo Options Starter) |
| ORATS | — | — | ✅ | ✅ (gold standard, pricier) |
| Unusual Whales | — | — | ✅ flow | partial |
| Tradier | — | ✅ | ✅ | limited |

**Action item**: confirm what Massive covers on options before committing. If options history isn't there, Polygon Options Starter is probably the right add.

---

## Repository Structure

```
tessera/
├── CLAUDE.md                    # this file
├── pyproject.toml
├── README.md
├── .env.example
├── src/tessera/
│   ├── __init__.py
│   ├── config.py
│   ├── data/
│   │   ├── adapters/            # massive, polygon, uw, tradier
│   │   ├── universe.py          # S&P 500 membership + liquidity gates
│   │   └── cache.py             # DuckDB cache layer
│   ├── signals/
│   │   ├── base.py              # Signal ABC
│   │   ├── momentum.py
│   │   ├── squeeze.py
│   │   ├── flow.py
│   │   ├── iv_edge.py
│   │   └── catalyst.py
│   ├── scoring/
│   │   ├── gates.py             # hard liquidity/IV gates
│   │   └── composite.py         # weighted score → conviction tier
│   ├── selection/
│   │   ├── dte.py               # expiry picker
│   │   └── strike.py            # delta/strike picker
│   ├── risk/
│   │   ├── sizing.py
│   │   └── exits.py
│   ├── backtest/
│   │   ├── engine.py            # walk-forward, no look-ahead
│   │   ├── slippage.py          # realistic fills
│   │   └── metrics.py           # win rate, expectancy, drawdown, distribution
│   └── api/
│       ├── main.py              # FastAPI app
│       └── routes/
├── tests/
│   ├── unit/
│   └── integration/
├── notebooks/                   # research, signal validation
├── scripts/
│   ├── seed_universe.py
│   ├── run_backtest.py
│   └── live_scan.py
├── frontend/                    # vanilla JS dashboard
└── data/                        # local DuckDB cache (gitignored)
```

---

## Phase Plan

### Phase 1 — Foundation (Week 1-2)
- [ ] Resolve data source question (Massive coverage check → add Polygon if needed)
- [ ] Universe ingestion + liquidity gates
- [ ] DuckDB cache layer with daily refresh job
- [ ] Repo scaffold + CI

### Phase 2 — Signals (Week 2-4)
- [ ] Momentum signal + unit tests on known setups
- [ ] Squeeze signal (this is the differentiator — get it right)
- [ ] IV edge signal
- [ ] Catalyst calendar adapter (earnings via finnhub or massive)
- [ ] Flow signal (Unusual Whales adapter)
- [ ] Each signal validated standalone before composite

### Phase 3 — Scoring + Selection (Week 4-5)
- [ ] Hard gate engine
- [ ] Composite scoring with starting weights
- [ ] DTE selector
- [ ] Strike selector

### Phase 4 — Backtest (Week 5-7)
- [ ] Walk-forward engine with proper train/test isolation
- [ ] Realistic slippage model (1/2 spread + commission)
- [ ] Distribution analysis (not just averages — show the tails)
- [ ] Weight optimization via grid search on training window
- [ ] Out-of-sample validation on held-out year

### Phase 5 — Live (Week 7-8)
- [ ] FastAPI endpoints for daily scan
- [ ] Dashboard frontend
- [ ] Paper trading log (track every signal-fired trade for 90 days)
- [ ] Daily setup ranking email/Slack notification

### Phase 6 — Capital (Week 12+)
- [ ] Only after paper trading validates the backtest
- [ ] Start at 25% of intended size
- [ ] Scale to full size only after 30 closed live trades match expected distribution

---

## Backtest Methodology (the most important section)

This is what separates Tessera from the kind of "I made 10x on this AMD trade" rationalization that started this conversation.

### Hard rules
1. **No look-ahead bias**: signal computed only with data available at decision time
2. **Walk-forward only**: train on rolling 24-month window, test on next 3 months, advance, repeat
3. **Out-of-sample reserve**: hold out the most recent 12 months, never touched until final validation
4. **Realistic fills**: assume entry at midpoint + half spread, exit at midpoint - half spread
5. **Survivorship**: use point-in-time S&P 500 membership, not current

### What we measure
Not just win rate and average return. The full distribution:

- Win rate, with confidence interval
- Average winner, average loser, ratio
- Median trade (more honest than mean)
- 5th/95th percentile outcomes
- Max drawdown, max consecutive losses
- Sharpe, Sortino on the trade series
- **Tail check**: how many -90%+ losers? If >5% of trades, the strategy is hiding risk

### Failure conditions (project doesn't ship if)
- Out-of-sample win rate <70%
- Out-of-sample expectancy <+10% per trade
- More than 8% of losers are -90% or worse
- Strategy only works in one regime (test 2018, 2020, 2022, 2023, 2024 separately)

---

## Open Questions

1. **Data**: confirm Massive's options data coverage. Do they have historical chains with bid/ask/IV/Greeks at each strike/expiry, or just SEC?
2. **Flow source**: Unusual Whales or Flowalgo? UW has better API; FA has stronger sweep detection.
3. **Squeeze variant**: standard TTM (BB inside KC) or LazyBear's squeeze pro (with fired/release dynamics)?
4. **Backtest engine**: build custom or extend `vectorbt-pro`? Custom gives more control on options-specific quirks.
5. **Position sizing**: fixed fractional (1.5% per A-tier) or Kelly-fraction-based on backtest expectancy?

---

## Naming + Identity

**Tessera** — Latin for the small tile in a mosaic. No single tile is the picture. The picture emerges only when enough tiles align.

That's the thesis: no single signal trades; the mosaic does.

---

## Standard Caveats

This is a software project for personal research and trading. Not investment advice. Past backtest performance does not guarantee future results. Options can lose 100% of premium. Live trading should follow only after paper trading validates the backtest distribution.


# Tessera CLAUDE.md — Regime Layer Addition

> Paste these sections into `CLAUDE.md`. Three insert points marked. Final section is a Claude Code prompt to drive the implementation.

---

## INSERT 1 — Add as new signal #6 in "The Five Signals" section (rename to "The Six Signals")

### 6. Regime / Dealer Positioning (`signals/regime.py`)

The structural backdrop that determines whether every other signal works as advertised.

Dealer gamma exposure (GEX) tells us how market makers are positioned in aggregate. Their hedging is forced — they don't choose, they have to delta-hedge whatever inventory they're stuck with. That hedging is mechanical flow that either dampens or amplifies every move in the underlying.

- **Net Dealer Gamma (GEX)**: positive = dealers long gamma, sell rallies / buy dips, dampens moves → choppy mean-reversion. Negative = dealers short gamma, buy strength / sell weakness, amplifies moves → trends.
- **Zero-gamma flip level**: price level where net gamma flips sign. Crossing it changes regime intraday.
- **Dark pool index (DIX)**: institutional accumulation off-exchange. High DIX = institutions buying quietly.
- **Vol skew (25-delta put / 25-delta call IV)**: rising skew = paying up for downside protection, often precedes weakness.
- **Term structure**: front-month IV vs 90-day IV. Backwardation = near-term hedging demand.

**Score**: this signal does NOT enter the composite as an additive term. It's a **regime filter** that modifies how the composite is interpreted (see updated Scoring Model section).

**Data**: SqueezeMetrics ($), SpotGamma ($$), Unusual Whales (already paying), or compute from CBOE end-of-day chain. Start with UW since the subscription's already there.

---

## INSERT 2 — REPLACE the existing "Scoring Model" section with this updated version

## Scoring Model

Three layers: hard gates (binary), composite score (0-100), regime modifier (multiplier on conviction).

### Layer 1: Hard Gates (binary — must all pass)

```
liquidity_ok AND
iv_rank_in_band(15, 85) AND
underlying_adv > 5M AND
no_earnings_inside_expiry_window AND
spread_pct < 5%
```

If any fail → setup rejected, no score computed.

### Layer 2: Composite Score (5 signals, weighted)

```python
score = (
    0.20 * momentum_score +
    0.25 * squeeze_score +      # weighted highest — timing matters
    0.20 * flow_score +
    0.15 * iv_edge_score +
    0.20 * catalyst_score
)
```

### Layer 3: Regime Modifier

Regime doesn't add to the score — it modifies the conviction threshold and sizing.

```python
regime = classify_regime(gex, dix, skew, term_structure)
# regime ∈ {AMPLIFY, NEUTRAL, DAMPEN, FLIP}

if regime == "AMPLIFY":      # negative GEX, trends work
    conviction_threshold = 65   # A-tier easier to hit
    size_multiplier = 1.0
    stop_multiplier = 1.0
elif regime == "NEUTRAL":
    conviction_threshold = 70
    size_multiplier = 0.85
    stop_multiplier = 1.0
elif regime == "DAMPEN":     # positive GEX, chop
    conviction_threshold = 80   # only A+ setups trade
    size_multiplier = 0.5       # half size
    stop_multiplier = 0.7       # tighter stops, moves don't extend
elif regime == "FLIP":       # within 1 day of zero-gamma crossing
    flag_for_review = True      # don't auto-trade, alert only
```

**Conviction tiers** (regime-adjusted):
- score >= conviction_threshold + 10 → A-tier (full size × multiplier)
- score >= conviction_threshold → B-tier (half size × multiplier)
- below threshold → no trade

Same composite score behaves differently in different regimes. A 75 in AMPLIFY is a full-size A-tier; a 75 in DAMPEN is below threshold and skipped.

---

## INSERT 3 — REPLACE the existing repo structure entry for `signals/` with this

```
│   ├── signals/
│   │   ├── base.py              # Signal ABC
│   │   ├── momentum.py
│   │   ├── squeeze.py
│   │   ├── flow.py
│   │   ├── iv_edge.py
│   │   ├── catalyst.py
│   │   └── regime.py            # GEX, DIX, skew, term — produces regime classification
```

And update `scoring/`:

```
│   ├── scoring/
│   │   ├── gates.py             # hard liquidity/IV gates
│   │   ├── composite.py         # weighted 5-signal composite
│   │   └── regime_modifier.py   # applies regime-adjusted conviction & sizing
```

---

## INSERT 4 — Add to "Risk Management → Position Sizing" subsection

- **Regime-adjusted sizing**: nominal sizes (1.5% A-tier / 0.75% B-tier) are multiplied by the regime size multiplier. Worst case (DAMPEN regime, B-tier): 0.75% × 0.5 = 0.375% of account at risk. This is intentional — DAMPEN regimes have historically chopped out tighter setups even when the directional read was correct.

---

## INSERT 5 — Add to "Phase Plan → Phase 2 — Signals"

- [ ] Regime signal (GEX classifier from UW data, DIX/skew/term lookups)
- [ ] Regime classifier unit tests using known regime examples (negative GEX in March 2020, positive GEX in mid-2023)

---

## INSERT 6 — Add to "Backtest Methodology → What we measure"

- **Performance by regime**: report win rate, expectancy, and average return separately for AMPLIFY / NEUTRAL / DAMPEN regimes. If the strategy only works in one regime, that's a finding worth knowing before live.

---

## CLAUDE CODE PROMPT

Once `CLAUDE.md` is updated, paste this into your active CC session (or start a fresh one):

```
The CLAUDE.md spec has been updated to add a sixth signal: regime / dealer positioning,
plus a new scoring layer that uses regime to modify conviction thresholds and position sizing.

Please:
1. Re-read CLAUDE.md, paying attention to:
   - The new "Regime / Dealer Positioning" signal section
   - The updated "Scoring Model" section (now three layers)
   - The updated repo structure (new regime.py and regime_modifier.py)
   - The new Phase 2 task for regime signal
2. Summarize back to me what changed and what you understand the new architecture to be,
   before writing any code.
3. Wait for my confirmation before implementing.

Do NOT modify any signal files that are already complete from Phase 1/2 work — the existing
five signals (momentum, squeeze, flow, iv_edge, catalyst) keep their current weights and
composite formula. The regime layer is additive.
```

The "summarize before coding" step is the critical bit — it surfaces misunderstandings before any wrong code gets written. CC tends to over-eagerly start editing files; this slows it down enough to verify it actually got the design.