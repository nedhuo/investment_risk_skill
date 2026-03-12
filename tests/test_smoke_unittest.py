import tempfile
import unittest
from pathlib import Path

from investment_risk_skill.config import validate_config_file
from investment_risk_skill.skill_engine import SkillEngine


class SmokeTests(unittest.TestCase):
    def test_config_validation(self) -> None:
        self.assertEqual(validate_config_file("strategy_config.json"), [])

    def test_pipeline_manual(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_path = tmp_path / "test.db"
            report_dir = tmp_path / "reports"
            config_text = Path("strategy_config.json").read_text(encoding="utf-8")
            config_text = config_text.replace(
                '"data_source": "yahoo"', '"data_source": "csv"'
            )
            config_text = config_text.replace("data/investment_risk_alert.db", str(db_path))
            config_text = config_text.replace("reports", str(report_dir))
            config_path = tmp_path / "strategy_config.json"
            config_path.write_text(config_text, encoding="utf-8")
            engine = SkillEngine(str(config_path))
            result = engine.run("manual")
            self.assertTrue(result.success)
            self.assertIsNotNone(result.report_path)
            self.assertTrue(Path(result.report_path).exists())
            tidy = engine.run("tidy_weekly")
            self.assertTrue(tidy.success)


if __name__ == "__main__":
    unittest.main()
