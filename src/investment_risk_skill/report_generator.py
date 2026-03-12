from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from .models import OpportunityRecord, RiskAlert


class ReportGenerator:
    def __init__(self, output_dir: str):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate(
        self,
        opportunities: list[OpportunityRecord],
        risk_scores: dict[str, float],
        risk_scores_active: dict[str, float],
        alerts: list[RiskAlert],
        collection_meta: dict[str, dict] | None = None,
        event_trigger_info: str | None = None,
    ) -> str:
        now = datetime.now(UTC)
        stamp = now.strftime("%Y%m%d-%H%M%S-%f")
        path = self.output_dir / f"report-{stamp}.md"
        alert_map: dict[str, list[RiskAlert]] = {}
        for alert in alerts:
            alert_map.setdefault(alert.symbol, []).append(alert)
        lines: list[str] = [
            "# 投资机会与风险预警报告",
            "",
            f"- 生成时间: {now.isoformat()}Z",
            f"- 快照版本: {stamp}-001",
            "",
            "## 摘要",
            "",
            f"- 标的数量: {len(opportunities)}",
            f"- 预警数量: {len(alerts)}",
            f"- 事件触发补跑: {event_trigger_info or 'none'}",
            "",
            "## 分标的分析",
            "",
        ]
        for opportunity in opportunities:
            symbol = opportunity.symbol
            lines.append(f"### {symbol} - {opportunity.target_name}")
            lines.append(f"- Opportunity_Score: {opportunity.opportunity_score:.2f}")
            lines.append(f"- Risk_Score: {risk_scores.get(symbol, 0.0):.2f}")
            lines.append(
                f"- Risk_Score_Active: {risk_scores_active.get(symbol, 0.0):.2f}"
            )
            lines.append(f"- Label: {opportunity.label}")
            if collection_meta and symbol in collection_meta:
                meta = collection_meta[symbol]
                lines.append(f"- 数据源: {meta.get('source_used')}")
                lines.append(f"- 数据行数: {meta.get('rows')}")
                lines.append(f"- 最新时间戳: {meta.get('latest_timestamp')}")
                if meta.get("errors"):
                    lines.append(f"- 数据源回退错误: {meta.get('errors')}")
            triggers = ", ".join(opportunity.triggered_conditions) or "None"
            lines.append(f"- 机会触发条件: {triggers}")
            if alert_map.get(symbol):
                lines.append("- 风险预警:")
                for alert in alert_map[symbol]:
                    lines.append(
                        f"  - {alert.trigger_name}: value={alert.current_value:.4f}, "
                        f"threshold={alert.threshold}, level={alert.level}"
                    )
            else:
                lines.append("- 风险预警: None")
            lines.append("")
        lines.extend(
            [
                "## 建议操作",
                "",
                "- 机会分高且风险分低的标的可进入重点观察名单。",
                "- 出现 critical 风险预警的标的应优先复核仓位和止损策略。",
                "",
            ]
        )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)
