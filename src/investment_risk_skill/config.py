from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import VALID_ASSET_TYPES


@dataclass(slots=True)
class DataStoreConfig:
    db_path: str = "data/investment_risk_alert.db"
    report_output_dir: str = "reports"
    retention_days: int = 365


@dataclass(slots=True)
class TargetConfig:
    code: str
    name: str
    asset_type: str
    data_source: str = "csv"
    fallback_sources: list[str] = field(default_factory=list)
    csv_path: str | None = None


@dataclass(slots=True)
class IndicatorThreshold:
    value: float
    direction: str


@dataclass(slots=True)
class OpportunityConfig:
    event_window_factor: float
    driver_conflict_factor: float
    strategy_weights: dict[str, float]
    indicator_params: dict[str, Any] = field(default_factory=dict)
    event_windows: list[dict[str, Any]] = field(default_factory=list)
    driver_rules: dict[str, list[str]] = field(default_factory=dict)


@dataclass(slots=True)
class RiskConfig:
    thresholds: dict[str, IndicatorThreshold]
    risk_score_weights: dict[str, float]
    signal_thresholds: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class ChannelConfig:
    enabled: bool = True
    path: str | None = None
    url: str | None = None
    timeout_seconds: int = 10
    headers: dict[str, str] = field(default_factory=dict)
    bot_token: str | None = None
    chat_id: str | None = None
    webhook_key: str | None = None


@dataclass(slots=True)
class RetryConfig:
    max_attempts: int = 3
    backoff_seconds: list[int] = field(default_factory=lambda: [5, 15, 30])


@dataclass(slots=True)
class AlertConfig:
    channels: dict[str, ChannelConfig]
    retry: RetryConfig


@dataclass(slots=True)
class LabelRule:
    opportunity_min: float | None = None
    opportunity_max: float | None = None
    risk_min: float | None = None
    risk_max: float | None = None


@dataclass(slots=True)
class SkillConfig:
    data_store: DataStoreConfig
    targets: list[TargetConfig]
    opportunity: OpportunityConfig
    risk: RiskConfig
    alerts: AlertConfig
    labels: dict[str, LabelRule]
    attribution: dict[str, Any] = field(default_factory=dict)
    research: dict[str, Any] = field(default_factory=dict)
    prediction: dict[str, Any] = field(default_factory=dict)


def validate_config_file(path: str) -> list[str]:
    errors: list[str] = []
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"file: {exc}"]
    errors.extend(_validate_root(raw))
    return errors


def load_config(path: str) -> SkillConfig:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = _validate_root(raw)
    if errors:
        raise ValueError("Invalid config: " + "; ".join(errors))
    return _parse_skill_config(raw)


def _validate_root(raw: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for key in ("data_store", "targets", "opportunity", "risk", "alerts", "labels"):
        if key not in raw:
            errors.append(f"{key}: missing required section")
    targets = raw.get("targets", [])
    for idx, target in enumerate(targets):
        asset_type = target.get("asset_type")
        if asset_type not in VALID_ASSET_TYPES:
            errors.append(f"targets.{idx}.asset_type: unsupported asset_type")
        if target.get("data_source") == "csv" and not target.get("csv_path"):
            errors.append(f"targets.{idx}.csv_path: required when data_source=csv")
        fallbacks = target.get("fallback_sources", [])
        if not isinstance(fallbacks, list):
            errors.append(f"targets.{idx}.fallback_sources: must be a list")
        for fallback in fallbacks:
            if fallback not in {"csv", "yahoo", "eastmoney", "akshare"}:
                errors.append(
                    f"targets.{idx}.fallback_sources: unsupported source {fallback}"
                )
    risk = raw.get("risk", {})
    thresholds = risk.get("thresholds", {})
    for name, threshold in thresholds.items():
        direction = threshold.get("direction")
        value = threshold.get("value")
        if direction not in {"higher_is_worse", "lower_is_worse"}:
            errors.append(f"risk.thresholds.{name}.direction: invalid direction")
        if not isinstance(value, (int, float)) or value <= 0:
            errors.append(f"risk.thresholds.{name}.value: must be > 0")
    retention = raw.get("data_store", {}).get("retention_days", 365)
    if not isinstance(retention, int) or retention < 180:
        errors.append("data_store.retention_days: must be integer >= 180")
    event_windows = raw.get("opportunity", {}).get("event_windows", [])
    for idx, window in enumerate(event_windows):
        date_str = window.get("date")
        try:
            datetime.fromisoformat(date_str).date()
        except Exception:
            errors.append(f"opportunity.event_windows.{idx}.date: invalid YYYY-MM-DD")
        for key in ("pre_days", "post_days"):
            value = window.get(key, 0)
            if not isinstance(value, int) or value < 0:
                errors.append(
                    f"opportunity.event_windows.{idx}.{key}: must be integer >= 0"
                )
    min_samples = raw.get("attribution", {}).get("min_attributable_samples", 5)
    if not isinstance(min_samples, int) or min_samples < 1:
        errors.append("attribution.min_attributable_samples: must be integer >= 1")
    prediction = raw.get("prediction", {})
    if prediction:
        min_interval = prediction.get("min_record_interval_hours", 24)
        if not isinstance(min_interval, int) or min_interval < 1:
            errors.append("prediction.min_record_interval_hours: must be integer >= 1")
    return errors


def _parse_skill_config(raw: dict[str, Any]) -> SkillConfig:
    data_store = DataStoreConfig(**raw["data_store"])
    targets = [TargetConfig(**item) for item in raw["targets"]]
    opportunity = OpportunityConfig(**raw["opportunity"])
    thresholds = {
        name: IndicatorThreshold(**value)
        for name, value in raw["risk"]["thresholds"].items()
    }
    risk = RiskConfig(
        thresholds=thresholds,
        risk_score_weights=raw["risk"]["risk_score_weights"],
        signal_thresholds=raw["risk"].get("signal_thresholds", {}),
    )
    channels = {
        name: ChannelConfig(**value) for name, value in raw["alerts"]["channels"].items()
    }
    retry = RetryConfig(**raw["alerts"].get("retry", {}))
    alerts = AlertConfig(channels=channels, retry=retry)
    labels = {name: LabelRule(**value) for name, value in raw["labels"].items()}
    return SkillConfig(
        data_store=data_store,
        targets=targets,
        opportunity=opportunity,
        risk=risk,
        alerts=alerts,
        labels=labels,
        attribution=raw.get("attribution", {"min_attributable_samples": 5}),
        research=raw.get("research", {}),
        prediction=raw.get("prediction", {"min_record_interval_hours": 24}),
    )
