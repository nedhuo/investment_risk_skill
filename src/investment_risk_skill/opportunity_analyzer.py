from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from .config import SkillConfig, TargetConfig
from .models import OpportunityRecord, PriceCandle, StrategySignal
from .strategies import (
    MACrossoverStrategy,
    NAVDeviationStrategy,
    RSIStrategy,
    StrategyRegistry,
    ValuationStrategy,
)
from .strategies.base import StrategyContext


class OpportunityAnalyzer:
    def __init__(self, config: SkillConfig):
        self.config = config
        self.registry = StrategyRegistry()
        self.registry.register(MACrossoverStrategy())
        self.registry.register(RSIStrategy())
        self.registry.register(ValuationStrategy())
        self.registry.register(NAVDeviationStrategy())

    def analyze(
        self, target: TargetConfig, candles: list[PriceCandle]
    ) -> OpportunityRecord:
        context = StrategyContext(
            target=target,
            candles=candles,
            strategy_weights=self.config.opportunity.strategy_weights,
            indicator_params=self.config.opportunity.indicator_params,
            driver_rules=self.config.opportunity.driver_rules,
        )
        signals = self.registry.evaluate_all(context)
        bullish_signals = [s for s in signals if s.direction == "bullish"]
        triggered_conditions = [s.signal_type for s in bullish_signals]
        event_window_active, event_window_names = self._active_event_windows(
            target.asset_type
        )
        driver_conflict = self._has_driver_conflict(signals)
        opportunity_score = self._calculate_score(
            target=target,
            bullish_signals=bullish_signals,
            event_window_active=event_window_active,
            driver_conflict=driver_conflict,
        )
        return OpportunityRecord(
            symbol=target.code,
            target_name=target.name,
            triggered_conditions=triggered_conditions,
            opportunity_score=opportunity_score,
            signals=signals,
            event_window_active=event_window_active,
            event_window_names=event_window_names,
            driver_conflict=driver_conflict,
        )

    def _active_event_windows(self, asset_type: str) -> tuple[bool, list[str]]:
        today = datetime.now(UTC).date()
        names: list[str] = []
        for window in self.config.opportunity.event_windows:
            if window.get("asset_types") and asset_type not in window.get("asset_types", []):
                continue
            event_date = date.fromisoformat(window["date"])
            start = event_date - timedelta(days=int(window.get("pre_days", 0)))
            end = event_date + timedelta(days=int(window.get("post_days", 0)))
            if start <= today <= end:
                names.append(window.get("name", event_date.isoformat()))
        return (len(names) > 0, names)

    def _has_driver_conflict(self, signals: list[StrategySignal]) -> bool:
        triggered = [
            s
            for s in signals
            if s.direction in {"bullish", "bearish"} and s.strength > 0
        ]
        if len(triggered) < 2:
            return False
        for left in triggered:
            for right in triggered:
                if left is right:
                    continue
                if left.direction == right.direction:
                    continue
                left_tags = set(left.metadata.get("driver_tags", []))
                right_tags = set(right.metadata.get("driver_tags", []))
                if not left_tags.intersection(right_tags):
                    return True
        return False

    def _calculate_score(
        self,
        target: TargetConfig,
        bullish_signals: list[StrategySignal],
        event_window_active: bool,
        driver_conflict: bool,
    ) -> float:
        raw = sum(s.strength * s.weight for s in bullish_signals)
        adjusted = raw
        if event_window_active:
            adjusted *= self.config.opportunity.event_window_factor
        if driver_conflict:
            adjusted *= self.config.opportunity.driver_conflict_factor
        theoretical_max = self._theoretical_max_weight(target)
        if theoretical_max <= 0 or raw == 0:
            return 0.0
        return max(0.0, min((adjusted / theoretical_max) * 100, 100.0))

    def _theoretical_max_weight(self, target: TargetConfig) -> float:
        weights = self.config.opportunity.strategy_weights
        total = weights.get("ma_cross", 0.0) + weights.get("rsi", 0.0)
        if target.asset_type in {"stock", "fund"}:
            total += weights.get("valuation", 0.0)
        if target.asset_type == "fund":
            total += weights.get("nav_deviation", 0.0)
        return total

