from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from ..config import TargetConfig
from ..models import PriceCandle, StrategySignal


@dataclass(slots=True)
class StrategyContext:
    target: TargetConfig
    candles: list[PriceCandle]
    strategy_weights: dict[str, float]
    indicator_params: dict[str, Any] = field(default_factory=dict)
    driver_rules: dict[str, list[str]] = field(default_factory=dict)


class BaseStrategy(Protocol):
    name: str
    supported_asset_types: set[str]

    def evaluate(self, context: StrategyContext) -> StrategySignal:
        ...


def make_signal(
    name: str,
    direction: str,
    strength: float,
    context: StrategyContext,
    metadata: dict[str, Any] | None = None,
) -> StrategySignal:
    payload = metadata or {}
    payload["driver_tags"] = context.driver_rules.get(name, [])
    return StrategySignal(
        signal_type=name,
        direction=direction,
        strength=max(0.0, min(strength, 1.0)),
        weight=context.strategy_weights.get(name, 0.0),
        metadata=payload,
    )

