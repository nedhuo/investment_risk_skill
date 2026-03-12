from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


VALID_ASSET_TYPES = {"stock", "etf", "fund", "gold_proxy"}
VALID_DIRECTIONS = {"bullish", "bearish", "neutral"}
VALID_EXECUTION_MODES = {
    "manual",
    "external_schedule",
    "maintenance",
    "verification",
    "tidy_weekly",
    "tidy_monthly",
    "tidy_quarterly",
    "event_triggered",
    "research_batch",
    "research_sweep",
    "research_walk_forward",
}


@dataclass(slots=True)
class InvestmentTarget:
    code: str
    name: str
    asset_type: str
    data_source: str = "csv"
    csv_path: str | None = None


@dataclass(slots=True)
class PriceCandle:
    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    asset_type: str = "etf"


@dataclass(slots=True)
class StrategySignal:
    signal_type: str
    direction: str
    strength: float
    weight: float
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class OpportunityRecord:
    symbol: str
    target_name: str
    triggered_conditions: list[str]
    opportunity_score: float
    signals: list[StrategySignal]
    event_window_active: bool = False
    event_window_names: list[str] = field(default_factory=list)
    driver_conflict: bool = False
    label: str = "neutral"


@dataclass(slots=True)
class RiskAlert:
    symbol: str
    trigger_name: str
    current_value: float
    threshold: float | None
    level: str
    risk_type: str
    event_context: bool = False
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(slots=True)
class RiskCheckResult:
    alerts: list[RiskAlert]
    risk_scores: dict[str, float]
    risk_scores_active: dict[str, float]


@dataclass(slots=True)
class PipelineResult:
    success: bool
    mode: str
    started_at: datetime
    ended_at: datetime
    report_path: str | None = None
    error_stage: str | None = None
    message: str | None = None
