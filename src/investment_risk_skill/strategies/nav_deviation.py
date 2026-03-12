from __future__ import annotations

from statistics import mean

from .base import StrategyContext, make_signal


class NAVDeviationStrategy:
    name = "nav_deviation"
    supported_asset_types = {"fund"}

    def evaluate(self, context: StrategyContext):
        closes = [c.close for c in context.candles]
        lookback = int(context.indicator_params.get("nav_lookback", 20))
        threshold = float(context.indicator_params.get("nav_threshold", 0.03))
        if len(closes) < lookback:
            return make_signal(self.name, "neutral", 0.0, context)
        nav_mean = mean(closes[-lookback:])
        deviation = (closes[-1] - nav_mean) / max(nav_mean, 1e-6)
        if deviation < -threshold:
            direction = "bullish"
            strength = min(abs(deviation) / max(threshold * 3, 1e-6), 1.0)
        elif deviation > threshold:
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

