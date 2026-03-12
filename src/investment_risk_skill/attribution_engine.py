from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class AttributionResult:
    attribution_json: dict
    attributability: str
    consistency_score: float


class AttributionEngine:
    def __init__(self, noise_band_pct: float = 0.01, black_swan_pct: float = 0.08):
        self.noise_band_pct = noise_band_pct
        self.black_swan_pct = black_swan_pct

    def analyze(
        self,
        base_price: float,
        actual_close: float,
        predicted_direction: str,
        direction_correct: bool,
        target_hit: bool,
        historical_consistency: float,
    ) -> AttributionResult:
        change_pct = 0.0
        if base_price > 0:
            change_pct = (actual_close - base_price) / base_price
        magnitude = abs(change_pct)
        if magnitude >= self.black_swan_pct:
            attributability = "black_swan"
        elif magnitude <= self.noise_band_pct and not direction_correct:
            attributability = "noise"
        else:
            attributability = "attributable"
        consistency_score = self._next_consistency(
            previous=historical_consistency,
            direction_correct=direction_correct,
            attributability=attributability,
        )
        attribution_json = {
            "signal_layer": {
                "predicted_direction": predicted_direction,
                "direction_correct": direction_correct,
                "attributability": attributability,
            },
            "assumption_layer": {
                "target_hit": target_hit,
                "noise_band_pct": self.noise_band_pct,
                "black_swan_pct": self.black_swan_pct,
            },
            "magnitude_layer": {
                "base_price": base_price,
                "actual_close_price": actual_close,
                "actual_change_pct": change_pct,
            },
        }
        return AttributionResult(
            attribution_json=attribution_json,
            attributability=attributability,
            consistency_score=consistency_score,
        )

    def _next_consistency(
        self, previous: float, direction_correct: bool, attributability: str
    ) -> float:
        score = max(0.0, min(previous, 1.0))
        if attributability == "black_swan":
            return max(score * 0.98, 0.2)
        if attributability == "noise":
            return max(score * 0.95, 0.2)
        if direction_correct:
            score += 0.05
        else:
            score -= 0.07
        return max(0.0, min(score, 1.0))

