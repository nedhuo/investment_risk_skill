from __future__ import annotations

from .base import StrategyContext, make_signal


class RSIStrategy:
    name = "rsi"
    supported_asset_types = {"stock", "etf", "gold_proxy", "fund"}

    def evaluate(self, context: StrategyContext):
        closes = [c.close for c in context.candles]
        period = int(context.indicator_params.get("rsi_period", 14))
        oversold = float(context.indicator_params.get("rsi_oversold", 35))
        overbought = float(context.indicator_params.get("rsi_overbought", 70))
        if len(closes) < period + 1:
            return make_signal(self.name, "neutral", 0.0, context)
        rsi = _compute_rsi(closes[-(period + 1) :], period=period)
        if rsi < oversold:
            direction = "bullish"
            strength = min((oversold - rsi) / max(oversold, 1e-6), 1.0)
        elif rsi > overbought:
            direction = "bearish"
            strength = min((rsi - overbought) / max(100 - overbought, 1e-6), 1.0)
        else:
            direction = "neutral"
            strength = 0.0
        return make_signal(self.name, direction, strength, context, metadata={"rsi": rsi})


def _compute_rsi(closes: list[float], period: int = 14) -> float:
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [d for d in deltas if d > 0]
    losses = [-d for d in deltas if d < 0]
    avg_gain = sum(gains[-period:]) / period if gains else 0.0
    avg_loss = sum(losses[-period:]) / period if losses else 0.0
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))

