from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from investment_risk_skill.skill_engine import SkillEngine


class FlowFixTests(unittest.TestCase):
    def test_prediction_dedupe_and_execution_logs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = json.loads(Path("strategy_config.json").read_text(encoding="utf-8"))
            cfg["targets"][0]["data_source"] = "csv"
            cfg["targets"][0]["fallback_sources"] = []
            cfg["opportunity"]["event_windows"] = []
            cfg["data_store"]["db_path"] = str(tmp_path / "test.db")
            cfg["data_store"]["report_output_dir"] = str(tmp_path / "reports")
            cfg["prediction"]["min_record_interval_hours"] = 999
            cfg_path = tmp_path / "cfg.json"
            cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            engine = SkillEngine(str(cfg_path))
            r1 = engine.run("manual")
            r2 = engine.run("manual")
            self.assertTrue(r1.success)
            self.assertTrue(r2.success)
            conn = sqlite3.connect(cfg["data_store"]["db_path"])
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM prediction_records WHERE status='pending'")
            pending = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM execution_logs")
            log_count = cur.fetchone()[0]
            conn.close()
            # first run inserts 3 predictions, second run should be deduped by signature+interval
            self.assertEqual(pending, 3)
            self.assertGreater(log_count, 0)

    def test_report_contains_collection_meta_and_risk_active(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = json.loads(Path("strategy_config.json").read_text(encoding="utf-8"))
            cfg["targets"][0]["data_source"] = "csv"
            cfg["targets"][0]["fallback_sources"] = []
            cfg["opportunity"]["event_windows"] = [
                {
                    "name": "NOW_EVENT",
                    "date": datetime.now(UTC).date().isoformat(),
                    "pre_days": 0,
                    "post_days": 0,
                    "asset_types": ["etf"],
                }
            ]
            cfg["data_store"]["db_path"] = str(tmp_path / "test.db")
            cfg["data_store"]["report_output_dir"] = str(tmp_path / "reports")
            cfg_path = tmp_path / "cfg.json"
            cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            engine = SkillEngine(str(cfg_path))
            result = engine.run("manual")
            self.assertTrue(result.success)
            report_text = Path(result.report_path or "").read_text(encoding="utf-8")
            self.assertIn("Risk_Score_Active", report_text)
            self.assertIn("数据源: csv", report_text)


if __name__ == "__main__":
    unittest.main()

