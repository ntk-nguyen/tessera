"""Hard gates + composite scoring."""

from tessera.scoring.composite import CompositeScore, Conviction, score_setup
from tessera.scoring.gates import GateResult, evaluate_gates

__all__ = ["CompositeScore", "Conviction", "GateResult", "evaluate_gates", "score_setup"]
