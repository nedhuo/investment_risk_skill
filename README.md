# investment_risk_skill

`investment_risk_skill` 是一个面向投资研究与风险预警的快照式分析 Skill。  
它不是高频交易系统，也不是常驻盯盘服务，而是“单次触发、完成全流程、输出结果”的分析引擎。

## 1. 功能概览

- 多源数据采集（`Yahoo / Eastmoney / AkShare / CSV`）+ 自动回退
- 机会识别与机会评分（`Opportunity_Score`）
- 风险监控与风险评分（`Risk_Score` + `Risk_Score_Active`）
- 预警分发（控制台、日志、Webhook、Telegram、企业微信）
- 预测记录、到期验证、三层归因、经验沉淀
- 事件窗口触发后自动顺序补跑 `event_triggered`
- 研究模式：`research_batch / research_sweep / research_walk_forward`

## 2. 项目结构

```text
.
├── src/
│   └── investment_risk_skill/
│       ├── main.py
│       ├── skill_engine.py
│       ├── data_collector.py
│       ├── opportunity_analyzer.py
│       ├── risk_monitor.py
│       ├── alert_dispatcher.py
│       ├── report_generator.py
│       ├── attribution_engine.py
│       ├── data_store.py
│       └── strategies/
│           ├── base.py
│           ├── registry.py
│           ├── ma_crossover.py
│           ├── rsi.py
│           ├── valuation.py
│           └── nav_deviation.py
├── tests/
├── docs/
├── strategy_config.json
├── pyproject.toml
└── requirements.txt
```

## 3. 安装与运行

### 3.1 环境要求

- Python `>= 3.10`

### 3.2 本地运行

```bash
PYTHONPATH=src python3 -m investment_risk_skill.main --mode manual --config strategy_config.json
```

## 4. 执行模式

| 模式 | 说明 |
| --- | --- |
| `manual` | 手动执行完整流水线 |
| `external_schedule` | 外部调度执行完整流水线 |
| `event_triggered` | 事件触发后的补跑流水线 |
| `verification` | 验证到期预测并写入归因 |
| `maintenance` | 清理过期数据与报告元数据 |
| `tidy_weekly` | 周度整理 |
| `tidy_monthly` | 月度整理 |
| `tidy_quarterly` | 季度整理 |
| `research_batch` | 当前参数下的研究快照 |
| `research_sweep` | 参数网格扫描 |
| `research_walk_forward` | 滚动窗口 walk-forward 研究 |

示例：

```bash
PYTHONPATH=src python3 -m investment_risk_skill.main --mode verification --config strategy_config.json
PYTHONPATH=src python3 -m investment_risk_skill.main --mode maintenance --config strategy_config.json
PYTHONPATH=src python3 -m investment_risk_skill.main --mode research_sweep --config strategy_config.json
```

## 5. 核心配置说明（`strategy_config.json`）

- `targets`：标的列表、资产类型、数据源与 fallback
- `opportunity.strategy_weights`：策略权重
- `opportunity.indicator_params`：策略指标参数（支持研究模式扫描）
- `opportunity.event_windows`：事件窗口与触发范围
- `risk.thresholds`：阈值型风险指标
- `risk.signal_thresholds`：产品/流动性/背离信号阈值
- `risk.risk_score_weights`：风险评分权重
- `alerts.channels`：通知渠道配置
- `attribution.min_attributable_samples`：归因学习最小样本门槛
- `prediction.min_record_interval_hours`：预测去重最小间隔小时数
- `research`：批量/扫描/walk-forward 研究参数

## 6. 策略插件机制

机会策略采用 `BaseStrategy + StrategyRegistry` 插件化架构。  
当前内置策略：

- `ma_cross`
- `rsi`
- `valuation`
- `nav_deviation`

新增策略时，在 `src/investment_risk_skill/strategies/` 添加新策略并注册即可。

## 7. 输出与审计

- 报告输出目录：`reports/`
- 默认数据库：`data/investment_risk_alert.db`（可配置）
- 执行审计表：`execution_logs`
- 分发失败表：`dispatch_failures`

报告中会包含：

- 机会分与风险分
- 活跃风险分（`Risk_Score_Active`）
- 数据源命中信息（使用源、回退链、失败原因、最新时间戳）
- 事件触发补跑信息

## 8. 质量保障

运行测试：

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_*.py' -q
```

预演报告：

- [docs/rehearsal-report.md](./docs/rehearsal-report.md)

## 9. 规格文档

- [需求文档](./.kiro/specs/investment_risk_skill/requirements.md)
- [技术设计](./.kiro/specs/investment_risk_skill/design.md)
- [核心逻辑补充](./.kiro/specs/investment_risk_skill/core-logic.md)
- [实施任务](./.kiro/specs/investment_risk_skill/tasks.md)

