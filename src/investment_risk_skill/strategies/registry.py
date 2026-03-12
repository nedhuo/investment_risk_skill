from __future__ import annotations

from dataclasses import dataclass, field

from .base import BaseStrategy, StrategyContext


@dataclass(slots=True)
class StrategyRegistry:
    _strategies: dict[str, BaseStrategy] = field(default_factory=dict)

    def register(self, strategy: BaseStrategy) -> None:
        self._strategies[strategy.name] = strategy

    def all(self) -> list[BaseStrategy]:
        return list(self._strategies.values())

    def evaluate_all(self, context: StrategyContext):
        signals = []
        for strategy in self.all():
            if context.target.asset_type not in strategy.supported_asset_types:
                continue
            signals.append(strategy.evaluate(context))
        return signals

