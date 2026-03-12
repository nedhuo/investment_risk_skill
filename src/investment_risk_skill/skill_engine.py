from __future__ import annotations

import argparse
import itertools
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from .alert_dispatcher import AlertDispatcher
from .attribution_engine import AttributionEngine
from .config import SkillConfig, load_config, validate_config_file
from .data_collector import DataCollector
from .data_store import DataStore
from .models import (
    PipelineResult,
    VALID_EXECUTION_MODES,
)
from .opportunity_analyzer import OpportunityAnalyzer
from .report_generator import ReportGenerator
from .risk_monitor import RiskMonitor


class SkillEngine:
    def __init__(self, config_path: str = "strategy_config.json"):
        self.config_path = config_path
        self.config: SkillConfig = load_config(config_path)
        self.data_store = DataStore(
            db_path=self.config.data_store.db_path,
            report_output_dir=self.config.data_store.report_output_dir,
            retention_days=self.config.data_store.retention_days,
        )
        self.collector = DataCollector(self.config)
        self.opportunity_analyzer = OpportunityAnalyzer(self.config)
        self.risk_monitor = RiskMonitor(self.config)
        self.alert_dispatcher = AlertDispatcher(self.config)
        self.report_generator = ReportGenerator(self.config.data_store.report_output_dir)
        self.attribution_engine = AttributionEngine()
        self._pending_event_trigger_ids: set[str] = set()

    @staticmethod
    def check_python_version() -> None:
        if sys.version_info < (3, 10):
            raise SystemExit("Python 3.10+ is required.")

    def validate_config(self) -> list[str]:
        return validate_config_file(self.config_path)

    def run(self, mode: str = "manual") -> PipelineResult:
        if mode not in VALID_EXECUTION_MODES:
            raise ValueError(f"Unsupported mode: {mode}")
        if mode in {"manual", "external_schedule", "event_triggered"}:
            primary = self._run_pipeline(mode)
            if mode in {"manual", "external_schedule"} and primary.success:
                follow_up = self._run_pending_event_trigger_if_needed(parent_mode=mode)
                if follow_up:
                    if not follow_up.success:
                        primary.success = False
                    primary.message = (
                        f"{primary.message}; event_triggered={follow_up.success} "
                        f"({follow_up.message})"
                    )
            return primary
        if mode == "maintenance":
            return self._run_maintenance(mode)
        if mode == "verification":
            return self._run_verification(mode)
        if mode in {"tidy_weekly", "tidy_monthly", "tidy_quarterly"}:
            return self._run_tidy(mode)
        if mode in {"research_batch", "research_sweep", "research_walk_forward"}:
            return self._run_research(mode)
        return self._run_placeholder(mode)

    def _run_pipeline(self, mode: str) -> PipelineResult:
        started_at = datetime.now(UTC)
        opportunities = []
        all_alerts = []
        merged_risk_scores: dict[str, float] = {}
        merged_risk_scores_active: dict[str, float] = {}
        event_trigger_info = "none"
        stage = "data_collection"
        try:
            self.data_store.log_execution(mode, "start", "pipeline started")
            collected = self.collector.collect()
            self.data_store.log_execution(
                mode,
                "data_collection",
                json.dumps(self.collector.last_collection_meta, ensure_ascii=False),
            )
            for symbol, candles in collected.items():
                self.data_store.save_prices(candles)
            stage = "opportunity_analysis"
            target_map = {target.code: target for target in self.config.targets}
            for symbol, candles in collected.items():
                target = target_map[symbol]
                opportunity = self.opportunity_analyzer.analyze(target, candles)
                bearish = [s for s in opportunity.signals if s.direction == "bearish"]
                stage = "risk_monitoring"
                risk_result = self.risk_monitor.check(target, candles, bearish)
                risk_score = risk_result.risk_scores.get(symbol, 0.0)
                opportunity.label = self._determine_label(
                    opportunity.opportunity_score, risk_score
                )
                opportunities.append(opportunity)
                merged_risk_scores.update(risk_result.risk_scores)
                merged_risk_scores_active.update(risk_result.risk_scores_active)
                all_alerts.extend(risk_result.alerts)
                if mode != "event_triggered" and opportunity.event_window_names:
                    for event_name in opportunity.event_window_names:
                        self._pending_event_trigger_ids.add(event_name)
                # Record a prediction batch per target using latest close as base.
                if candles:
                    signature = self._prediction_signature(opportunity.signals)
                    interval_hours = int(
                        self.config.prediction.get("min_record_interval_hours", 24)
                    )
                    if self.data_store.should_record_prediction(
                        symbol=symbol,
                        signal_signature=signature,
                        min_interval_hours=interval_hours,
                    ):
                        self.data_store.save_prediction_batch(
                            symbol, candles[-1].close, signal_signature=signature
                        )
                    else:
                        self.data_store.log_execution(
                            mode,
                            "prediction",
                            f"skip duplicated prediction for {symbol} signature={signature}",
                        )
            stage = "alert_dispatch"
            dispatch_errors = self.alert_dispatcher.dispatch(all_alerts)
            self.data_store.save_alerts(all_alerts)
            self.data_store.save_dispatch_failures(dispatch_errors, all_alerts)
            stage = "report_generation"
            if mode == "event_triggered":
                event_trigger_info = "follow_up_execution"
            elif self._pending_event_trigger_ids:
                event_trigger_info = f"pending:{','.join(sorted(self._pending_event_trigger_ids))}"
            report_path = self.report_generator.generate(
                opportunities=opportunities,
                risk_scores=merged_risk_scores,
                risk_scores_active=merged_risk_scores_active,
                alerts=all_alerts,
                collection_meta=self.collector.last_collection_meta,
                event_trigger_info=event_trigger_info,
            )
            self.data_store.save_report_metadata(
                report_path=report_path,
                target_codes=[target.code for target in self.config.targets],
            )
            self.data_store.log_execution(mode, "finish", "pipeline finished successfully")
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=True,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                report_path=report_path,
                message="Pipeline finished successfully",
            )
        except Exception as exc:
            self.data_store.log_execution(mode, "error", f"{stage}: {exc}")
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=False,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                error_stage=stage,
                message=str(exc),
            )

    def _run_pending_event_trigger_if_needed(self, parent_mode: str) -> PipelineResult | None:
        if not self._pending_event_trigger_ids:
            return None
        # Consume pending requests to avoid duplicate triggers before run.
        event_ids = sorted(self._pending_event_trigger_ids)
        self._pending_event_trigger_ids.clear()
        self.data_store.log_execution(
            parent_mode,
            "event_trigger_schedule",
            f"queued events={','.join(event_ids)}",
        )
        result = self._run_pipeline("event_triggered")
        suffix = f"events={','.join(event_ids)}"
        if result.message:
            result.message = f"{result.message}; {suffix}"
        else:
            result.message = suffix
        return result

    def _prediction_signature(self, signals) -> str:
        normalized = []
        for signal in signals:
            normalized.append(
                (
                    signal.signal_type,
                    signal.direction,
                    round(signal.strength, 2),
                    round(signal.weight, 2),
                )
            )
        normalized.sort()
        return json.dumps(normalized, ensure_ascii=False)

    def _run_research(self, mode: str) -> PipelineResult:
        started_at = datetime.now(UTC)
        try:
            self.data_store.log_execution(mode, "start", "research started")
            if mode == "research_batch":
                payload = self._research_batch()
            elif mode == "research_sweep":
                payload = self._research_sweep()
            else:
                payload = self._research_walk_forward()
            report_path = self._write_research_report(mode, payload)
            self.data_store.log_execution(
                mode, "finish", f"research finished rows={len(payload)}"
            )
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=True,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                report_path=report_path,
                message=f"Research finished: {mode}",
            )
        except Exception as exc:
            self.data_store.log_execution(mode, "error", str(exc))
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=False,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                error_stage=mode,
                message=str(exc),
            )

    def _research_batch(self) -> list[dict]:
        collected = self.collector.collect()
        rows: list[dict] = []
        target_map = {target.code: target for target in self.config.targets}
        for symbol, candles in collected.items():
            target = target_map[symbol]
            opportunity = self.opportunity_analyzer.analyze(target, candles)
            bearish = [s for s in opportunity.signals if s.direction == "bearish"]
            risk_result = self.risk_monitor.check(target, candles, bearish)
            rows.append(
                {
                    "symbol": symbol,
                    "opportunity_score": opportunity.opportunity_score,
                    "risk_score": risk_result.risk_scores.get(symbol, 0.0),
                    "alerts": len(risk_result.alerts),
                }
            )
        return rows

    def _research_sweep(self) -> list[dict]:
        sweep_cfg = self.config.research.get("sweep", {})
        params = sweep_cfg.get(
            "indicator_params",
            {
                "ma_fast_window": [5, 8, 10],
                "ma_slow_window": [20, 30],
                "rsi_oversold": [30, 35],
                "rsi_overbought": [65, 70],
            },
        )
        keys = sorted(params.keys())
        grids = [params[key] for key in keys]
        collected = self.collector.collect()
        target_map = {target.code: target for target in self.config.targets}
        results: list[dict] = []
        original_params = dict(self.config.opportunity.indicator_params)
        for combo in itertools.product(*grids):
            param_set = dict(zip(keys, combo))
            self.config.opportunity.indicator_params = {
                **original_params,
                **param_set,
            }
            analyzer = OpportunityAnalyzer(self.config)
            risk_monitor = RiskMonitor(self.config)
            opp_scores = []
            risk_scores = []
            for symbol, candles in collected.items():
                target = target_map[symbol]
                opportunity = analyzer.analyze(target, candles)
                bearish = [s for s in opportunity.signals if s.direction == "bearish"]
                risk_result = risk_monitor.check(target, candles, bearish)
                opp_scores.append(opportunity.opportunity_score)
                risk_scores.append(risk_result.risk_scores.get(symbol, 0.0))
            avg_opp = sum(opp_scores) / max(len(opp_scores), 1)
            avg_risk = sum(risk_scores) / max(len(risk_scores), 1)
            score = avg_opp - avg_risk
            results.append(
                {
                    "params": param_set,
                    "avg_opportunity": avg_opp,
                    "avg_risk": avg_risk,
                    "research_score": score,
                }
            )
        self.config.opportunity.indicator_params = original_params
        results.sort(key=lambda item: item["research_score"], reverse=True)
        return results[:10]

    def _research_walk_forward(self) -> list[dict]:
        wf = self.config.research.get("walk_forward", {})
        train_bars = int(wf.get("train_bars", 40))
        test_bars = int(wf.get("test_bars", 15))
        step = int(wf.get("step", 10))
        collected = self.collector.collect()
        target_map = {target.code: target for target in self.config.targets}
        rows: list[dict] = []
        for symbol, candles in collected.items():
            target = target_map[symbol]
            if len(candles) < train_bars + test_bars:
                continue
            fold = 0
            start = 0
            while start + train_bars + test_bars <= len(candles):
                train = candles[start : start + train_bars]
                test = candles[start + train_bars : start + train_bars + test_bars]
                fold += 1
                # Use training slice only for parameterized indicator warm-up and evaluate at test end.
                evaluation_slice = train + test
                opportunity = self.opportunity_analyzer.analyze(target, evaluation_slice)
                bearish = [s for s in opportunity.signals if s.direction == "bearish"]
                risk_result = self.risk_monitor.check(target, evaluation_slice, bearish)
                rows.append(
                    {
                        "symbol": symbol,
                        "fold": fold,
                        "train_end": train[-1].timestamp.isoformat(),
                        "test_end": test[-1].timestamp.isoformat(),
                        "opportunity_score": opportunity.opportunity_score,
                        "risk_score": risk_result.risk_scores.get(symbol, 0.0),
                    }
                )
                start += step
        return rows

    def _write_research_report(self, mode: str, payload: list[dict]) -> str:
        now = datetime.now(UTC)
        stamp = now.strftime("%Y%m%d-%H%M%S")
        output_dir = Path(self.config.data_store.report_output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        report_path = output_dir / f"{mode}-{stamp}.md"
        lines = [
            f"# {mode} Results",
            "",
            f"- generated_at: {now.isoformat()}",
            f"- rows: {len(payload)}",
            "",
            "## Data",
            "",
        ]
        for row in payload:
            lines.append(f"- {row}")
        lines.append("")
        report_path.write_text("\n".join(lines), encoding="utf-8")
        return str(report_path)

    def _run_verification(self, mode: str) -> PipelineResult:
        started_at = datetime.now(UTC)
        try:
            self.data_store.log_execution(mode, "start", "verification started")
            due_records = self.data_store.load_due_predictions()
            verified_count = 0
            for row in due_records:
                symbol = row["target_code"]
                latest_close = self.data_store.get_latest_close(symbol)
                if latest_close is None:
                    continue
                base_price = float(row["base_price"] or latest_close)
                target_low = float(row["target_price_low"] or base_price)
                target_high = float(row["target_price_high"] or base_price)
                direction = row["direction"] or "bullish"
                if direction == "bullish":
                    direction_correct = latest_close >= base_price
                else:
                    direction_correct = latest_close <= base_price
                target_hit = target_low <= latest_close <= target_high
                reliability = self.data_store.get_signal_reliability_stats()
                historical_consistency = float(reliability["consistency_score"])
                attribution = self.attribution_engine.analyze(
                    base_price=base_price,
                    actual_close=latest_close,
                    predicted_direction=direction,
                    direction_correct=direction_correct,
                    target_hit=target_hit,
                    historical_consistency=historical_consistency,
                )
                min_samples = int(
                    self.config.attribution.get("min_attributable_samples", 5)
                )
                current_attr_samples = int(reliability["sample_count_attributable"])
                projected_attr_samples = current_attr_samples + (
                    1 if attribution.attributability == "attributable" else 0
                )
                apply_learning = projected_attr_samples >= min_samples
                if not apply_learning:
                    attribution.attribution_json["assumption_layer"][
                        "min_sample_gate_active"
                    ] = True
                    attribution.attribution_json["assumption_layer"][
                        "required_min_attributable_samples"
                    ] = min_samples
                    attribution.attribution_json["assumption_layer"][
                        "projected_attributable_samples"
                    ] = projected_attr_samples
                    attribution.consistency_score = historical_consistency
                reliability_weight = (
                    (1.0 if direction_correct else 0.9)
                    if apply_learning
                    else float(reliability["reliability_weight"])
                )
                self.data_store.mark_prediction_verified(
                    prediction_id=row["prediction_id"],
                    actual_close=latest_close,
                    direction_correct=direction_correct,
                    target_hit=target_hit,
                    attribution_json=attribution.attribution_json,
                    attributability=attribution.attributability,
                    consistency_score=attribution.consistency_score,
                    reliability_weight=reliability_weight,
                    apply_consistency_update=apply_learning,
                )
                verified_count += 1
            self.data_store.log_execution(
                mode, "finish", f"verification finished verified={verified_count}"
            )
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=True,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                message=f"Verification completed: verified={verified_count}",
            )
        except Exception as exc:
            self.data_store.log_execution(mode, "error", str(exc))
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=False,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                error_stage="verification",
                message=str(exc),
            )

    def _run_tidy(self, mode: str) -> PipelineResult:
        started_at = datetime.now(UTC)
        try:
            self.data_store.log_execution(mode, "start", "tidy started")
            summary = self.data_store.save_experience_summary(mode.replace("tidy_", ""))
            self.data_store.log_execution(mode, "finish", f"tidy finished {summary}")
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=True,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                message=f"Tidy completed: {summary}",
            )
        except Exception as exc:
            self.data_store.log_execution(mode, "error", str(exc))
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=False,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                error_stage=mode,
                message=str(exc),
            )

    def _run_maintenance(self, mode: str) -> PipelineResult:
        started_at = datetime.now(UTC)
        try:
            self.data_store.log_execution(mode, "start", "maintenance started")
            summary = self.data_store.cleanup_old_data()
            self.data_store.log_execution(mode, "finish", f"maintenance finished {summary}")
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=True,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                message=f"Maintenance completed: {summary}",
            )
        except Exception as exc:
            self.data_store.log_execution(mode, "error", str(exc))
            ended_at = datetime.now(UTC)
            return PipelineResult(
                success=False,
                mode=mode,
                started_at=started_at,
                ended_at=ended_at,
                error_stage="maintenance",
                message=str(exc),
            )

    def _run_placeholder(self, mode: str) -> PipelineResult:
        started_at = datetime.now(UTC)
        ended_at = datetime.now(UTC)
        return PipelineResult(
            success=True,
            mode=mode,
            started_at=started_at,
            ended_at=ended_at,
            message=f"{mode} mode is scaffolded and ready for deeper implementation",
        )

    def _determine_label(self, opp_score: float, risk_score: float) -> str:
        if opp_score >= 70 and risk_score <= 30:
            return "positive"
        if opp_score >= 50 and risk_score <= 50:
            return "watchlist"
        if opp_score >= 50 and risk_score > 50:
            return "speculative"
        if opp_score < 50 and risk_score > 50:
            return "avoid"
        return "neutral"


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Investment risk alert skill")
    parser.add_argument(
        "--config", default="strategy_config.json", help="Path to strategy config JSON"
    )
    parser.add_argument(
        "--mode",
        default="manual",
        choices=sorted(VALID_EXECUTION_MODES),
        help="Execution mode",
    )
    return parser
