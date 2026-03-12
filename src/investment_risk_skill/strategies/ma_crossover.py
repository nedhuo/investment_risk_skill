from __future__ import annotations

from statistics import mean

from .base import StrategyContext, make_signal


class MACrossoverStrategy:
    name = "ma_cross"
    supported_asset_types = {"stock", "etf", "gold_proxy", "fund"}

    def evaluate(self, context: StrategyContext):
        closes = [c.close for c in context.candles]
        fast_window = int(context.indicator_params.get("ma_fast_window", 5))
        slow_window = int(context.indicator_params.get("ma_slow_window", 20))
        if len(closes) < slow_window:
            return make_signal(self.name, "neutral", 0.0, context)
        fast = mean(closes[-fast_window:])
        slow = mean(closes[-slow_window:])
        direction = "bullish" if fast > slow else "bearish"
        strength = min(abs(fast - slow) / max(slow, 1e-6), 1.0)
        return make_signal(self.name, direction, strength, context)

