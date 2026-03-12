from investment_risk_skill.config import validate_config_file


def test_default_config_validates() -> None:
    errors = validate_config_file("strategy_config.json")
    assert errors == []

