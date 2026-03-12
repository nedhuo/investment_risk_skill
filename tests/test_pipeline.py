from pathlib import Path

from investment_risk_skill.skill_engine import SkillEngine


def test_manual_pipeline_runs(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    report_dir = tmp_path / "reports"
    config_content = Path("strategy_config.json").read_text(encoding="utf-8")
    config_content = config_content.replace('"data_source": "yahoo"', '"data_source": "csv"')
    config_path = tmp_path / "strategy_config.json"
    config_path.write_text(
        config_content.replace("data/investment_risk_alert.db", str(db_path)).replace(
            "reports", str(report_dir)
        ),
        encoding="utf-8",
    )
    engine = SkillEngine(str(config_path))
    result = engine.run("manual")
    assert result.success is True
    assert result.report_path is not None
    assert Path(result.report_path).exists()
