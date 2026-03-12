from __future__ import annotations

import math
from statistics import mean, pstdev

from .config import SkillConfig, TargetConfig
from .models import PriceCandle, RiskAlert, RiskCheckResult, StrategySignal


class RiskMonitor:
    def __init__(self, config: SkillConfig):
        self.config = config

    def check(
        self,
        target: TargetConfig,
        candles: list[PriceCandle],
        bearish_signals: list[StrategySignal],
    ) -> RiskCheckResult:
        returns = _returns_from_candles(candles)
        alerts: list[RiskAlert] = []
        contributions: dict[str, float] = {}
        if returns:
            self._process_threshold_metrics(target, candles, returns, contributions, alerts)
            self._process_signal_risks(target, candles, returns, contributions, alerts)
        bearish_contribution = min(
            sum(s.strength * s.weight for s in bearish_signals), 1.0
        )
        if bearish_contribution > 0:
            contributions["bearish_signal_weight"] = bearish_contribution
            alerts.append(
                RiskAlert(
                    symbol=target.code,
                    trigger_name="bearish_signal",
                    current_value=bearish_contribution,
                    threshold=None,
                    level=_level_from_contribution(bearish_contribution),
                    risk_type="price",
                )
            )
        score_all, score_active = self._risk_score(target.asset_type, contributions)
        return RiskCheckResult(
            alerts=alerts,
            risk_scores={target.code: score_all},
            risk_scores_active={target.code: score_active},
        )

    def _process_threshold_metrics(
        self,
        target: TargetConfig,
        candles: list[PriceCandle],
        returns: list[float],
        contributions: dict[str, float],
        alerts: list[RiskAlert],
    ) -> None:
        volatility = pstdev(returns) * math.sqrt(252)
        drawdown = _max_drawdown(candles)
        sharpe = _sharpe(returns)
        var_95 = _var_95(returns)
        tracking_error = _tracking_error_proxy(returns)
        metrics = {
            "volatility": volatility,
            "max_drawdown": drawdown,
            "sharpe": sharpe,
            "var_95": var_95,
            "tracking_error": tracking_error,
        }
        for name, value in metrics.items():
            threshold_cfg = self.config.risk.thresholds.get(name)
            if not threshold_cfg:
                continue
            contribution = _threshold_contribution(
                value, threshold_cfg.value, threshold_cfg.direction
            )
            if contribution > 0:
                alerts.append(
                    RiskAlert(
                        symbol=target.code,
                        trigger_name=name,
                        current_value=value,
                        threshold=threshold_cfg.value,
                        level=_level_from_contribution(contribution),
                        risk_type="price",
                    )
                )
            contributions[name] = contribution

    def _process_signal_risks(
        self,
        target: TargetConfig,
        candles: list[PriceCandle],
        returns: list[float],
        contributions: dict[str, float],
        alerts: list[RiskAlert],
    ) -> None:
        thresholds = self.config.risk.signal_thresholds
        if target.asset_type == "etf":
            premium = _premium_discount_proxy(candles)
            premium_threshold = thresholds.get("etf_premium_discount", 0.02)
            contribution = _signal_contribution(premium, premium_threshold)
            contributions["etf_premium_discount"] = contribution
            if contribution > 0:
                alerts.append(
                    RiskAlert(
                        symbol=target.code,
                        trigger_name="etf_premium_discount",
                        current_value=premium,
                        threshold=premium_threshold,
                        level=_level_from_contribution(contribution),
                        risk_type="product",
                    )
                )
        if target.asset_type in {"fund", "etf"}:
            shrink = _fund_size_shrink_proxy(candles)
            shrink_threshold = thresholds.get("fund_size_shrink", 0.15)
            contribution = _signal_contribution(shrink, shrink_threshold)
            contributions["fund_size_shrink"] = contribution
            if contribution > 0:
                alerts.append(
                    RiskAlert(
                        symbol=target.code,
                        trigger_name="fund_size_shrink",
                        current_value=shrink,
                        threshold=shrink_threshold,
                        level=_level_from_contribution(contribution),
                        risk_type="product",
                    )
                )
        liquidity = _liquidity_proxy(candles, returns)
        liquidity_threshold = thresholds.get("liquidity_proxy", 0.35)
        liquidity_contribution = _signal_contribution(liquidity, liquidity_threshold)
        contributions["liquidity_proxy"] = liquidity_contribution
        if liquidity_contribution > 0:
            alerts.append(
                RiskAlert(
                    symbol=target.code,
                    trigger_name="liquidity_proxy",
                    current_value=liquidity,
                    threshold=liquidity_threshold,
                    level=_level_from_contribution(liquidity_contribution),
                    risk_type="liquidity",
                )
            )
        divergence = _divergence_proxy(candles)
        divergence_threshold = thresholds.get("cross_market_divergence", 1.5)
        divergence_contribution = min(divergence / max(divergence_threshold * 2, 1e-6), 1.0)
        contributions["cross_market_divergence"] = divergence_contribution
        if divergence_contribution > 0:
            alerts.append(
                RiskAlert(
                    symbol=target.code,
                    trigger_name="cross_market_divergence",
                    current_value=divergence,
                    threshold=divergence_threshold,
                    level=_level_from_contribution(divergence_contribution),
                    risk_type="price",
                )
            )

    def _risk_score(self, asset_type: str, contributions: dict[str, float]) -> tuple[float, float]:
        weights = self.config.risk.risk_score_weights
        applicable = _applicable_risk_keys(asset_type)
        weighted = 0.0
        max_weight = 0.0
        active_weighted = 0.0
        active_weight_total = 0.0
        for key in applicable:
            weight = weights.get(key, 0.0)
            max_weight += weight
            contribution = contributions.get(key, 0.0)
            weighted += contribution * weight
            if contribution > 0:
                active_weighted += contribution * weight
                active_weight_total += weight
        if max_weight <= 0:
            return (0.0, 0.0)
        score_all = max(0.0, min((weighted / max_weight) * 100, 100.0))
        if active_weight_total <= 0:
            return (score_all, 0.0)
        score_active = max(0.0, min((active_weighted / active_weight_total) * 100, 100.0))
        return (score_all, score_active)


def _applicable_risk_keys(asset_type: str) -> set[str]:
    base = {
        "volatility",
        "max_drawdown",
        "sharpe",
        "var_95",
        "tracking_error",
        "liquidity_proxy",
        "cross_market_divergence",
        "bearish_signal_weight",
    }
    if asset_type == "etf":
        base.add("etf_premium_discount")
        base.add("fund_size_shrink")
    if asset_type == "fund":
        base.add("fund_size_shrink")
    return base


def _returns_from_candles(candles: list[PriceCandle]) -> list[float]:
    closes = [c.close for c in candles]
    if len(closes) < 2:
        return []
    result: list[float] = []
    for idx in range(1, len(closes)):
        prev = closes[idx - 1]
        current = closes[idx]
        if prev == 0:
            continue
        result.append((current - prev) / prev)
    return result


def _max_drawdown(candles: list[PriceCandle]) -> float:
    peak = 0.0
    max_dd = 0.0
    for candle in candles:
        price = candle.close
        peak = max(peak, price)
        if peak > 0:
            dd = (peak - price) / peak
            max_dd = max(max_dd, dd)
    return max_dd


def _sharpe(returns: list[float]) -> float:
    if not returns:
        return 0.0
    std = pstdev(returns)
    if std == 0:
        return 0.0
    return (mean(returns) / std) * math.sqrt(252)


def _var_95(returns: list[float]) -> float:
    if not returns:
        return 0.0
    sorted_returns = sorted(returns)
    index = max(int(len(sorted_returns) * 0.05) - 1, 0)
    return abs(sorted_returns[index])


def _tracking_error_proxy(returns: list[float]) -> float:
    if len(returns) < 2:
        return 0.0
    benchmark = mean(returns)
    diff = [(item - benchmark) for item in returns]
    return pstdev(diff) * math.sqrt(252)


def _premium_discount_proxy(candles: list[PriceCandle]) -> float:
    closes = [c.close for c in candles]
    if len(closes) < 20:
        return 0.0
    anchor = mean(closes[-20:])
    return abs(closes[-1] - anchor) / max(anchor, 1e-6)


def _fund_size_shrink_proxy(candles: list[PriceCandle]) -> float:
    if len(candles) < 2:
        return 0.0
    prev_vol = candles[-2].volume
    cur_vol = candles[-1].volume
    if prev_vol <= 0:
        return 0.0
    drop = (prev_vol - cur_vol) / prev_vol
    return max(drop, 0.0)


def _liquidity_proxy(candles: list[PriceCandle], returns: list[float]) -> float:
    if len(candles) < 21 or len(returns) < 20:
        return 0.0
    recent_vol = mean([c.volume for c in candles[-5:]])
    baseline_vol = mean([c.volume for c in candles[-20:-5]])
    vol_shrink = 0.0
    if baseline_vol > 0:
        vol_shrink = max((baseline_vol - recent_vol) / baseline_vol, 0.0)
    recent_std = pstdev(returns[-5:])
    baseline_std = pstdev(returns[-20:-5]) if len(returns) >= 20 else 0.0
    vol_expand = 0.0
    if baseline_std > 0:
        vol_expand = max((recent_std - baseline_std) / baseline_std, 0.0)
    return max(vol_shrink, vol_expand)


def _divergence_proxy(candles: list[PriceCandle]) -> float:
    closes = [c.close for c in candles]
    if len(closes) < 30:
        return 0.0
    short_return = (closes[-1] - closes[-6]) / max(closes[-6], 1e-6)
    long_return = (closes[-1] - closes[-21]) / max(closes[-21], 1e-6)
    residuals = []
    for idx in range(21, len(closes)):
        short = (closes[idx] - closes[idx - 5]) / max(closes[idx - 5], 1e-6)
        long_ = (closes[idx] - closes[idx - 20]) / max(closes[idx - 20], 1e-6)
        residuals.append(short - long_)
    if not residuals:
        return 0.0
    resid_std = pstdev(residuals)
    if resid_std == 0:
        return 0.0
    current_resid = short_return - long_return
    return abs(current_resid / resid_std)


def _threshold_contribution(value: float, threshold: float, direction: str) -> float:
    if threshold <= 0:
        return 0.0
    if direction == "higher_is_worse":
        excess = (value - threshold) / threshold
    else:
        excess = (threshold - value) / threshold
    if excess <= 0:
        return 0.0
    return min(excess, 1.0)


def _signal_contribution(value: float, threshold: float) -> float:
    if threshold <= 0:
        return 0.0
    excess = (value - threshold) / threshold
    if excess <= 0:
        return 0.0
    return min(excess, 1.0)


def _level_from_contribution(contribution: float) -> str:
    if contribution <= 0.25:
        return "low"
    if contribution <= 0.5:
        return "medium"
    if contribution <= 0.75:
        return "high"
    return "critical"
