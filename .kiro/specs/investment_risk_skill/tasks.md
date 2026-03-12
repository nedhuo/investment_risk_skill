# 实施任务清单：investment_risk_skill

> 目标：将 `requirements.md` + `design.md` 落地为可执行 Python Skill，采用“可交付优先、风险前置、测试同步”策略推进。

## Phase 0：项目骨架与运行基础（R9, R10）

- [x] T001 初始化项目结构：创建 `src/`、`tests/`、`docs/`、默认 `strategy_config.json`、CLI 入口（`Skill_Engine`）。
- [x] T002 建立依赖管理：补齐 `pyproject.toml` 与 `requirements.txt`，声明 Python `>=3.10` 并实现版本检查。
- [x] T003 定义核心领域模型与类型：`InvestmentTarget`、`StrategySignal`、`OpportunityRecord`、`RiskAlert`、`PipelineResult` 等。
- [x] T004 设计统一错误模型与日志规范：阶段失败可定位、可审计、可追踪（含执行模式字段）。
- [x] T005 编写 README 初版：安装、配置、执行模式、外部调度示例、输出说明。

## Phase 1：配置系统与数据层（R4, R8）

- [x] T006 实现 `Strategy_Config` 加载与多层校验（字段完整性、阈值区间、资产-策略兼容性、分档规则）。
- [x] T007 提供默认配置模板与示例配置，覆盖主流投资场景和多通知渠道。
- [x] T008 实现 SQLite `Data_Store` 初始化与迁移：创建价格、预警、报告、预测、归因、经验、事件等全部表结构。
- [x] T009 实现数据访问接口：价格写入 UPSERT、历史查询、报告元数据读写、预警记录持久化。
- [x] T010 实现保留周期约束与 `maintenance` 清理逻辑（含最小保留下限与文件/元数据一致性修复）。

## Phase 2：核心流水线（R1, R2, R3, R5, R6, R7）

- [x] T011 实现 `Data_Collector`：按资产类型路由数据源（Yahoo/eastmoney/AkShare/CSV）并标准化输出（含可选 AkShare 依赖）。
- [x] T012 完成数据源容错与降级：源不可用时自动 fallback，并返回明确失败原因。
- [x] T013 实现 `Opportunity_Analyzer` 策略引擎：均线、RSI、估值、净值偏离等策略统一产出 `StrategySignal`。
- [x] T014 实现 `Opportunity_Score` 计算链路：bullish 聚合、事件窗口折扣、驱动冲突折扣、理论最大分归一化。
- [x] T015 实现 `Risk_Monitor`：风险指标计算（波动率/回撤/夏普/VaR/跟踪误差）+ 风险信号统一触发协议。
- [x] T016 实现 `Risk_Score` 计算链路：各类风险标准化、加权聚合、理论最大分归一化、bearish 信号接入。
- [x] T017 实现预警分级规则：阈值类与非阈值类分档（默认 + 用户覆盖）。
- [x] T018 实现 `Alert_Dispatcher` 多渠道：控制台、日志、Webhook、Telegram、企业微信，并支持指数退避重试。
- [x] T019 实现 `Report_Generator`：按标的输出 Markdown 报告（摘要/机会/风险/建议/时间戳/版本号）。
- [x] T020 实现 `Skill_Engine` 流水线编排：`data -> opportunity -> risk -> report` 串行执行，失败即中止后续阶段。
- [x] T021 实现执行模式：`manual`、`external_schedule`、`maintenance`、`verification`、`tidy_*`、`event_triggered`。

## Phase 3：预测闭环与经验系统（R11, R12, R13, R14, R20）

- [ ] T022 实现 `Prediction_Recorder`：信号变化/保底刷新触发短中长三维预测记录入库（MVP: 主流水线按标的写入 short/mid/long 预测）。
- [ ] T023 实现 `Prediction_Verifier`：到期自动拉取实际价格并判定方向命中与目标价命中（MVP: 到期预测验证与结果入库）。
- [x] T024 实现 `Attribution_Engine` 三层归因：信号层、假设层、幅度层，输出结构化归因 JSON。
- [ ] T025 实现 `Experience_Accumulator`：将验证结果沉淀为 `ExperienceEntry` 并生成自动经验摘要（MVP: 验证后经验条目 + tidy 摘要）。
- [ ] T026 实现 `Experience_Loader`：新预测前检索并注入历史经验，支持权重和衰减。
- [ ] T027 实现周期整理任务：`tidy_weekly`、`tidy_monthly`、`tidy_quarterly` 及统计指标更新（MVP: 三类 tidy 可执行并落库摘要）。
- [x] T028 实现归因防叙事约束：`attributability` 分类、`consistency_score`、最小样本门槛与可靠性更新规则。

## Phase 4：事件上下文与跨市场能力（R15, R16, R17, R19）

- [ ] T029 实现 `EventTracker` 生命周期状态机：`SCHEDULED -> ... -> CLOSED`，支持 reschedule/stalled 管理。
- [ ] T030 实现 `NewsCollector` + `MacroContextBuilder`：新闻采集、信号提取、驱动标签映射与上下文注入。
- [ ] T031 实现 Event Window 与 driver conflict 判定，并接入机会分折扣链路。
- [ ] T032 实现跨市场背离检测：相关窗口、偏离阈值、低频保守映射到风险贡献值。
- [ ] T033 实现产品机制风险监控：ETF 溢折价、基金规模缩水、流动性代理风险统一入 `Risk_Type`。
- [x] T034 实现 `event_triggered` 触发时序：主流水线成功后顺序触发独立事件执行，避免重入。

## Phase 5：报告解释、测试与发布（R5, R18 + 全量验收）

- [ ] T035 扩展报告解释层：机会/风险双轴结论、综合标签生成依据、信号与驱动上下文可解释输出。
- [x] T036 编写单元测试：配置校验、评分公式、阈值分级、归因分类、背离检测、数据清理（当前已覆盖配置 + 流水线 smoke）。
- [ ] T037 编写集成测试：端到端流水线、多执行模式、数据源失败降级、通知重试与落库一致性。
- [ ] T038 编写回归测试数据夹具：股票/ETF/基金/黄金代理四类样本与事件窗口场景。
- [ ] T039 性能与健壮性验证：大批量标的下执行时长、重试稳定性、SQLite 并发与异常恢复。
- [ ] T040 发布准备：完善文档、示例命令、风险声明、已知限制与后续路线图。

## 里程碑建议

- [x] M1（可运行最小版）：完成 T001-T012，可采集并持久化数据。
- [x] M2（核心价值版）：完成 T013-T021，可输出机会/风险/预警/报告。
- [ ] M3（学习闭环版）：完成 T022-T028，具备预测验证和经验学习能力。
- [ ] M4（高级事件版）：完成 T029-T034，具备新闻驱动与跨市场风险能力。
- [ ] M5（可发布版）：完成 T035-T040，通过全量测试与文档验收。
