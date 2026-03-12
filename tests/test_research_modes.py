from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from investment_risk_skill.skill_engine import SkillEngine


class ResearchModeTests(unittest.TestCase):
    def test_research_modes_generate_reports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            cfg = json.loads(Path("strategy_config.json").read_text(encoding="utf-8"))
            cfg["targets"][0]["data_source"] = "csv"
            cfg["targets"][0]["fallback_sources"] = []
            cfg["data_store"]["db_path"] = str(tmp_path / "test.db")
            cfg["data_store"]["report_output_dir"] = str(tmp_path / "reports")
            cfg["opportunity"]["event_windows"] = []
            cfg_path = tmp_path / "cfg.json"
            cfg_path.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
            engine = SkillEngine(str(cfg_path))
            for mode in ("research_batch", "research_sweep", "research_walk_forward"):
                result = engine.run(mode)
                self.assertTrue(result.success)
                self.assertIsNotNone(result.report_path)
                self.assertTrue(Path(result.report_path).exists())


if __name__ == "__main__":
    unittest.main()

