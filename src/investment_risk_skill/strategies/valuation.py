from __future__ import annotations

from statistics import mean

from .base import StrategyContext, make_signal


class ValuationStrategy:
    name = "valuation"
    supported_asset_types = {"stock", "fund"}

    def evaluate(self, context: StrategyContext):
        closes = [c.close for c in context.candles]
        lookback = int(context.indicator_params.get("valuation_lookback", 30))
        if len(closes) < lookback:
            return make_signal(self.name, "neutral", 0.0, context)
        baseline = mean(closes[-lookback:])
        deviation = (closes[-1] - baseline) / max(baseline, 1e-6)
        threshold = float(context.indicator_params.get("valuation_threshold", 0.05))
        if deviation <= -threshold:
            direction = "bullish"
            strength = min(abs(deviation) / max(threshold * 3, 1e-6), 1.0)
        elif deviation >= threshold:
            direction = "bearish"
            strength = min(abs(deviation) / max(threshold * 3, 1e-6), 1.0)
        else:
            direction = "neutral"
            strength = 0.0
        return make_signal(
            self.name,
            direction,
            strength,
            context,
            metadata={"deviation": deviation},
        )

