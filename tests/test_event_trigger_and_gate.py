from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from investment_risk_skill.skill_engine import SkillEngine


class EventTriggerAndGateTests(unittest.TestCase):
    def test_manual_run_triggers_event_triggered_followup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "test.db"
            report_dir = tmp_path / "reports"
            raw = json.loads(Path("strategy_config.json").read_text(encoding="utf-8"))
            raw["targets"][0]["data_source"] = "csv"
            raw["targets"][0]["fallback_sources"] = []
            raw["data_store"]["db_path"] = str(db_path)
            raw["data_store"]["report_output_dir"] = str(report_dir)
            raw["opportunity"]["event_windows"] = [
                {
                    "name": "TEST_NOW",
                    "date": datetime.now(UTC).date().isoformat(),
                    "pre_days": 0,
                    "post_days": 0,
                    "asset_types": ["etf"],
                }
            ]
            config_path = tmp_path / "cfg.json"
            config_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            engine = SkillEngine(str(config_path))
            result = engine.run("manual")
            self.assertTrue(result.success)
            self.assertIn("event_triggered", result.message or "")

    def test_min_sample_gate_blocks_consistency_update(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "test.db"
            report_dir = tmp_path / "reports"
            raw = json.loads(Path("strategy_config.json").read_text(encoding="utf-8"))
            raw["targets"][0]["data_source"] = "csv"
            raw["targets"][0]["fallback_sources"] = []
            raw["data_store"]["db_path"] = str(db_path)
            raw["data_store"]["report_output_dir"] = str(report_dir)
            raw["opportunity"]["event_windows"] = []
            raw["attribution"]["min_attributable_samples"] = 5
            config_path = tmp_path / "cfg.json"
            config_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
            engine = SkillEngine(str(config_path))
            run_result = engine.run("manual")
            self.assertTrue(run_result.success)
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                UPDATE prediction_records
                SET expiry_date = '2000-01-01T00:00:00+00:00'
                WHERE status = 'pending'
                """
            )
            conn.commit()
            conn.close()
            verify_result = engine.run("verification")
            self.assertTrue(verify_result.success)
            conn = sqlite3.connect(db_path)
            row = conn.execute(
                """
                SELECT consistency_score, sample_count_attributable
                FROM signal_reliability
                WHERE signal_name = 'default_signal'
                """
            ).fetchone()
            conn.close()
            self.assertIsNotNone(row)
            consistency_score = float(row[0])
            attributable_samples = int(row[1])
            self.assertEqual(consistency_score, 1.0)
            self.assertLess(attributable_samples, 5)


if __name__ == "__main__":
    unittest.main()

