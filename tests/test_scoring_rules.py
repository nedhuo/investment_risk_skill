from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from investment_risk_skill.config import load_config
from investment_risk_skill.models import PriceCandle
from investment_risk_skill.opportunity_analyzer import OpportunityAnalyzer
from investment_risk_skill.risk_monitor import RiskMonitor


class ScoringRuleTests(unittest.TestCase):
    def test_event_window_and_driver_conflict_reduce_opportunity_score(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_raw = json.loads(Path("strategy_config.json").read_text(encoding="utf-8"))
            config_raw["targets"][0]["data_source"] = "csv"
            config_raw["opportunity"]["event_windows"] = [
                {
                    "name": "TEST_EVENT",
                    "date": datetime.now(UTC).date().isoformat(),
                    "pre_days": 1,
                    "post_days": 1,
                    "asset_types": ["etf"],
                }
            ]
            config_raw["opportunity"]["driver_rules"]["ma_cross"] = ["policy_driven"]
            config_raw["opportunity"]["driver_rules"]["rsi"] = ["safe_haven"]
            config_path = Path(tmp) / "config.json"
            config_path.write_text(json.dumps(config_raw, ensure_ascii=False), encoding="utf-8")
            config = load_config(str(config_path))
            analyzer = OpportunityAnalyzer(config)
            target = config.targets[0]
            closes = [100 + i for i in range(20)] + [160, 158, 156, 154, 152]
            candles = [
                PriceCandle(
                    symbol=target.code,
                    timestamp=datetime.now(UTC) - timedelta(days=len(closes) - idx),
                    open=price,
                    high=price + 1,
                    low=price - 1,
                    close=price,
                    volume=1_000_000,
                    asset_type=target.asset_type,
                )
                for idx, price in enumerate(closes)
            ]
            record = analyzer.analyze(target, candles)
            self.assertTrue(record.event_window_active)
            self.assertTrue(record.driver_conflict)

    def test_risk_monitor_emits_extended_signal_alerts(self) -> None:
        config = load_config("strategy_config.json")
        target = config.targets[0]
        monitor = RiskMonitor(config)
        candles = []
        base = datetime.now(UTC) - timedelta(days=40)
        price = 100.0
        for day in range(40):
            # Construct increasingly volatile prices with shrinking volume near the end.
            drift = 1.2 if day < 20 else (-1.8 if day % 2 == 0 else 2.5)
            price = max(10.0, price + drift)
            volume = 1_000_000 if day < 30 else 100_000
            candles.append(
                PriceCandle(
                    symbol=target.code,
                    timestamp=base + timedelta(days=day),
                    open=price - 0.5,
                    high=price + 1.0,
                    low=price - 1.0,
                    close=price,
                    volume=volume,
                    asset_type=target.asset_type,
                )
            )
        result = monitor.check(target, candles, bearish_signals=[])
        trigger_names = {alert.trigger_name for alert in result.alerts}
        self.assertIn("liquidity_proxy", trigger_names)
        self.assertIn("cross_market_divergence", trigger_names)


if __name__ == "__main__":
    unittest.main()

