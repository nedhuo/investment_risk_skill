# 技术设计文档：投资机会与风险预警系统 Skill 项目

## 概述（Overview）

本设计文档描述"投资机会识别与风险预警系统"的技术架构与实现方案。系统以 Python Skill 项目形式交付，核心流水线为：**数据采集 → 机会分析 → 风险监控 → 报告生成**。预测验证、经验整理、事件追踪为按需触发的独立执行模式。

系统采用快照式检查模式，由外部调度器（cron / CI/CD）按需触发，单次执行完毕后退出。数据持久化使用 SQLite，通知渠道支持控制台、日志、Webhook、Telegram、企业微信。

### 设计目标

- 模块化架构，各组件职责单一、可独立测试
- 策略可配置，通过 JSON 配置文件驱动分析行为
- 数据源可扩展，默认支持 Yahoo Finance、天天基金（eastmoney）、AkShare、CSV
- 通知渠道可插拔，支持多渠道并行发送
- 本地优先，SQLite 存储，无需外部数据库依赖
- 信号驱动预测，三层结构化归因，经验自动沉淀与衰减
- 防叙事谬误，区分可归因偏差与随机噪声/黑天鹅

### 资产范围

首版支持：美股、ETF（场内）、A 股场外基金、黄金代理标的（默认 GLD，通过 Yahoo Finance 采集）。
不支持：加密货币、现货黄金、期货黄金等多口径混用。

## 架构（Architecture）

### 系统架构图

```mermaid
graph TD
    subgraph External["外部触发"]
        CRON[cron / CI/CD]
        MANUAL[手动触发 CLI]
    end

    subgraph Pipeline["核心流水线（manual / external_schedule）"]
        DC[Data_Collector<br/>数据采集]
        OA[Opportunity_Analyzer<br/>机会分析]
        RM[Risk_Monitor<br/>风险监控]
        RG[Report_Generator<br/>报告生成]
    end

    subgraph Prediction["预测与经验模块"]
        PR[Prediction_Recorder<br/>预测记录]
        PV[Prediction_Verifier<br/>预测验证]
        AE[Attribution_Engine<br/>归因引擎]
        EA[Experience_Accumulator<br/>经验沉淀]
        EL[Experience_Loader<br/>经验注入]
    end

    subgraph Event["事件与新闻模块"]
        ET[EventTracker<br/>事件追踪]
        NC[NewsCollector<br/>新闻采集]
        MCB[MacroContextBuilder<br/>宏观上下文构建]
    end

    subgraph Support["支撑模块"]
        AD[Alert_Dispatcher<br/>预警分发]
        SC[Strategy_Config<br/>策略配置]
        DS[Data_Store<br/>数据持久化]
    end

    subgraph DataSources["外部数据源"]
        YF[Yahoo Finance]
        EM[天天基金 eastmoney]
        AK[AkShare 备用]
        CSV[CSV 文件]
        TV[Tavily Search API]
        NA[News Aggregator]
    end

    External --> DC
    DC --> OA
    OA --> RM
    RM --> RG

    DC --> YF & EM & AK & CSV
    DC --> DS
    OA --> SC & EL & ET
    RM --> AD & SC
    RG --> DS
    SE[Skill_Engine] --> PR
    PR --> DS & EL
    PV --> AE
    AE --> EA
    EA --> DS
    ET --> NC
    NC --> TV & NA
    NC --> MCB
    MCB --> OA

    style Pipeline fill:#e1f5fe
    style Prediction fill:#fff3e0
    style Event fill:#e8f5e9
    style Support fill:#f3e5f5
    style DataSources fill:#fce4ec
```

### 执行模式总览

系统支持以下执行模式，均由外部调度器或用户手动触发：

| 执行模式 | CLI 参数 | 说明 | 对应需求 |
|---------|---------|------|---------|
| manual | `--mode=manual` | 手动触发完整流水线 | 需求 7.5 |
| external_schedule | `--mode=external_schedule` | 外部 cron 触发完整流水线 | 需求 7.2 |
| verification | `--mode=verification` | 预测到期验证 + 归因 + 经验沉淀 | 需求 11.5 |
| maintenance | `--mode=maintenance` | 数据清理（历史价格、预警、报告元数据） | 需求 8.8 |
| tidy_weekly | `--mode=tidy_weekly` | 周度小整理 + 事件日历同步 | 需求 14.1, 19.2 |
| tidy_monthly | `--mode=tidy_monthly` | 月度大整理 + 权重衰减 | 需求 14.3 |
| tidy_quarterly | `--mode=tidy_quarterly` | 季度归档 + 数据压缩 | 需求 14.4 |
| event_triggered | 自动触发 | NewsSignal 注入后自动执行流水线 | 需求 19.6 |

### 流水线执行流程

```mermaid
sequenceDiagram
    participant S as External Scheduler
    participant SE as Skill_Engine
    participant DC as Data_Collector
    participant DS as Data_Store
    participant ET as EventTracker
    participant OA as Opportunity_Analyzer
    participant EL as Experience_Loader
    participant PR as Prediction_Recorder
    participant RM as Risk_Monitor
    participant AD as Alert_Dispatcher
    participant RG as Report_Generator

    S->>SE: 触发执行（mode=manual/external_schedule）
    SE->>DC: 1. 数据采集
    DC->>DS: 持久化价格数据
    DC-->>SE: 返回采集结果 + CollectionMeta

    SE->>ET: 1a. 检查 POLLING 状态事件（数据采集内部子步骤）
    ET-->>SE: 返回活跃 NewsSignal（如有）

    SE->>OA: 2. 机会分析
    OA->>EL: 检索相关历史经验
    OA->>DS: 读取历史数据
    OA-->>SE: 返回 AnalysisResult（机会列表 + 全部信号 + 事件窗口状态）

    SE->>RM: 3. 风险监控（含 bearish 信号）
    RM->>DS: 读取历史数据
    RM->>AD: 触发预警通知
    AD->>DS: 持久化预警记录
    RM-->>SE: 返回 RiskCheckResult（预警列表 + per-target Risk_Score）

    Note over SE: 综合判断标签计算（辅助子步骤）
    SE->>SE: 使用 Opportunity_Score + Risk_Score 为每个标的生成 label
    SE->>SE: 聚合为 PortfolioAnalysisResult（按标的合并 opportunity/risk/alerts）

    Note over SE: 预测记录生成（辅助子步骤，失败仅记日志）
    SE->>PR: 判断是否生成新预测
    PR->>EL: 注入历史经验
    PR->>DS: 持久化预测记录

    SE->>RG: 4. 报告生成
    RG->>DS: 读取 PortfolioAnalysisResult + CollectionMeta
    RG-->>SE: 返回报告路径
```

## 组件与接口（Components and Interfaces）

### 1. Skill_Engine（核心引擎）— 需求 7, 9, 10

主入口模块，负责加载配置、编排流水线、处理全局错误。系统本身不维护常驻 Scheduler，不在进程内解析或执行 cron。

```python
class SkillEngine:
    def __init__(self, config_path: str = "strategy_config.json"):
        """加载 Strategy_Config 并初始化所有子模块"""

    def run(self, mode: str = "manual", **kwargs) -> PipelineResult:
        """根据 mode 分发执行：
        - manual / external_schedule: 完整流水线
        - verification: 预测验证
        - maintenance: 数据清理
        - tidy_weekly / tidy_monthly / tidy_quarterly: 经验整理
        - event_triggered: 事件驱动流水线（内部自动触发）
        顺序触发规则：
        - 当 manual / external_schedule 主流水线成功结束（success=True）后，若存在待处理的 event_triggered 请求，
          则在同一次 run() 调用的尾部顺序执行一次 run(mode="event_triggered", ...)
        - 主流水线失败（success=False）时跳过 event_triggered 执行
        - 该顺序执行不属于 _run_pipeline 内部嵌套重入
        - 当当前 mode == event_triggered 时，不得再次登记或顺序触发新的 event_triggered 请求；
          同一 event_id 在 CLOSED 前最多只允许存在一个待处理 event_triggered 请求
        """

    def _run_pipeline(self) -> PipelineResult:
        """执行完整流水线（需求 7.2, 9.4, 9.5）：
        核心四阶段（任一失败则中止后续阶段）：
          1. 数据采集（含 EventTracker 检查作为内部子步骤）
          2. 机会分析（OA 返回 AnalysisResult，包含 opportunities、all_signals、event_window_status）
          3. 风险监控（SE 从 all_signals 中按 symbol 提取 bearish 信号传入 RM）
          4. 报告生成
        辅助子步骤（在报告生成前执行，失败仅记日志不中止流水线）：
          - 综合判断标签计算：在风险监控完成后，SE 层使用 per-target Risk_Score 和 Opportunity_Score 为每个 OpportunityRecord 填充 label 字段
          - 按标的聚合分析结果：SE 层将 OpportunityRecord、Risk_Score、RiskAlert 合并为 PortfolioAnalysisResult，作为报告主输入
          - 预测记录生成：判断是否需要生成新预测并持久化
        bearish 信号传递说明：
          - OA 在 AnalysisResult.all_signals 中返回全部信号（含 bearish）
          - SE 在调用 RM.check() 前，从 all_signals 中按 symbol 过滤出 direction==bearish 的信号作为 bearish_signals 参数
        event_triggered 触发时序说明：
          - 当前主流水线中的 EventTracker 仅负责推进事件状态、注入 NewsSignal、登记待触发任务
          - event_triggered SHALL 在当前流水线完成后作为一次独立的新执行触发，不在当前 _run_pipeline 内嵌套重入执行
          - 若当前执行模式已是 event_triggered，则跳过新的待触发登记，仅消费本次注入的 NewsSignal
        """

    def _run_verification(self) -> PipelineResult:
        """执行预测验证 → 归因 → 经验沉淀"""

    def _run_maintenance(self) -> PipelineResult:
        """执行数据清理（历史价格、预警记录、报告元数据）"""

    def _run_tidy(self, tidy_type: str) -> PipelineResult:
        """执行周度/月度/季度整理
        - tidy_weekly: 调用 ExperienceAccumulator.run_weekly_tidy() + EventTracker.sync_calendar()（需求 19.2a）
          sync_calendar() 失败时仅记录 warning，并保持现有事件记录不变，不中断周度整理的其余统计与权重更新步骤
          若 WeeklyTidyResult.weekly_summary 非空，则调用 Data_Store.save_experience_summary() 持久化
        - tidy_monthly: 调用 ExperienceAccumulator.run_monthly_tidy()
          返回的 ExperienceSummary 必须调用 Data_Store.save_experience_summary() 持久化
        - tidy_quarterly: 调用 ExperienceAccumulator.run_quarterly_archive()
          若 QuarterlyArchiveResult.quarterly_summary 非空，则调用 Data_Store.save_experience_summary() 持久化"""

    def validate_config(self, config: dict) -> list[ValidationError]:
        """验证 Strategy_Config 的完整性和合法性"""

    def _determine_label(self, opp_score: float, risk_score: float) -> str:
        """综合判断标签（需求 2.8）：
        在 Risk_Score 计算完成后由 SE 层统一调用，基于 Opportunity_Score 与 Risk_Score 组合规则生成
        positive / watchlist / speculative / avoid / neutral"""

    def _assign_labels(self, opportunities: list[OpportunityRecord],
                       risk_scores: dict[str, float]) -> None:
        """为每个 OpportunityRecord 填充 label 字段（需求 2.8, 5.1）：
        遍历 opportunities，使用各标的的 opportunity_score 和 risk_scores[symbol] 调用 _determine_label
        对于无 OpportunityRecord 但有 Risk_Score 的标的，生成 label='neutral' 的占位记录以确保报告覆盖所有标的"""

    def _build_portfolio_analysis(self,
                                  targets: list[InvestmentTarget],
                                  opportunities: list[OpportunityRecord],
                                  risk_result: RiskCheckResult) -> PortfolioAnalysisResult:
        """按标的聚合主报告输入（需求 5.1, 5.3）：
        - 对每个 target 均生成一条 TargetAnalysisRecord
        - opportunity 允许为空；risk_score 始终存在，默认来自 risk_result.risk_scores[symbol]
        - alerts 为该标的关联的全部 RiskAlert
        - label 以 Opportunity_Score + Risk_Score 组合规则生成；若该标的无 OpportunityRecord，则按 opp_score=0 计算
        聚合后的 PortfolioAnalysisResult 作为 ReportGenerator.generate() 的首要输入，确保报告按标的而非仅按预警生成"""

    @staticmethod
    def check_python_version() -> None:
        """检查 Python >= 3.10，不满足则输出提示并 sys.exit(1)"""
```

### 2. Data_Collector（数据采集）— 需求 1

```python
class DataCollector:
    def __init__(self, config: DataSourceConfig, data_store: DataStore):
        """初始化数据源适配器"""

    def collect(self, targets: list[InvestmentTarget]) -> CollectionResult:
        """采集指定标的的市场数据，标准化后持久化到 Data_Store
        - 股票/ETF/黄金代理标的 → price_data_stock 表
        - 场外基金 → price_data_fund 表
        返回 CollectionResult，包含 CollectionMeta 采集元数据（需求 1.8, 1.9）：
        - 场外基金标的：data_freshness 标注"净值通常在交易日 15:00 后更新，当日采集到的净值为前一交易日数据"
        - 黄金代理标的：source_note 标注所使用的黄金口径、代码、数据源，并说明"该数据用于趋势与风险分析，不等同于交易所实时成交价"
        - 其他标的：source_note 为空字符串
        """

class DataSourceAdapter(Protocol):
    """数据源适配器协议，支持扩展新数据源"""
    def fetch(self, symbol: str, start_date: str, end_date: str) -> list[PriceRecord]:
        ...

class YahooFinanceAdapter(DataSourceAdapter):
    """美股、ETF、黄金代理标的（如 GLD）数据采集"""

class EastmoneyAdapter(DataSourceAdapter):
    """天天基金 — A 股场外基金数据采集（NAV、累计净值、日涨跌幅）"""

class AkShareAdapter(DataSourceAdapter):
    """AkShare 备用数据源 — 天天基金不可用时自动切换；
    同时用于 A 股场内 ETF 溢价率数据采集（需求 17.1）"""

class CSVAdapter(DataSourceAdapter):
    """CSV 文件导入 — 任意标的补充数据"""

class ManualInputAdapter(DataSourceAdapter):
    """手动输入 — 通过 CLI 参数或 JSON 格式传入单条/少量价格记录（需求 1.3）
    支持两种输入形态：
    - CLI 参数：--manual-input='{"symbol":"AAPL","close":150.0,"timestamp":"2026-03-12"}'
    - JSON 文件：--manual-input-file=path/to/input.json
    手动输入的记录与其他数据源采集的记录合并后统一持久化，优先级高于自动采集（同一 symbol+timestamp 时覆盖）"""
```

### 3. Opportunity_Analyzer（机会分析）— 需求 2, 15, 16

```python
class OpportunityAnalyzer:
    def __init__(self, config: StrategyConfig, data_store: DataStore,
                 experience_loader: ExperienceLoader, event_tracker: EventTracker):
        """加载策略配置、经验注入器、事件追踪器"""

    def analyze(self, targets: list[InvestmentTarget],
                market_data: dict) -> AnalysisResult:
        """对标的执行策略分析，返回 AnalysisResult（需求 2.5, 15）
        AnalysisResult 包含：
        - opportunities: list[OpportunityRecord]（此时 label 字段为空，待 SE 层填充）
        - all_signals: dict[str, list[StrategySignal]]（symbol → 全部信号，含 bearish，供 Risk_Monitor 使用）
        - event_window_status: dict[str, EventWindowStatus]（symbol → 事件窗口状态，供 Risk_Monitor 使用）
        流程：
        1. 各策略独立产生 StrategySignal
        2. 判定 Event_Window 状态和 driver_conflict 状态
        3. 汇总 bullish 信号计算原始机会分
        4. 依次应用 event_window_factor 和 driver_conflict_factor 折扣
        5. 归一化到 0-100 得到 Opportunity_Score
        注：bearish 信号通过 all_signals 传递给 SE 层，由 SE 转交 Risk_Monitor；
        综合判断标签由 SE 层在 Risk_Score 计算完成后统一生成，不在 OA 内部计算
        """

    def _calculate_opportunity_score(self, signals: list[StrategySignal],
                                      asset_type: str,
                                      event_window_active: bool,
                                      driver_conflict: bool) -> float:
        """Opportunity_Score 计算（需求 2.5）：
        原始分 = Σ(bullish signal.strength × signal.weight)
        理论最大分 = Σ(当前资产类别所有适用策略的 weight)
        折扣 = event_window_factor × driver_conflict_factor
        最终 = clamp((折扣后原始分 / 理论最大分) × 100, 0, 100)
        """

    def _check_event_window(self, target: InvestmentTarget) -> EventWindowStatus:
        """合并静态 Event_Window 配置与 macro_events 动态事件（需求 15.2）"""

    def _check_driver_conflict(self, signals: list[StrategySignal]) -> bool:
        """驱动冲突判定（需求 15.5）：
        两信号 direction 相反 且 Driver_Tag 集合无交集"""

    def _build_driver_context(self, signals: list[StrategySignal],
                               event_status: EventWindowStatus) -> DriverContext:
        """构建驱动上下文（需求 15.1）"""

class Strategy(Protocol):
    """策略协议 — 所有策略实现此接口"""
    def evaluate(self, symbol: str, data: list[PriceRecord],
                 config: dict) -> StrategySignal | None:
        ...

class MovingAverageCrossStrategy(Strategy):
    """均线交叉策略 — 适用于股票、ETF（场内）（需求 2.3）"""

class RSIStrategy(Strategy):
    """RSI 策略 — 适用于股票、ETF（场内）（需求 2.3）"""

class ValueAssessmentStrategy(Strategy):
    """价值评估策略 — 股票用 P/E、P/B；场外基金用净值偏离度、折溢价率（需求 2.3）"""

class NAVDeviationStrategy(Strategy):
    """净值偏离策略 — 仅适用于场外基金（需求 2.3）"""

class CrossMarketDivergenceStrategy(Strategy):
    """跨市场背离策略 — 适用于所有资产类别（需求 16）
    基于 Market_Pair 的 Rolling_Correlation 偏离检测"""
```

### 4. Risk_Monitor（风险监控）— 需求 3, 17

```python
class RiskMonitor:
    def __init__(self, config: RiskConfig, data_store: DataStore,
                 alert_dispatcher: AlertDispatcher):
        """初始化风险指标计算器"""

    def check(self, targets: list[InvestmentTarget],
              bearish_signals: list[StrategySignal],
              event_window_status: dict[str, EventWindowStatus]) -> RiskCheckResult:
        """计算风险指标快照，超阈值时触发预警，返回 RiskCheckResult（需求 3.9, 5.1）
        RiskCheckResult 包含：
        - alerts: list[RiskAlert]（超阈值的预警记录）
        - risk_scores: dict[str, float]（symbol → Risk_Score，所有标的均输出，含未触发预警的标的）
        输入包含来自 Opportunity_Analyzer 的 bearish 信号（需求 2.5/3.2）"""

    def _calculate_risk_score(self, target: InvestmentTarget,
                               indicators: dict, signals: list) -> float:
        """Risk_Score 计算（需求 3.9）：
        各风险指标/信号 → 标准化贡献值(0-1) → 加权求和 → 归一化到 0-100
        bearish 信号贡献 = strength × weight，独立权重 bearish_signal_weight；
        多个 bearish 信号先按标准化贡献值求和后 clamp 到 1.0，
        再作为一个共享的 bearish_signal 槽位参与加权求和与理论最大风险分计算"""

    def _build_bearish_alert(self, symbol: str,
                              bearish_signals: list[StrategySignal]) -> RiskAlert | None:
        """bearish 策略风险预警聚合（需求 3.2, 3.5）：
        同一标的的多个 bearish StrategySignal 聚合为一条 RiskAlert；
        trigger_name 固定为 "bearish_signal"，event_context 继承标的事件窗口状态，
        原始 signal_type 列表写入 RiskAlert.signal_details"""

    def _standardize_contribution(self, indicator_type: str,
                                   current: float, threshold: float,
                                   direction: str) -> float:
        """标准化风险贡献值到 0.0-1.0（需求 3.9 a-e）"""

    def _determine_alert_level(self, indicator_type: str,
                                contribution: float,
                                is_threshold_based: bool) -> AlertLevel:
        """预警级别判定（需求 3.6）：
        阈值类：按相对超出幅度 0-25%/25-50%/50-100%/>100%
        信号类：按标准化贡献值 0-0.25/0.25-0.5/0.5-0.75/>0.75
        若 Strategy_Config.risk.alert_level_thresholds 非空，则优先读取用户自定义分档；
        配置应拆分为 threshold_based 与 signal_based 两组区间，分别覆盖默认规则"""

    def _check_etf_premium(self, target: InvestmentTarget) -> RiskAlert | None:
        """ETF 溢价折价监控（需求 17.1）— 仅 A 股场内 ETF，通过 AkShare 采集"""

    def _check_liquidity_proxy(self, target: InvestmentTarget) -> RiskAlert | None:
        """流动性代理风险检测（需求 17.3）— 成交量萎缩 + 波动率放大"""

    def _attach_risk_type_and_context(self, alert: RiskAlert,
                                       event_status: EventWindowStatus) -> None:
        """附加 risk_type 和 event_context 字段（需求 17.2）"""
```

### 5. Alert_Dispatcher（预警分发）— 需求 3, 6

```python
class AlertDispatcher:
    def __init__(self, config: NotificationConfig, data_store: DataStore):
        """初始化通知渠道"""

    def dispatch(self, alert: RiskAlert) -> DispatchResult:
        """向所有已启用渠道发送预警，失败时指数退避重试（5s/15s/30s）
        仍失败则持久化到本地日志等待下次流水线触发"""

class NotificationChannel(Protocol):
    """通知渠道协议"""
    def send(self, payload: AlertPayload) -> bool:
        ...

class ConsoleChannel(NotificationChannel): ...
class LogFileChannel(NotificationChannel): ...
class WebhookChannel(NotificationChannel):
    """HTTP POST JSON 格式（需求 6.2）：
    alert_type, target, trigger_name, current_value, threshold,
    level, risk_type, event_context, event_window_name, timestamp"""
class TelegramChannel(NotificationChannel): ...
class WeComChannel(NotificationChannel): ...
```

### 6. Report_Generator（报告生成）— 需求 5, 11.12, 13.5, 18

```python
class ReportGenerator:
    def __init__(self, data_store: DataStore, output_dir: str, config: StrategyConfig):
        """初始化报告生成器"""

    def generate(self, target_analyses: list[TargetAnalysisRecord],
                 alerts: list[RiskAlert],
                 predictions: list[PredictionRecord],
                 verifications: list[VerificationResult],
                 experience_context: ExperienceContext | None,
                 collection_meta: CollectionMeta | None) -> ReportMeta:
        """生成 Markdown 格式分析报告，包含：
        - 摘要（含事件窗口标的数、背离市场对、risk_type 分布）（需求 18.3）
        - 机会列表（含 Signal_Explanation、Opportunity_Score、Risk_Score、综合判断标签）（需求 5.1, 18.1）
        - 风险预警列表（含 Signal_Explanation）（需求 18.2）
        - 当日新预测 / 信号未变化状态（需求 11.12）
        - 到期预测验证结果（需求 11.12）
        - 经验参考章节（需求 13.5, 20.5）
        - 数据时效说明：基金数据实际更新时间（需求 1.8）、黄金口径/代码/数据源及非实时成交价免责声明（需求 1.9）
        - 建议操作
        每个 Investment_Target 独立分析小节（需求 5.3）
        target_analyses 为按标的聚合后的主输入，覆盖所有标的（含未触发预警的标的）：
        - 每条记录同时包含 opportunity_score、risk_score、label、driver_context、alerts
        - ReportGenerator 以 target_analyses 为主生成各标的小节，不再依赖"仅从 alerts 反推风险结果"
        collection_meta 参数为采集元数据，包含各标的的数据源、实际更新时间、口径说明
        IF Strategy_Config.experience_module.enabled == false，
        THEN 无论是否传入 experience_context，均跳过经验参考章节
        参数时间范围约束：
        - predictions 仅包含本次执行中新生成、需在当日报告展示的 PredictionRecord
        - verifications 仅包含本次执行中新完成验证、需在当日报告展示的 VerificationResult
        """

    def _generate_signal_explanation(self, record: OpportunityRecord) -> SignalExplanation:
        """机会信号结构化解释（需求 18.1）：
        驱动背景、触发信号、Opportunity_Score 构成、失效条件、事���窗口"""

    def _generate_risk_explanation(self, alert: RiskAlert) -> SignalExplanation:
        """风险预警结构化解释（需求 18.2）：
        risk_type、event_context、风险描述、失效条件、建议关注点"""

    def _generate_experience_section(self, ctx: ExperienceContext) -> str:
        """经验参考章节（需求 13.5, 20.5）：
        历史准确率、相关经验摘要、missed_factors 高频项、
        consistency_score < 0.4 的信号提示、近期 noise/black_swan 数量"""
```

### 7. Prediction_Recorder（预测记录器）— 需求 11

```python
class PredictionRecorder:
    def __init__(self, config: PredictionConfig, data_store: DataStore,
                 experience_loader: ExperienceLoader):
        """初始化预测记录器，加载时间维度配置和触发规则"""

    def should_generate(self, symbol: str, current_signals: list[StrategySignal],
                        current_price: float) -> bool:
        """判断是否需要生成新预测（需求 11.1）：
        (a) 信号���合变化（signal_type 集合增减或 direction 变化）
        (b) 距上次预测超过保底刷新天数（默认 5 交易日）
        (c) 价格突破阈值幅度（默认 ±3%）
        (d) 宏观事件标签触发
        实现说明：该方法内部通过 Data_Store 查询同一 symbol 最近一批 PredictionRecord，
        以比较上次 prediction_batch 的信号组合与基准价格，不要求调用方显式传入上次预测"""

    def generate(self, target: InvestmentTarget,
                 signals: list[StrategySignal],
                 driver_context: DriverContext,
                 experience: list[ExperienceEntry]) -> list[PredictionRecord]:
        """生成短/中/长期三维度预测记录（需求 11.2）
        返回 3 条 PredictionRecord，共享同一个 prediction_batch_id；
        对每个维度分别调用 _calculate_direction(..., dimension=...)
        生成方向；若三维度方向存在矛盾（需求 11.4），三条记录的 has_conflict
        均标记为 true"""

    def _calculate_direction(self, signals: list[StrategySignal],
                             dimension: str,
                             driver_context: DriverContext | None = None) -> str:
        """预测方向判定（需求 11.2）：
        先按全部信号计算基础方向，再施加维度化权重后重算：
        - short: 更强调价格/技术类近端信号（moving_average_cross、rsi、event/news）
        - mid: 使用默认原始权重，作为基准维度
        - long: 更强调宏观/估值/跨市场驱动（value_assessment、cross_market_divergence、event/news）
        维度化后 bullish 加权强度 vs bearish 加权强度，差值 < direction_threshold → sideways
        说明：因此 short/mid/long 可在同一批次中得到不同方向，has_conflict 不再是不可达状态；
        当前维度化系数为设计层默认值，首版不在 Strategy_Config 中暴露为用户可配置项"""

    def _calculate_confidence(self, signals: list[StrategySignal]) -> float:
        """置信度计算（需求 11.2）：
        confidence = clamp(Σ(strength × reliability_weight) / Σ(reliability_weight) × 100 × agreement_factor, 0, 100)"""

    def _calculate_target_price_range(self, base_price: float, direction: str,
                                       atr: float, time_factor: float) -> tuple[float, float]:
        """目标价区间计算（需求 11.2）：基于 ATR × time_factor"""

    def _calculate_due_date(self, from_date: str, horizon_days: int,
                             asset_type: str) -> str:
        """基于交易日历计算到期日（需求 11.3）：
        美股/黄金 → NYSE 日历，场外基金 → SSE 日历"""
```

### 8. Prediction_Verifier（预测验证器）— 需求 11.5-11.9

```python
class PredictionVerifier:
    def __init__(self, data_store: DataStore, attribution_engine: AttributionEngine):
        """初始化验证器"""

    def get_pending_due(self, as_of_date: str) -> list[PredictionRecord]:
        """查询所有到期日 ≤ as_of_date 且 status == pending 的预测记录"""

    def verify(self, prediction: PredictionRecord,
               actual_price: float) -> VerificationResult:
        """执行验证判定（需求 11.6）：
        实际收盘价、实际方向、实际涨跌幅、direction_correct、target_hit"""

    def run_verification_batch(self, as_of_date: str) -> list[VerificationResult]:
        """批量验证所有到期预测，价格不可用时推迟至下一有效交易日（需求 11.9）
        验证完成后触发 Attribution_Engine 归因（需求 11.7）
        实现说明：优先从 Data_Store 读取 expiry_date 对应的已持久化价格；
        若缺失，则在 verification 模式内按需补采该交易日价格后再验证；
        若补采仍失败，则保持 pending 并记录推迟原因"""
```

### 9. Attribution_Engine（归因引擎）— 需求 12, 20

```python
class AttributionEngine:
    def __init__(self, config: StrategyConfig, data_store: DataStore):
        """初始化归因引擎"""

    def attribute(self, prediction: PredictionRecord,
                  verification: VerificationResult) -> AttributionResult:
        """执行三层归因分析（需求 12.1-12.4），返回结构化 JSON"""

    def _signal_attribution(self, prediction: PredictionRecord,
                             current_signals: list[StrategySignal]) -> SignalAttribution:
        """信号层归因（需求 12.2）：
        signals_held / signals_reversed_early / signals_overridden /
        signals_expired_trend_continued / signals_never_materialized
        overall_verdict 聚合规则：
        - 若全部 per_signal verdict 相同，则 overall_verdict 取该值
        - 若存在任一 held 或 expired_trend_continued，则优先聚合为 signals_held
        - 否则若存在 overridden，则聚合为 signals_overridden
        - 否则聚合为 signals_never_materialized"""

    def _assumption_attribution(self, key_assumptions: list[str]) -> list[AssumptionCheck]:
        """假设层归因（需求 12.3）：基于假设-指标映射规则判定"""

    def _magnitude_attribution(self, prediction: PredictionRecord,
                                actual_close: float) -> MagnitudeAttribution:
        """幅度层归因（需求 12.4）：
        magnitude_accurate / magnitude_underestimated /
        magnitude_overestimated / magnitude_deviated /
        magnitude_severely_off"""

    def _determine_attributability(self, signal_attr: SignalAttribution,
                                    assumption_checks: list[AssumptionCheck],
                                    magnitude_attr: MagnitudeAttribution,
                                    actual_change_pct: float,
                                    target: InvestmentTarget) -> str:
        """归因可信度判定（需求 20.1）：
        black_swan / noise / attributable
        noise 判定使用 signal_attr.overall_verdict，而非逐个 per_signal 全量匹配"""

    def generate_auto_lesson(self, result: AttributionResult,
                              attributability: str) -> str:
        """生成结构化 auto_lesson（需求 12.5, 20.6）：
        noise/black_swan 条目添加免责前缀"""
```

### 10. Experience_Accumulator（经验沉淀器）— 需求 13, 14, 20

```python
class ExperienceAccumulator:
    def __init__(self, config: ExperienceConfig, data_store: DataStore):
        """初始化经验沉淀器"""

    def accumulate(self, attribution: AttributionResult,
                   verification: VerificationResult) -> ExperienceEntry:
        """将归因结果转化为 ExperienceEntry（需求 13.1）：
        what_worked / what_failed 填充规则见需求 12.6"""

    def detect_market_regime(self, symbol: str,
                              lookback_days: int = 20) -> str:
        """市场环境判定（需求 13.6；其结果同时用于满足需求 11 中对 market_environment 的记录约束）：
        趋势斜率 > +0.5%/日 → bull，< -0.5%/日 → bear，
        波动率 > 历史均值 2 倍 → crisis，其余 → sideways"""

    def run_weekly_tidy(self, as_of_date: str) -> WeeklyTidyResult:
        """周度小整理（需求 14.2）：
        - 统计本周方向准确率和目标价命中率
        - 更新 signal_reliability（仅 attributable 条目参与，需求 20.2）
        - 更新 consistency_score（需求 20.3）
        - 标记异常经验条目（missed_factors 含 high impact）
        - 最小样本门槛约束（需求 20.4）
        - 可选生成 period_type='weekly' 的轻量 ExperienceSummary：
          仅当配置启用 weekly summary 留痕，且本周至少存在 1 条新完成验证记录
          或至少 1 个 signal_reliability / consistency_score 被更新时生成；否则 weekly_summary = None
        返回 WeeklyTidyResult；若生成 weekly_summary，则由调用方持久化到 Data_Store"""

    def run_monthly_tidy(self, year: int, month: int) -> ExperienceSummary:
        """月度大整理（需求 14.3）：
        - 生成 period_type='monthly' 的 ExperienceSummary（含 best_conditions / worst_conditions，worst_conditions 排名时 sample_count < 3 的分组不参与排名）
        - 批量权重衰减：weight × (1 - decay_rate)
        - 标记 weight ≤ 0.05 为 archived"""

    def run_quarterly_archive(self, quarter: str) -> QuarterlyArchiveResult:
        """季度归档（需求 14.4, 14.5）：
        - verified 超 2 年的 PredictionRecord → 季度聚合摘要
        - 可选生成 period_type='quarterly' 的 ExperienceSummary 作为全局季度经验概览；
          标的级统计仍写入 quarterly_summaries，两者职责不同
        - archived 超 1 年的 ExperienceEntry → 删除
        - 超 2 年的 VerificationResult → 删除
        - active 状态超过 3 年的 ExperienceEntry → 强制标记为 archived（需求 14.5）
        返回 QuarterlyArchiveResult；若生成 quarterly_summary，则由调用方持久化到 Data_Store"""
```

### 11. Experience_Loader（经验注入器）— 需求 13

```python
class ExperienceLoader:
    def __init__(self, data_store: DataStore, config: ExperienceConfig):
        """初始化经验注入器"""

    def load_relevant(self, symbol: str, current_signals: list[str],
                      market_regime: str, top_k: int = 5) -> list[ExperienceEntry]:
        """检索最相关历史经验（需求 13.3）：
        相关性 = 信号重叠度 × 环境���配度 × 衰减后权重
        衰减后权重实时计算：weight × (1 - decay_rate) ^ elapsed_months"""

    def load_cross_asset(self, symbol: str, asset_group: list[str],
                         current_signals: list[str]) -> list[ExperienceEntry]:
        """跨资产经验迁移（需求 13.4）：迁移权重 = 原始权重 × 0.6
        仅在 Strategy_Config 配置了资产类别映射时启用"""

    def build_context_summary(self, entries: list[ExperienceEntry]) -> str:
        """格式化经验摘要，注入 Prediction_Recorder 上下文"""
```

### 12. EventTracker（事件追踪器）— 需求 19

```python
class EventTracker:
    def __init__(self, config: EventConfig, data_store: DataStore,
                 news_collector: NewsCollector):
        """初始化事件追踪器"""

    def sync_calendar(self) -> list[MacroEvent]:
        """全量同步未来 30 天宏观事件（需求 19.2a）：
        数据源优先 Investing.com，备用 Forex Factory
        在 tidy_weekly 模式中执行"""

    def fetch_calendar(self, source: str, start_date: str,
                       end_date: str) -> list[MacroEvent]:
        """事件日历采集适配器入口（需求 19.2）：
        source ∈ {"investing", "forex_factory"}
        返回标准化 MacroEvent 列表，供 sync_calendar() 聚合与去重"""

    def check_and_advance(self, current_date: str) -> list[MacroEvent]:
        """检查并推进事件状态（需求 19.1）：
        SCHEDULED → CONFIRMED → IMMINENT → POLLING → ANALYZING → CLOSED
        异常：STALLED / RESCHEDULED"""

    def handle_polling(self, event: MacroEvent) -> MacroEvent:
        """POLLING 状态处理（需求 19.4）：
        触发 NewsCollector 采集，成功 → ANALYZING，
        失败 → poll_count++，≥3 → STALLED，
        累计 STALLED 2 次 → CLOSED"""

    def get_active_news_signals(self) -> list[NewsSignal]:
        """获取当前活跃的 NewsSignal（ANALYZING 状态事件）"""

    def close_event(self, event_id: str) -> None:
        """手动关闭事件（--close-event CLI 参数）"""

    def complete_event_triggered(self, event_id: str) -> None:
        """event_triggered 流水线成功完成后的系统关闭动作（需求 19.6）：
        仅当事件当前状态为 ANALYZING 且报告生成/推送成功时，
        将状态推进为 CLOSED，并清理该事件关联的活跃 NewsSignal"""
```

### 13. NewsCollector（新闻采集器）— 需求 19.7

```python
class NewsCollector:
    def __init__(self, config: NewsConfig):
        """初始化新闻数据源"""

    def collect(self, event: MacroEvent) -> NewsReport | None:
        """采集事件相关新闻（需求 19.7）：
        优先 Tavily Search API，备用 News Aggregator
        关键词基于事件名称和相关标的代码自动生成"""
```

### 14. MacroContextBuilder（宏观上下文构建器）— 需求 19.5

```python
class MacroContextBuilder:
    def __init__(self, config: StrategyConfig):
        """初始化宏观上下文构建器"""

    def build(self, news_report: NewsReport,
              event: MacroEvent) -> NewsSignal:
        """将新闻内容转化为结构化 NewsSignal（需求 19.5）：
        情感倾向(bullish/bearish/neutral)、Driver_Tag 列表、
        关键数据摘要、影响强度(0.0-1.0)、受影响标的列表、默认权重
        NewsSignal 为事件级中间结构，随后由 to_strategy_signals() 映射为按标的拆分的 StrategySignal 注入 Opportunity_Analyzer"""

    def to_strategy_signals(self, news_signal: NewsSignal) -> list[StrategySignal]:
        """将事件级 NewsSignal 映射为逐标的 StrategySignal（需求 19.5）：
        - signal_type = news_signal.signal_type
        - direction = news_signal.sentiment
        - strength = news_signal.impact_strength
        - weight = news_signal.weight
        - symbol 来自 affected_symbols
        - details 包含 source_event_id、key_data_summary、effective_until_status
        若 affected_symbols 为空，则返回空列表并记录警告日志，不向 Opportunity_Analyzer 注入悬空新闻信号"""
```

### 15. Data_Store（数据持久化）— 需求 8

```python
class DataStore:
    def __init__(self, db_path: str):
        """初始化 SQLite 连接，自动创建所有表结构（需求 8.6）"""

    def upsert_stock_prices(self, records: list[StockPriceRecord]) -> int:
        """UPSERT 股票/ETF/黄金代理标的价格数据到 price_data_stock 表"""

    def upsert_fund_prices(self, records: list[FundPriceRecord]) -> int:
        """UPSERT 场外基金价格数据到 price_data_fund 表"""

    def query_prices(self, symbol: str, asset_type: str,
                     start_date: str, end_date: str) -> list[PriceRecord]:
        """按标的和时间范围查询历史价格（需求 8.5）"""

    def save_alert(self, alert: RiskAlert) -> None:
        """持久化预警记录（需求 3.8）"""

    def save_report_meta(self, meta: ReportMeta) -> None:
        """保存报告元数据"""

    def save_prediction(self, record: PredictionRecord) -> None:
        """持久化预测记录"""

    def save_verification(self, result: VerificationResult) -> None:
        """持久化验证结果"""

    def save_experience(self, entry: ExperienceEntry) -> None:
        """持久化经验条目"""

    def save_experience_summary(self, summary: ExperienceSummary) -> None:
        """持久化经验摘要（永久保留）"""

    def save_macro_event(self, event: MacroEvent) -> None:
        """持久化宏观事件记录"""

    def update_signal_reliability(self, signal_name: str,
                                   reliability_weight: float,
                                   hit_rate_4w: float,
                                   sample_count_4w: int,
                                   sample_count_attributable: int,
                                   consistency_score: float) -> None:
        """更新信号可靠性权重（需求 14.2, 20.3, 20.4）：
        sample_count_4w 仅统计近 4 周内 attributability='attributable' 且参与命中率计算的样本"""

    def cleanup_expired(self, retention_days: int) -> CleanupResult:
        """清理超过保留周期的数据（需求 8.8）：
        历史价格、预警记录、报告元数据 + 对应 Markdown 文件
        不清理 PredictionRecord/VerificationResult/ExperienceEntry
        同时清理保留超过 1 年的整理报告文件（需求 14.5）"""

    def validate_retention_config(self, config_days: int,
                                   data_type: str) -> int:
        """验证保留周期不低于最小下限（需求 8.7）：
        历史价格 ≥ 180 天；
        预警记录和报告元数据使用各自默认保留周期；
        PredictionRecord/VerificationResult/ExperienceEntry 不适用该统一 retention 配置，由季度归档规则单独管理"""
```

## 数据模型（Data Models）

### 核心枚举类型

```python
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

class AlertLevel(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"  # 对外协议与需求文案统一使用 "紧急"

class IndicatorDirection(Enum):
    HIGHER_IS_WORSE = "higher_is_worse"
    LOWER_IS_WORSE = "lower_is_worse"

class RiskType(Enum):
    PRICE = "price"
    PRODUCT = "product"
    LIQUIDITY = "liquidity"

class SignalDirection(Enum):
    BULLISH = "bullish"
    BEARISH = "bearish"
    NEUTRAL = "neutral"

class PredictionDirection(Enum):
    UP = "up"
    DOWN = "down"
    SIDEWAYS = "sideways"

class PredictionResult(Enum):
    CORRECT_DIRECTION = "correct_direction"
    WRONG_DIRECTION = "wrong_direction"
    PARTIAL_DIRECTION_HIT = "partial_direction_hit"
    PARTIAL_TARGET_HIT = "partial_target_hit"

class Attributability(Enum):
    ATTRIBUTABLE = "attributable"
    NOISE = "noise"
    BLACK_SWAN = "black_swan"

class EventLifecycleStatus(Enum):
    SCHEDULED = "SCHEDULED"
    CONFIRMED = "CONFIRMED"
    IMMINENT = "IMMINENT"
    POLLING = "POLLING"
    ANALYZING = "ANALYZING"
    CLOSED = "CLOSED"
    STALLED = "STALLED"
    RESCHEDULED = "RESCHEDULED"

class MarketEnvironment(Enum):
    BULL = "bull"
    BEAR = "bear"
    SIDEWAYS = "sideways"
    CRISIS = "crisis"
```

### 执行模式与流水线枚举

```python
class ExecutionMode(Enum):
    MANUAL = "manual"
    EXTERNAL_SCHEDULE = "external_schedule"
    MAINTENANCE = "maintenance"
    VERIFICATION = "verification"
    TIDY_WEEKLY = "tidy_weekly"
    TIDY_MONTHLY = "tidy_monthly"
    TIDY_QUARTERLY = "tidy_quarterly"
    EVENT_TRIGGERED = "event_triggered"

class PipelineStage(Enum):
    """核心流水线阶段（需求 7.2, 9.4, 9.5）：仅以下四阶段参与"任一失败则中止"语义"""
    DATA_COLLECTION = "data_collection"
    OPPORTUNITY_ANALYSIS = "opportunity_analysis"
    RISK_MONITORING = "risk_monitoring"
    REPORT_GENERATION = "report_generation"

class PipelineSubStep(Enum):
    """辅助子步骤：失败仅记日志，不中止流水线"""
    EVENT_CHECK = "event_check"                    # EventTracker 检查（数据采集后执行）
    LABEL_ASSIGNMENT = "label_assignment"           # 综合判断标签计算（风险监控后执行）
    PREDICTION_RECORDING = "prediction_recording"   # 预测记录生成（报告生成前执行）

class DriverTag(Enum):
    RATE_DRIVEN = "rate_driven"
    SAFE_HAVEN = "safe_haven"
    POLICY_DRIVEN = "policy_driven"
    SENTIMENT_DRIVEN = "sentiment_driven"
    SUPPLY_DEMAND = "supply_demand"

class SignalVerdict(Enum):
    SIGNALS_HELD = "signals_held"
    SIGNALS_REVERSED_EARLY = "signals_reversed_early"
    SIGNALS_OVERRIDDEN = "signals_overridden"
    SIGNALS_EXPIRED_TREND_CONTINUED = "signals_expired_trend_continued"
    SIGNALS_NEVER_MATERIALIZED = "signals_never_materialized"

class MagnitudeVerdict(Enum):
    ACCURATE = "magnitude_accurate"
    UNDERESTIMATED = "magnitude_underestimated"
    OVERESTIMATED = "magnitude_overestimated"
    DEVIATED = "magnitude_deviated"
    SEVERELY_OFF = "magnitude_severely_off"

class DivergenceDirection(Enum):
    CORRELATION_DROP = "correlation_drop"
    CORRELATION_SPIKE = "correlation_spike"
```

### 核心数据结构

```python
# ─── 投资标的 ───
@dataclass
class InvestmentTarget:
    symbol: str
    name: str
    asset_type: str  # "stock" | "etf" | "fund" | "gold_proxy"
    data_source: str  # "yahoo" | "eastmoney" | "akshare" | "csv"

# ─── 价格数据（股票/ETF/黄金代理）───
@dataclass
class StockPriceRecord:
    symbol: str
    asset_type: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float

# ─── 价格数据（场外基金）───
@dataclass
class FundPriceRecord:
    symbol: str
    asset_type: str
    timestamp: datetime
    nav: float           # 单位净值
    acc_nav: float       # 累计净值
    daily_return_pct: float  # 日涨跌幅

# ─── 策略信号（需求 2.5）───
@dataclass
class StrategySignal:
    signal_type: str       # 策略名称
    symbol: str
    direction: SignalDirection  # bullish / bearish / neutral
    strength: float        # 0.0 - 1.0
    weight: float          # 0.0 - 1.0，来自 Strategy_Config
    reliability_weight: float  # 来自 signal_reliability 表，动态加载后注入，默认 1.0
    driver_tags: list[DriverTag]  # 关联的驱动标签
    details: dict          # 中间计算结果

# ─── 驱动上下文（需求 15.1）───
@dataclass
class DriverContext:
    driver_tags: list[DriverTag]
    macro_description: str
    event_window_active: bool
    nearest_event_name: str | None
    nearest_event_days: int | None

# ─── 事件窗口状态 ───
@dataclass
class EventWindowStatus:
    active: bool
    event_name: str | None
    event_context: bool  # 需求 17.2
```

### 机会与风险数据结构

```python
# ─── 机会记录（需求 2.2, 15.1）───
@dataclass
class OpportunityRecord:
    symbol: str
    target_name: str
    signals: list[StrategySignal]
    opportunity_score: float  # 0-100
    driver_context: DriverContext
    driver_conflict: bool
    label: str | None  # OA 输出时为 None；SE 在 Risk_Score 计算完成后回填为综合判断标签
    timestamp: datetime

# ─── 按标的聚合分析结果（需求 5.1, 5.3）───
@dataclass
class TargetAnalysisRecord:
    symbol: str
    target_name: str
    asset_type: str
    opportunity: OpportunityRecord | None
    risk_score: float            # 0-100，所有标的均输出
    label: str                   # positive/watchlist/speculative/avoid/neutral
    alerts: list[RiskAlert]      # 当前标的全部预警，可为空
    driver_context: DriverContext | None
    timestamp: datetime

# ─── 采集元数据（需求 1.8, 1.9）───
@dataclass
class TargetCollectionMeta:
    symbol: str
    data_source: str                  # 实际使用的数据源名称
    data_freshness: str               # 场外基金："净值通常在交易日 15:00 后更新，当日采集到的净值为前一交易日数据"；其他为空
    source_note: str                  # 黄金代理标的：口径/代码/数据源及非实时成交价免责声明；其他为空

# ─── 风险预警（需求 3.5, 17.2）───
@dataclass
class RiskAlert:
    symbol: str
    target_name: str
    trigger_name: str      # 统一字段名（需求 3.5）
    current_value: float
    threshold: float | None  # 信号类触发源无阈值时为 None
    level: AlertLevel
    risk_type: RiskType    # price / product / liquidity
    event_context: bool    # 是否处于 Event_Window
    event_window_name: str | None
    signal_details: list[str] | None  # 聚合信号明细；如 bearish_signal 聚合时记录原始 signal_type 列表
    timestamp: datetime

# ─── 预警通知载荷（需求 6.2）───
@dataclass
class AlertPayload:
    alert_type: str
    target: str
    trigger_name: str
    current_value: float
    threshold: float | None
    level: str
    risk_type: str
    event_context: bool
    event_window_name: str | None
    timestamp: str  # ISO 8601

# ─── 背离信号（需求 16.3）───
@dataclass
class DivergenceSignal:
    symbol_a: str
    symbol_b: str
    current_correlation: float
    historical_mean: float
    deviation_std: float
    direction: DivergenceDirection

# ─── 信号解释（需求 18.1, 18.2）───
@dataclass
class SignalExplanation:
    driver_background: str
    trigger_signals: list[dict]
    score_breakdown: str
    invalidation_condition: str
    event_window_active: bool
    risk_type: RiskType | None
    event_context: bool | None
    recommendation: str
```

### 预测与验证数据结构

```python
# ─── 预测记录（需求 11.2, 8.3a）───
@dataclass
class PredictionRecord:
    prediction_id: str           # UUID
    prediction_batch_id: str     # UUID，同一次触发生成的 short/mid/long 三条记录共享此 ID（需求 11.2, 11.4）
    target_code: str
    asset_type: str
    dimension: str               # "short" | "mid" | "long"
    direction: PredictionDirection
    target_price_low: float
    target_price_high: float
    confidence: float            # 0-100
    base_price: float
    expiry_date: str             # ISO 8601
    trigger_signals: list[dict]  # JSON 序列化
    macro_context: str
    market_environment: MarketEnvironment  # 预测生成时的市场环境（需求 11, 13.6）
    key_assumptions: list[str]   # JSON 序列化
    known_risks: list[str]       # JSON 序列化
    status: str                  # "pending" | "verified" | "expired"
    event_triggered: bool        # 是否由 event_triggered 模式生成
    event_id: str | None         # 关联 macro_events.event_id
    has_conflict: bool           # 短/中/长期方向矛盾标注
    created_at: str
    updated_at: str

# ─── 验证结果（需求 11.6, 8.3a）───
@dataclass
class VerificationResult:
    verification_id: str
    prediction_id: str
    actual_close_price: float
    actual_direction: PredictionDirection
    actual_change_pct: float
    direction_correct: bool
    target_hit: bool
    attribution_json: dict       # 信号层/假设层/幅度层三部分
    auto_lesson: str
    verified_at: str

# ─── 归因结果 ───
@dataclass
class AttributionResult:
    signal_attribution: SignalAttribution
    assumption_checks: list[AssumptionCheck]
    magnitude_attribution: MagnitudeAttribution
    attributability: Attributability
    auto_lesson: str

@dataclass
class SignalAttribution:
    per_signal: dict[str, SignalVerdict]  # 信号名 → 归因枚举
    overall_verdict: SignalVerdict

@dataclass
class AssumptionCheck:
    assumption: str
    held: bool
    impact: str  # "high" | "medium" | "low"

@dataclass
class MagnitudeAttribution:
    target_mid: float
    deviation_pct: float
    verdict: MagnitudeVerdict
```

### 经验与事件数据结构

```python
# ─── 经验上下文（需求 13.5, 20.5）───
@dataclass
class ExperienceContext:
    relevant_entries: list[ExperienceEntry]
    overall_accuracy: float
    high_frequency_missed_factors: list[str]
    low_consistency_signals: list[str]  # consistency_score < 0.4 的信号列表
    recent_noise_count: int
    recent_black_swan_count: int

# ─── 经验条目（需求 13.1, 8.3a, 20.1）───
@dataclass
class ExperienceEntry:
    experience_id: str
    prediction_id: str
    dimension: str               # "short" | "mid" | "long"
    prediction_result: PredictionResult
    what_worked: list[str]       # JSON 序列化
    what_failed: list[str]       # JSON 序列化
    missed_factors: list[MissedFactor]  # JSON 序列化
    lesson: str
    applicable_conditions: list[str]  # JSON 序列化
    market_environment: MarketEnvironment
    weight: float                # 初始 1.0
    decay_rate: float            # 默认 0.1
    status: str                  # "active" | "archived"
    attributability: Attributability
    created_at: str
    updated_at: str

@dataclass
class MissedFactor:
    factor_name: str
    factor_type: str             # 信号类型枚举
    impact: str                  # "high" | "medium" | "low"
    description: str

# ─── 经验摘要（需求 14.3, 8.3a）───
@dataclass
class ExperienceSummary:
    summary_id: str
    period_type: str             # "weekly" | "monthly" | "quarterly"
    period_start: str
    period_end: str
    total_predictions: int
    direction_accuracy_short: float
    direction_accuracy_mid: float
    direction_accuracy_long: float
    target_hit_rate: float
    most_reliable_signals: list[str]
    least_reliable_signals: list[str]
    best_conditions: list[dict]   # 每项: {market_environment, signal_combination, accuracy_rate, sample_count}
    worst_conditions: list[dict]  # 每项: {market_environment, signal_combination, accuracy_rate, sample_count}
    core_lessons: list[str]
    created_at: str

# ─── 宏观事件（需求 19.8）───
@dataclass
class MacroEvent:
    event_id: str
    event_name: str
    event_type: str              # "fed" | "cpi" | "nonfarm" | "pce" | "other"
    scheduled_date: str
    actual_date: str | None
    status: EventLifecycleStatus
    poll_count: int              # 默认 0
    stalled_count: int           # 默认 0
    event_triggered_fail_count: int  # 默认 0，ANALYZING 阶段流水线失败计数（需求 19.6）
    news_signal_json: dict | None
    created_at: str
    updated_at: str

# ─── 新闻信号（需求 19.5）───
@dataclass
class NewsSignal:
    signal_type: str             # 默认 "macro_news_signal"
    sentiment: SignalDirection    # bullish / bearish / neutral
    driver_tags: list[DriverTag]
    key_data_summary: str
    impact_strength: float       # 0.0 - 1.0
    weight: float                # 默认 0.3，可在 Strategy_Config 中覆盖
    affected_symbols: list[str]  # 受该事件影响的标的列表；为空时不得注入 Opportunity_Analyzer
    source_event_id: str
    effective_until_status: EventLifecycleStatus  # 默认 CLOSED；事件 CLOSED 后该信号不再参与计算
```

### 流水线与配置数据结构

```python
# ─── 机会分析返回结果（需求 2.5, 5.1）───
@dataclass
class AnalysisResult:
    opportunities: list[OpportunityRecord]  # 机会记录列表（label 字段初始为 None，待 SE 层填充）
    all_signals: dict[str, list[StrategySignal]]  # symbol → 全部信号（含 bearish，供 Risk_Monitor 使用）
    event_window_status: dict[str, EventWindowStatus]  # symbol → 事件窗口状态

# ─── 风险监控返回结果（需求 3.9, 5.1）───
@dataclass
class RiskCheckResult:
    alerts: list[RiskAlert]           # 超阈值的预警记录
    risk_scores: dict[str, float]     # symbol → Risk_Score（所有标的均输出，含未触发预警的标的）

# ─── 引擎层聚合结果（需求 5.1, 5.3）───
@dataclass
class PortfolioAnalysisResult:
    target_analyses: list[TargetAnalysisRecord]  # 报告主输入，覆盖全部标的
    opportunities: list[OpportunityRecord]
    risk_scores: dict[str, float]
    alerts: list[RiskAlert]
    # 引擎内的标准化聚合视图；PipelineResult 对外返回时应直接复用这些字段值，
    # PortfolioAnalysisResult 是同一轮主流水线中这些字段的唯一业务真相

# ─── 数据采集元数据（需求 1.8, 1.9）───
@dataclass
class CollectionMeta:
    per_target_meta: dict[str, TargetCollectionMeta]  # symbol → 采集元数据

@dataclass
class TargetCollectionMeta:
    symbol: str
    data_source: str                  # 实际使用的数据源名称
    data_freshness: str               # 数据实际更新时间描述（如"前一交易日 15:00 后更新"）
    source_note: str                  # 口径说明（如黄金代理标的的免责声明）

# ─── 数据采集返回结果 ───
@dataclass
class CollectionResult:
    success: bool
    records_count: int
    errors: list[str]
    collection_meta: CollectionMeta   # 采集元数据，传递给 ReportGenerator

# ─── 流水线结果 ───
@dataclass
class PipelineResult:
    success: bool
    mode: ExecutionMode
    failed_stage: PipelineStage | None
    error_message: str | None
    portfolio: PortfolioAnalysisResult | None = None
    target_analyses: list[TargetAnalysisRecord] = field(default_factory=list)
    opportunities: list[OpportunityRecord] = field(default_factory=list)
    alerts: list[RiskAlert] = field(default_factory=list)
    risk_scores: dict[str, float] = field(default_factory=dict)  # symbol → Risk_Score
    predictions: list[PredictionRecord] = field(default_factory=list)
    # 对外执行结果对象；portfolio 指向本轮聚合后的标准化结果。
    # target_analyses/opportunities/alerts/risk_scores 为向后兼容保留的扁平快照，
    # 实现时必须通过 portfolio 赋值后自动同步，只读访问，不得独立写入

# ─── 周度整理结果 ───
@dataclass
class WeeklyTidyResult:
    direction_accuracy_short: float
    direction_accuracy_mid: float
    direction_accuracy_long: float
    target_hit_rate: float
    abnormal_experience_ids: list[str]
    updated_signal_count: int
    weekly_summary: ExperienceSummary | None = None

# ─── 季度归档结果 ───
@dataclass
class QuarterlyArchiveResult:
    archived_prediction_count: int
    deleted_verification_count: int
    deleted_experience_count: int
    forced_archived_experience_count: int
    quarterly_summary: ExperienceSummary | None = None
    report_path: str | None = None
    duration_seconds: float = 0.0

# ─── 报告元数据（需求 5.5）───
@dataclass
class ReportMeta:
    generated_at: str       # ISO 8601
    snapshot_version: str   # YYYYMMDD-HHMMSS-序列号
    file_path: str
    targets: list[str]

# ─── 配置验证错误 ───
@dataclass
class ValidationError:
    field_path: str
    message: str

# ─── 数据清理结果 ───
@dataclass
class CleanupResult:
    prices_deleted: int
    alerts_deleted: int
    reports_deleted: int
    orphan_files_cleaned: int
    orphan_meta_cleaned: int
    tidy_reports_deleted: int    # 整理报告文件清理数（保留 1 年后删除，需求 14.5）
```

## SQLite 表结构（Data Schema）— 需求 8.3, 8.3a

```sql
-- ═══════════════════════════════════════════
-- 历史价格表（股票/ETF/黄金代理标的）— 需求 8.3
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS price_data_stock (
    symbol TEXT NOT NULL,
    asset_type TEXT NOT NULL,       -- "stock" | "etf" | "gold_proxy"
    timestamp TEXT NOT NULL,        -- ISO 8601
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL NOT NULL,
    created_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (symbol, timestamp)
);

-- ═══════════════════════════════════════════
-- 历史价格表（场外基金）— 需求 8.3
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS price_data_fund (
    symbol TEXT NOT NULL,
    asset_type TEXT NOT NULL,       -- "fund"
    timestamp TEXT NOT NULL,        -- ISO 8601
    nav REAL NOT NULL,              -- 单位净值
    acc_nav REAL NOT NULL,          -- 累计净值
    daily_return_pct REAL NOT NULL, -- 日涨跌幅
    created_at TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (symbol, timestamp)
);

-- ═══════════════════════════════════════════
-- 预警记录表 — 需求 3.8
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS alert_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    target_name TEXT NOT NULL,
    trigger_name TEXT NOT NULL,     -- 统一字段名（需求 3.8）
    current_value REAL NOT NULL,
    threshold REAL,                 -- 信号类触发源无阈值时为 NULL（如 bearish_signal）
    level TEXT NOT NULL,
    risk_type TEXT NOT NULL,        -- price / product / liquidity
    event_context INTEGER NOT NULL DEFAULT 0,  -- 0/1
    event_window_name TEXT,
    triggered_at TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now'))
);
```

```sql
-- ═══════════════════════════════════════════
-- 报告元数据表 — 需求 8.4
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS report_meta (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    generated_at TEXT NOT NULL,
    snapshot_version TEXT NOT NULL,
    file_path TEXT NOT NULL,
    targets TEXT NOT NULL,            -- JSON 数组
    created_at TEXT DEFAULT (datetime('now'))
);

-- ═══════════════════════════════════════════
-- 预测记录表 — 需求 8.3a
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS prediction_records (
    prediction_id TEXT PRIMARY KEY,
    prediction_batch_id TEXT NOT NULL,  -- 同一次触发生成的 short/mid/long 三条记录共享此 ID（需求 11.2, 11.4）
    target_code TEXT NOT NULL,
    asset_type TEXT NOT NULL,
    dimension TEXT NOT NULL,           -- short / mid / long
    direction TEXT NOT NULL,           -- up / down / sideways
    target_price_low REAL NOT NULL,
    target_price_high REAL NOT NULL,
    confidence REAL NOT NULL,
    base_price REAL NOT NULL,
    expiry_date TEXT NOT NULL,
    trigger_signals TEXT NOT NULL,     -- JSON
    macro_context TEXT,
    market_environment TEXT NOT NULL,  -- bull / bear / sideways / crisis（需求 11, 13.6）
    key_assumptions TEXT NOT NULL,     -- JSON
    known_risks TEXT NOT NULL,         -- JSON
    status TEXT NOT NULL DEFAULT 'pending',
    event_triggered INTEGER NOT NULL DEFAULT 0,
    event_id TEXT,
    has_conflict INTEGER NOT NULL DEFAULT 0,  -- 短/中/长期方向矛盾标注（需求 11.4）
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

-- ═══════════════════════════════════════════
-- 验证结果表 — 需求 8.3a
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS verification_results (
    verification_id TEXT PRIMARY KEY,
    prediction_id TEXT NOT NULL,
    actual_close_price REAL NOT NULL,
    actual_direction TEXT NOT NULL,
    actual_change_pct REAL NOT NULL,
    direction_correct INTEGER NOT NULL,
    target_hit INTEGER NOT NULL,
    attribution_json TEXT NOT NULL,    -- JSON 含三层归因
    auto_lesson TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    FOREIGN KEY (prediction_id) REFERENCES prediction_records(prediction_id)
);
```

```sql
-- ═══════════════════════════════════════════
-- 经验条目表 — 需求 8.3a, 20.1
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS experience_entries (
    experience_id TEXT PRIMARY KEY,
    prediction_id TEXT NOT NULL,
    dimension TEXT NOT NULL,
    prediction_result TEXT NOT NULL,
    what_worked TEXT NOT NULL,          -- JSON
    what_failed TEXT NOT NULL,          -- JSON
    missed_factors TEXT NOT NULL,       -- JSON 结构体数组
    lesson TEXT NOT NULL,
    applicable_conditions TEXT NOT NULL, -- JSON
    market_environment TEXT NOT NULL,
    weight REAL NOT NULL DEFAULT 1.0,
    decay_rate REAL NOT NULL DEFAULT 0.1,
    status TEXT NOT NULL DEFAULT 'active',
    attributability TEXT NOT NULL DEFAULT 'attributable',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (prediction_id) REFERENCES prediction_records(prediction_id)
);

-- ═══════════════════════════════════════════
-- 经验摘要表（永久保留）— 需求 8.3a
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS experience_summaries (
    summary_id TEXT PRIMARY KEY,
    period_type TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    total_predictions INTEGER NOT NULL,
    direction_accuracy_short REAL,
    direction_accuracy_mid REAL,
    direction_accuracy_long REAL,
    target_hit_rate REAL,
    most_reliable_signals TEXT,        -- JSON
    least_reliable_signals TEXT,       -- JSON
    best_conditions TEXT,              -- JSON
    worst_conditions TEXT,             -- JSON
    core_lessons TEXT NOT NULL,        -- JSON
    created_at TEXT DEFAULT (datetime('now'))
);

-- ═══════════════════════════════════════════
-- 信号可靠性权重表 — 需求 8.3a, 20.3, 20.4
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS signal_reliability (
    signal_name TEXT PRIMARY KEY,
    reliability_weight REAL NOT NULL DEFAULT 1.0,
    last_4w_hit_rate REAL,
    sample_count_4w INTEGER DEFAULT 0,
    sample_count_attributable INTEGER DEFAULT 0,
    consistency_score REAL NOT NULL DEFAULT 1.0,
    updated_at TEXT DEFAULT (datetime('now'))
);
```

```sql
-- ═══════════════════════════════════════════
-- 季度聚合摘要表 — 需求 8.3a
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS quarterly_summaries (
    summary_id TEXT PRIMARY KEY,
    target_code TEXT NOT NULL,
    quarter TEXT NOT NULL,             -- 如 2025Q1
    prediction_count INTEGER NOT NULL,
    direction_accuracy REAL,
    target_hit_rate REAL,
    avg_risk_score REAL,
    avg_opportunity_score REAL,
    created_at TEXT DEFAULT (datetime('now'))
);

-- ═══════════════════════════════════════════
-- 宏观事件表 — 需求 19.8
-- ═══════════════════════════════════════════
CREATE TABLE IF NOT EXISTS macro_events (
    event_id TEXT PRIMARY KEY,
    event_name TEXT NOT NULL,
    event_type TEXT NOT NULL,          -- fed/cpi/nonfarm/pce/other
    scheduled_date TEXT NOT NULL,
    actual_date TEXT,
    status TEXT NOT NULL DEFAULT 'SCHEDULED',
    poll_count INTEGER NOT NULL DEFAULT 0,
    stalled_count INTEGER NOT NULL DEFAULT 0,
    event_triggered_fail_count INTEGER NOT NULL DEFAULT 0,  -- ANALYZING 阶段 event_triggered 流水线累计失败次数，≥3 自动 CLOSED（需求 19.6）
    news_signal_json TEXT,             -- JSON 序列化的 NewsSignal 对象，结构与 NewsSignal 数据类完全对应
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

-- ═══════════════════════════════════════════
-- 索引
-- ═══════════════════════════════════════════
CREATE INDEX IF NOT EXISTS idx_stock_symbol ON price_data_stock(symbol);
CREATE INDEX IF NOT EXISTS idx_stock_timestamp ON price_data_stock(timestamp);
CREATE INDEX IF NOT EXISTS idx_fund_symbol ON price_data_fund(symbol);
CREATE INDEX IF NOT EXISTS idx_fund_timestamp ON price_data_fund(timestamp);
CREATE INDEX IF NOT EXISTS idx_alert_symbol ON alert_history(symbol);
CREATE INDEX IF NOT EXISTS idx_alert_triggered ON alert_history(triggered_at);
CREATE INDEX IF NOT EXISTS idx_alert_risk_type ON alert_history(risk_type);
CREATE INDEX IF NOT EXISTS idx_report_generated ON report_meta(generated_at);
CREATE INDEX IF NOT EXISTS idx_pred_target ON prediction_records(target_code);
CREATE INDEX IF NOT EXISTS idx_pred_batch ON prediction_records(prediction_batch_id);
CREATE INDEX IF NOT EXISTS idx_pred_status ON prediction_records(status);
CREATE INDEX IF NOT EXISTS idx_pred_expiry ON prediction_records(expiry_date);
CREATE INDEX IF NOT EXISTS idx_verify_pred ON verification_results(prediction_id);
CREATE INDEX IF NOT EXISTS idx_exp_pred ON experience_entries(prediction_id);
CREATE INDEX IF NOT EXISTS idx_exp_status ON experience_entries(status);
CREATE INDEX IF NOT EXISTS idx_exp_env ON experience_entries(market_environment);
CREATE INDEX IF NOT EXISTS idx_exp_attr ON experience_entries(attributability);
CREATE INDEX IF NOT EXISTS idx_summary_period ON experience_summaries(period_type);
CREATE INDEX IF NOT EXISTS idx_event_status ON macro_events(status);
CREATE INDEX IF NOT EXISTS idx_event_date ON macro_events(scheduled_date);
```

## 配置类型定义

以下配置类型是 `StrategyConfig` 的子结构，在组件接口中被引用：

```python
@dataclass
class DataSourceConfig:
    """数据源配置，包含各数据源的连接参数和优先级"""
    yahoo_timeout: int = 30
    eastmoney_timeout: int = 30
    akshare_timeout: int = 30
    csv_base_path: str = "data/csv"

@dataclass
class RiskConfig:
    """风险监控配置，包含指标阈值和权重"""
    indicators: dict[str, dict]
    risk_score_weights: dict[str, float]
    alert_level_thresholds: dict[str, list[dict]] | None = None

@dataclass
class PredictionConfig:
    """预测配置，包含时间维度和触发规则"""
    horizons: dict[str, dict[str, int]]
    trigger_rules: dict[str, float]
    target_price: dict
    calendar_mapping: dict[str, str]

@dataclass
class ExperienceConfig:
    """经验模块配置"""
    enabled: bool
    decay_rate: float
    archive_threshold: float
    top_k_relevant: int
    cross_asset_weight_factor: float
    cross_asset_groups: dict[str, list[str]]
    consistency_lookback_n: int
    min_sample_threshold: int

@dataclass
class EventConfig:
    """事件追踪配置"""
    event_type_whitelist: list[str]
    calendar_sources: list[str]

@dataclass
class NewsConfig:
    """新闻采集配置"""
    tavily_api_key: str
    news_signal_default_weight: float

@dataclass
class NotificationConfig:
    """通知渠道配置"""
    channels: dict[str, dict]
```

## Strategy_Config JSON 结构 — 需求 4

```json
{
  "targets": [
    {
      "symbol": "AAPL",
      "name": "Apple Inc.",
      "asset_type": "stock",
      "data_source": "yahoo"
    },
    {
      "symbol": "GLD",
      "name": "SPDR Gold Shares",
      "asset_type": "gold_proxy",
      "data_source": "yahoo"
    },
    {
      "symbol": "110011",
      "name": "易方达中小盘混合",
      "asset_type": "fund",
      "data_source": "eastmoney"
    }
  ],
  "strategies": {
    "moving_average_cross": {
      "enabled": true,
      "short_window": 5,
      "long_window": 20,
      "weight": 0.4,
      "driver_tags": ["rate_driven"]
    },
    "rsi": {
      "enabled": true,
      "period": 14,
      "oversold": 30,
      "overbought": 70,
      "weight": 0.3,
      "driver_tags": ["sentiment_driven"]
    },
    "value_assessment": {
      "enabled": true,
      "pe_threshold": 15,
      "pb_threshold": 1.5,
      "nav_deviation_days": 20,
      "weight": 0.3,
      "driver_tags": ["rate_driven"]
    },
    "nav_deviation": {
      "enabled": true,
      "deviation_days": 20,
      "deviation_threshold_pct": 5.0,
      "weight": 0.2,
      "driver_tags": []
    },
    "cross_market_divergence": {
      "enabled": true,
      "weight": 0.2,
      "driver_tags": ["safe_haven"]
    }
  },
```

```json
  "risk": {
    "indicators": {
      "volatility": {
        "threshold": 0.3,
        "direction": "higher_is_worse",
        "weight": 1.0
      },
      "max_drawdown": {
        "threshold": 0.2,
        "direction": "higher_is_worse",
        "weight": 1.0
      },
      "sharpe_ratio": {
        "threshold": 0.5,
        "direction": "lower_is_worse",
        "weight": 1.0
      },
      "var_95": {
        "threshold": 0.05,
        "direction": "higher_is_worse",
        "confidence": 0.95,
        "rolling_window": 20,
        "weight": 1.0
      },
      "tracking_error": {
        "threshold": 0.02,
        "direction": "higher_is_worse",
        "weight": 0.8,
        "applicable_asset_types": ["fund"]
      }
    },
    "risk_score_weights": {
      "volatility": 1.0,
      "max_drawdown": 1.0,
      "sharpe_ratio": 1.0,
      "var_95": 1.0,
      "tracking_error": 0.8,
      "etf_premium": 0.6,
      "fund_scale_shrink": 0.6,
      "liquidity_proxy": 0.7,
      "divergence_signal": 0.5,
      "bearish_signal_weight": 0.3
    },
    "etf_premium_threshold_pct": 1.5,
    "fund_scale_shrink_threshold_pct": 10.0,
    "liquidity_proxy": {
      "volume_shrink_threshold_pct": 50.0,
      "volatility_expand_threshold_pct": 30.0,
      "volume_lookback_short": 5,
      "volume_lookback_long": 20
    },
    "alert_level_thresholds": {
      "threshold_based": [
        { "level": "low", "min_excess_pct": 0, "max_excess_pct": 25 },
        { "level": "medium", "min_excess_pct": 25, "max_excess_pct": 50 },
        { "level": "high", "min_excess_pct": 50, "max_excess_pct": 100 },
        { "level": "urgent", "min_excess_pct": 100, "max_excess_pct": null }
      ],
      "signal_based": [
        { "level": "low", "min_contribution": 0.0, "max_contribution": 0.25 },
        { "level": "medium", "min_contribution": 0.25, "max_contribution": 0.5 },
        { "level": "high", "min_contribution": 0.5, "max_contribution": 0.75 },
        { "level": "urgent", "min_contribution": 0.75, "max_contribution": 1.0 }
      ]
    }
  },
  "market_pairs": [
    {
      "symbol_a": "GLD",
      "symbol_b": "TLT",
      "rolling_window": 20,
      "baseline_window": 120,
      "trigger_std": 1.5,
      "signal_direction": "bearish"
    }
  ],
```

```json
  "event_windows": [
    {
      "event_name": "FOMC Meeting",
      "expected_date": "2026-03-18",
      "pre_window_days": 3,
      "post_window_days": 2
    }
  ],
  "event_window_factor": 0.8,
  "driver_conflict_factor": 0.85,
  "label_thresholds": {
    "positive": { "min_opp": 70, "max_risk": 30 },
    "watchlist": { "min_opp": 50, "max_risk": 50 },
    "speculative": { "min_opp": 50, "min_risk": 50 },
    "avoid": { "max_opp": 50, "min_risk": 50 }
  },
  "notifications": {
    "channels": {
      "console": { "enabled": true },
      "log_file": { "enabled": true, "path": "logs/alerts.log" },
      "webhook": {
        "enabled": false,
        "url": "",
        "headers": {},
        "timeout": 10
      },
      "telegram": {
        "enabled": false,
        "bot_token": "",
        "chat_id": ""
      },
      "wecom": {
        "enabled": false,
        "webhook_key": ""
      }
    }
  },
  "data_store": {
    "db_path": "data/investment.db",
    "retention_days": 365
  },
  "report": {
    "output_dir": "reports/",
    "invalidation_templates": {}
  },
```

```json
  "prediction": {
    "horizons": {
      "gold_proxy": { "short": 5, "mid": 15, "long": 45 },
      "stock":      { "short": 5, "mid": 20, "long": 60 },
      "fund":       { "short": 10, "mid": 30, "long": 90 },
      "etf":        { "short": 5, "mid": 20, "long": 60 }
    },
    "trigger_rules": {
      "refresh_days": 5,
      "price_breakout_pct": 3.0,
      "direction_threshold": 0.1
    },
    "target_price": {
      "atr_window": 14,
      "time_factors": { "short": 1.5, "mid": 2.5, "long": 4.0 }
    },
    "calendar_mapping": {
      "stock": "NYSE",
      "etf": "NYSE",
      "gold_proxy": "NYSE",
      "fund": "SSE"
    }
  },
  "experience_module": {
    "enabled": true,
    "decay_rate": 0.1,
    "archive_threshold": 0.05,
    "top_k_relevant": 5,
    "cross_asset_weight_factor": 0.6,
    "cross_asset_groups": {},
    "consistency_lookback_n": 10,
    "min_sample_threshold": 5
  },
  "assumption_indicator_mapping": {},
  "market_environment_rules": {
    "trend_slope_bull": 0.005,
    "trend_slope_bear": -0.005,
    "volatility_crisis_multiplier": 2.0,
    "lookback_days": 20
  },
  "news": {
    "tavily_api_key": "",
    "event_type_whitelist": ["fed", "cpi", "nonfarm", "pce"],
    "news_signal_default_weight": 0.3
  }
}
```

## 项目目录结构 — 需求 9

```
investment_risk_skill/
├── pyproject.toml
├── requirements.txt
├── README.md
├── strategy_config.json               # 默认策略配置模板
├── src/
│   └── skill/
│       ├── __init__.py
│       ├── engine.py                   # Skill_Engine 主入口
│       ├── collector.py                # Data_Collector + 适配器
│       ├── analyzer.py                 # Opportunity_Analyzer + 策略
│       ├── risk.py                     # Risk_Monitor
│       ├── dispatcher.py               # Alert_Dispatcher + 通知渠道
│       ├── report.py                   # Report_Generator
│       ├── store.py                    # Data_Store (SQLite)
│       ├── predictor.py                # Prediction_Recorder
│       ├── verifier.py                 # Prediction_Verifier
│       ├── attribution.py              # Attribution_Engine
│       ├── experience.py               # Experience_Accumulator + Loader
│       ├── event_tracker.py            # EventTracker
│       ├── news_collector.py           # NewsCollector
│       ├── macro_context.py            # MacroContextBuilder
│       ├── calendar_util.py            # 交易日历工具
│       ├── models.py                   # 数据模型
│       └── config.py                   # 配置加载与验证
├── tests/
│   ├── test_engine.py
│   ├── test_collector.py
│   ├── test_analyzer.py
│   ├── test_risk.py
│   ├── test_dispatcher.py
│   ├── test_report.py
│   ├── test_store.py
│   ├── test_predictor.py
│   ├── test_verifier.py
│   ├── test_attribution.py
│   ├── test_experience.py
│   ├── test_event_tracker.py
│   ├── test_news_collector.py
│   ├── test_config.py
│   └── test_calendar.py
├── data/                               # SQLite 数据库目录
├── reports/                            # 报告输出目录
├── logs/                               # 日志目录
└── docs/                               # 补充文档
```

## 关键算法（Key Algorithms）

### Opportunity_Score 计算流程 — 需求 2.5

```
输入: signals: list[StrategySignal], asset_type, event_window_active, driver_conflict

1. 筛选 bullish 信号: bullish_signals = [s for s in signals if s.direction == BULLISH]
2. IF 无 bullish 信号: Opportunity_Score = 0，提前返回
3. 原始分 = Σ(s.strength × s.weight) for s in bullish_signals
4. 理论最大分 = Σ(strategy.weight) for strategy in 当前资产类别所有适用策略
   IF 理论最大分 == 0: Opportunity_Score = 0，提前返回（无适用策略）
5. IF event_window_active: 原始分 *= event_window_factor (默认 0.8)
6. IF driver_conflict: 原始分 *= driver_conflict_factor (默认 0.85)
7. Opportunity_Score = clamp((原始分 / 理论最大分) × 100, 0, 100)
```

### Risk_Score 计算流程 — 需求 3.9

```
输入: indicators: dict, signals: list, bearish_signals: list, asset_type

1. 对每个已触发的风险指标/信号计算标准化贡献值 (0.0-1.0):
   a) 阈值类 (波动率/回撤/VaR/夏普/跟踪误差):
      贡献值 = clamp(相对超出幅度 / 100%, 0, 1)
   b) 产品类 (ETF溢价/基金规���缩水):
      贡献值 = clamp(超出阈值幅度比例, 0, 1)
   c) 流动性代理: 贡献值 = max(成交量萎缩幅度, 波动率放大幅度) 映射到 0-1
   d) 跨市场背离: 贡献值 = clamp(偏离σ数 / 触发阈值σ数 / 2, 0, 1)
   e) bearish 信号: 每个信号贡献值 = strength × weight；
      对同一标的的多个 bearish 信号先求和并 clamp 到 1.0，
      再作为一个共享 bearish_signal 槽位参与加权
      预警输出层仅生成一条聚合 RiskAlert，trigger_name = "bearish_signal"

2. IF 无任何触发: Risk_Score = 0，提前返回
3. 加权求和 = Σ(贡献值_i × 配置权重_i)
4. 理论最大风险分 = Σ(当前标的所有适用风险指标/信号的配置权重)
   IF 理论最大风险分 == 0: Risk_Score = 0，提前返回（无适用风险指标/信号）
5. Risk_Score = clamp((加权求和 / 理论最大风险分) × 100, 0, 100)
```

### 预测方向判定 — 需求 11.2

```
输入: signals: list[StrategySignal], dimension

1. 根据 dimension 对信号权重施加维度化系数：
   - short: moving_average_cross/rsi/event/news × 1.2，value_assessment/cross_market_divergence × 0.85
   - mid: 所有信号 × 1.0
   - long: value_assessment/cross_market_divergence/event/news × 1.2，moving_average_cross/rsi × 0.85
2. bullish_strength = Σ(s.strength × adjusted_weight) for s in signals if s.direction == BULLISH
3. bearish_strength = Σ(s.strength × adjusted_weight) for s in signals if s.direction == BEARISH
4. diff = bullish_strength - bearish_strength
5. IF diff > direction_threshold (默认 0.1): direction = UP
6. ELIF diff < -direction_threshold: direction = DOWN
7. ELSE: direction = SIDEWAYS

注：不同维度使用同一组原始信号，但 adjusted_weight 可不同，因此三维度方向可能分化；
这正是需求 11.4 中 has_conflict 的来源。
```

### 置信度计算 — 需求 11.2

```
输入: signals: list[StrategySignal] (仅 Opportunity_Analyzer 产生的信号)

1. 加权分子 = Σ(s.strength × s.reliability_weight) for all signals
2. 加权分母 = Σ(s.reliability_weight) for all signals
3. agreement_factor:
   - 仅单一方向 (全 bullish 或全 bearish): 1.0
   - 同���存在 bullish 和 bearish: 0.6
   - 仅 neutral: 0.85
4. confidence = clamp((加权分子 / 加权分母) × 100 × agreement_factor, 0, 100)
```

### 目标价区间计算 — 需求 11.2

```
输入: base_price, direction, atr, time_factor

1. ATR_ratio = ATR / base_price
   (场外基金: ATR 替换为近 14 日 NAV 日收益率标准差 × base_price)
2. IF direction == UP:
     target_low  = base_price × (1 + ATR_ratio × 0.3)
     target_high = base_price × (1 + ATR_ratio × time_factor)
3. IF direction == DOWN:
     target_low  = base_price × (1 - ATR_ratio × time_factor)
     target_high = base_price × (1 - ATR_ratio × 0.3)
4. IF direction == SIDEWAYS:
     target_low  = base_price × (1 - ATR_ratio × 0.5)
     target_high = base_price × (1 + ATR_ratio × 0.5)
```

### 幅度层归因判定 — 需求 12.4

```
输入: predicted_direction, target_price_low, target_price_high, actual_close

1. target_mid = (target_price_low + target_price_high) / 2
2. deviation_pct = |actual_close - target_mid| / target_mid × 100%
3. IF actual_close ∈ [target_price_low, target_price_high]:
     verdict = magnitude_accurate
4. ELIF deviation_pct ≥ 30%:
     verdict = magnitude_severely_off
5. ELIF predicted_direction == UP:
     IF actual_close > target_high: verdict = magnitude_underestimated
     ELIF actual_close < target_low: verdict = magnitude_overestimated
     ELSE: raise AssertionError("unreachable: step 3 should have caught in-range case")
6. ELIF predicted_direction == DOWN:
     IF actual_close < target_low: verdict = magnitude_underestimated
     ELIF actual_close > target_high: verdict = magnitude_overestimated
     ELSE: raise AssertionError("unreachable: step 3 should have caught in-range case")
7. ELIF predicted_direction == SIDEWAYS:
     verdict = magnitude_deviated
8. ELSE:
     raise AssertionError(f"unknown predicted_direction: {predicted_direction}")
```

### 归因可信度判定 — 需求 20.1

```
输入: actual_change_pct, signal_verdict, assumption_checks, magnitude_verdict, 近60日收益率标准差

1. IF 历史数据 ≥ 20 日 AND |actual_change_pct| > 3 × std_60d:
     attributability = black_swan
     (数据不足 60 日用实际可用天数计算 std；< 20 日跳过此判定，直接进入步骤 2)
     注：数据不足时无法识别 black_swan，这是有意为之的保守策略，避免误判
2. ELIF signal_verdict ∈ {overridden, never_materialized}
     AND 所有 assumption_checks.held == false
     AND magnitude_verdict == severely_off:
     attributability = noise
3. ELSE:
     attributability = attributable
```

### 经验权重衰减 — 需求 13.2

```
月度整理时批量执行:
  decayed_weight = weight × (1 - decay_rate) ^ 1  // 每月衰减一次
  IF decayed_weight ≤ 0.05: status = archived

Experience_Loader 检索时实时计算:
  elapsed_months = (当前日期 - created_at) 的月数
  effective_weight = weight × (1 - decay_rate) ^ elapsed_months
  // 不回写数据库
```

### 跨市场背离检测 — 需求 16.1-16.3

```
输入: Market_Pair(symbol_a, symbol_b, rolling_window, baseline_window, trigger_std)

1. 计算 symbol_a 和 symbol_b 近 rolling_window 日收益率的皮尔逊相关系数 → current_corr
2. 计算近 baseline_window 日滚动相关系数的历史均值 → hist_mean
3. 计算近 baseline_window 日滚动相关系数的标准差 → hist_std
4. deviation_std = |current_corr - hist_mean| / hist_std
5. IF deviation_std ≥ trigger_std:
     IF current_corr < hist_mean: direction = correlation_drop
     ELSE: direction = correlation_spike
     触发 Divergence_Signal
6. 标准化风险贡献值 = clamp(deviation_std / (trigger_std × 2), 0, 1)
```

### 事件生命周期状态机 — 需求 19.1

```
正常流转:
  SCHEDULED → CONFIRMED → IMMINENT → POLLING → ANALYZING → CLOSED
  (距发布>7天)  (≤7天)    (前一天)   (发布日)  (获取新闻)  (分析完成)

异常流转:
  POLLING → STALLED (poll_count ≥ 3)
  STALLED → POLLING (下次执行自动重置 poll_count=0)
  STALLED → CLOSED  (stalled_count ≥ 2，即累计轮询 6 次)
  ANALYZING → CLOSED (event_triggered_fail_count ≥ 3，需求 19.6)
  CONFIRMED → RESCHEDULED (发现日期变更)
  RESCHEDULED → SCHEDULED / CONFIRMED / POLLING (根据新日期距离)
  任意状态 → CLOSED (用户手动 --close-event)

event_triggered 执行语义:
  NewsSignal 注入完成后，SE 记录一次独立的 event_triggered 执行请求
  当前主流水线正常结束后，在同一次 run() 调用的尾部顺序启动该独立执行
  event_triggered 成功后，SE 必须调用 EventTracker.complete_event_triggered(event_id)
  将事件从 ANALYZING 推进为 CLOSED
  event_triggered 模式自身不得再次登记新的 event_triggered 请求；
  同一 event_id 未 CLOSED 前重复检测到待触发条件时只保留一条请求
  不允许在当前执行栈内同步嵌套调用第二次 _run_pipeline
```

### 信号可靠性权重更新 — 需求 14.2, 20.2-20.4

```
周度整理时执行:

1. 对每个信号 S:
   a) 统计近 4 周 attributable 条目中 S 参与的预测命中率 → hit_rate_4w
   b) 统计 attributable 总样本数 → sample_count_attributable
   c) 计算 consistency_score:
      取近 N 次(默认10) attributable 归因中 S 的信号层枚举值
      consistency_score = 最高频枚举值次数 / 总次数
      IF attributable 样本 < 5: consistency_score = 1.0 (不更新)
   d) 更新 reliability_weight:
      IF sample_count_attributable < 5: reliability_weight ≤ 1.0 (不放大)
      IF consistency_score < 0.4: reliability_weight ≤ 1.0 (不放大)
      OTHERWISE: reliability_weight = clamp(基于 hit_rate_4w 计算, 0.1, 2.0)
```

## 错误处理（Error Handling）

### 数据采集层 — 需求 1

| 错误场景 | 处理策略 |
|---------|---------|
| Yahoo Finance 连接失败 | 记录错误日志，标的为场外基金时不影响（使用 eastmoney） |
| 天天基金数据源不可用 | 自动切换至 AkShare 备用数据源（需求 1.5） |
| 所有数据源均不可用 | 返回明确错误信息，包含失败原因和建议操作（需求 1.6） |
| 数据格式异常 | 跳过异常记录，记录警告日志，继续处理其余数据 |
| API 频率限制 | 间隔 1-2 秒/请求，触发限制时等待后重试 |

### 策略分析层 — 需求 2

| 错误场景 | 处理策略 |
|---------|---------|
| Strategy_Config 语法错误 | 返回所有验证错误列表，含字段路径和修正建议（需求 2.7） |
| 策略与资产类别不兼容 | 跳过该策略并记录警告日志（需求 2.4） |
| 单个策略执行异常 | 捕获异常，记录失败状态，继续执行其余策略 |
| 历史数据不足以计算指标 | 跳过该指标，在结果中标注数据不足原因 |
| Market_Pair 数据不足 | 跳过该背离检测，记录警告日志（需求 16.5） |

### 风险监控与预警层 — 需求 3, 6

| 错误场景 | 处理策略 |
|---------|---------|
| 风险指标计算异常 | 捕获异常，记录错误日志，跳过该指标 |
| 预警通知发送失败 | 指数退避重试 3 次（5s/15s/30s），仍失败则持久化到本地日志（需求 3.7） |
| 通知渠道配置缺失 | 启动时验证，跳过配置不完整的渠道并记录警告 |
| AkShare ETF 溢价数据采集失败 | 记录警告日志，跳过该标的溢价监控（需求 17.1） |

### 预测与经验学习层 — 需求 11-14, 20

| 错误场景 | 处理策略 |
|---------|---------|
| 到期日价格数据不可用 | 推迟验证至下一有效交易日，报告中注明原因（需求 11.9） |
| 交易日历数据缺失 | 降级为自然日计算，记录警告日志 |
| 经验检索无结果（冷启动） | 返回空列表，预测正常生成，报告注明"暂无历史经验参考" |
| 权重衰减计算异常 | 跳过本次衰减，记录错误日志，下次整理时重试 |
| 历史数据不足 60 日（black_swan 判定） | 使用实际可用天数（≥20日），<20日跳过判定（需求 20.1） |
| 季度归档删除失败 | 保留原始记录，记录错误日志，下次归档重试 |

### 事件与新闻层 — 需求 19

| 错误场景 | 处理策略 |
|---------|---------|
| 事件日历数据源不可用 | 保持现有记录不变，回退到静态 Event_Window（需求 19.2c） |
| 新闻采集失败 | poll_count++，≥3 次 → STALLED，累计 2 次 STALLED → CLOSED（需求 19.4） |
| Tavily API Key 未配置 | 使用免费 tier，启动时输出提示日志（需求 19.7） |
| event_triggered 流水线失败 | 保持 ANALYZING 状态，下次执行重试，累计 3 次失败 → CLOSED（需求 19.6） |
| tidy_weekly 中事件日历同步失败 | 保持现有事件记录不变，记录 warning，继续执行周度统计与权重更新（需求 19.2c） |

### 数据持久化层 — 需求 8

| 错误场景 | 处理策略 |
|---------|---------|
| 数据库文件不存在 | 自动创建数据库并初始化所有表结构（需求 8.6） |
| SQLite 写入冲突 | 使用 UPSERT（INSERT OR REPLACE）避免重复键冲突 |
| 报告元数据与文件不一致 | 记录警告日志，清理两侧保持一致性（需求 8.8） |
| 用户配置保留周期低于最小下限 | 输出警告日志，自动使用最小下限值（需求 8.7） |
| 磁盘空间不足 | 捕获 IOError，记录错误日志，返回失败结果 |

### 流水线层 — 需求 9, 10

| 错误场景 | 处理策略 |
|---------|---------|
| 任一阶段执行失败 | 中止后续阶段，返回 PipelineResult(success=False, failed_stage=...)（需求 9.5） |
| Python 版本低于 3.10 | 启动时检查，输出不兼容提示并 sys.exit(1)（需求 10.5） |

### 全局错误处理原则

1. 所有异常使用 Python 标准 logging 模块记录，日志级别：DEBUG/INFO/WARNING/ERROR/CRITICAL
2. 外部 API 调用统一设置超时（默认 30 秒）
3. 不吞没异常——所有 catch 块必须记录日志或向上传播
4. 流水线级别的错误导致中止；模块内部的错误尽量降级处理，不影响其他模块

## 正确性属性（Correctness Properties）

*属性（Property）是指在系统所有合法执行路径中都应成立的特征或行为——本质上是对系统应做之事的形式化陈述。*

### Property 1: 数据源适配器路由

*For any* InvestmentTarget，根据其 asset_type 和 data_source 字段，Data_Collector 应选择正确的数据源适配器：stock/etf/gold_proxy + yahoo → YahooFinanceAdapter，fund + eastmoney → EastmoneyAdapter，fund + akshare → AkShareAdapter，任意 + csv → CSVAdapter，任意 + manual → ManualInputAdapter。

**Validates: 需求 1.1, 1.3, 1.5**

### Property 2: 数据标准化格式一致性

*For any* 来自任意数据源的原始数据记录，经 Data_Collector 标准化后：股票/ETF/黄金代理标的输出的 StockPriceRecord 应包含所有必需字段（symbol、asset_type、timestamp、open、high、low、close、volume）；场外基金输出的 FundPriceRecord 应包含所有必需字段（symbol、asset_type、timestamp、nav、acc_nav、daily_return_pct）。

**Validates: 需求 1.2, 8.3**

### Property 3: 价格数据持久化往返

*For any* 合法的 StockPriceRecord 或 FundPriceRecord 列表，写入 Data_Store 后再按相同的 symbol、asset_type 和时间范围查询，应返回与写入数据等价的记录集合。

**Validates: 需求 1.7, 8.3**

### Property 4: Opportunity_Score 计算

*For any* 一组 StrategySignal，Opportunity_Score 的计算结果应满足：仅 bullish 信号参与计算；原始分 = Σ(bullish.strength × bullish.weight)；理论最大分 = Σ(当前资产类别所有适用策略的 weight)；event_window 和 driver_conflict 折扣依次应用；最终结果 clamp 到 [0, 100]；无 bullish 信号时为 0。

**Validates: 需求 2.5**

### Property 5: bearish 信号传递完整性

*For any* Opportunity_Analyzer 产生的 bearish 方向 StrategySignal，该信号应被完整传递给 Risk_Monitor，且其标准化风险贡献值 = strength × weight。

**Validates: 需求 2.5, 3.2, 3.9e**

### Property 6: 综合判断标签一致性

*For any* Opportunity_Score 和 Risk_Score 的组合，生成的综合判断标签应严格匹配需求 2.8 的默认规则或 Strategy_Config 中用户自定义的阈值规则，且标签集合为 {positive, watchlist, speculative, avoid, neutral} 之一。

**Validates: 需求 2.8**

### Property 7: 策略执行审计追溯

*For any* 分析执行过程中配置的 N 个策略，执行完成后应记录恰好 N 条策略执行状态记录，每条记录包含策略名称和执行状态。

**Validates: 需求 2.6**

### Property 8: 配置验证错误报告

*For any* Strategy_Config 输入，验证函数要么返回空错误列表（配置合法），要么返回非空错误列表，其中每个 ValidationError 都包含非空的 field_path 和 message 字段。对于任意缺失必需字段或类型不合法的配置，错误列表不应为空。

**Validates: 需求 4.2, 4.3**

### Property 9: 预警级别判定

*For any* 阈值类风险指标（current_value、threshold > 0、direction），预警级别应按需求 3.6A 规则判定；*For any* 非阈值类风险信号（标准化贡献值 0.0-1.0），预警级别应按需求 3.6B 规则判定。两类判定互不混用。

**Validates: 需求 3.6**

### Property 10: 预警通知载荷完整性

*For any* RiskAlert，生成的 AlertPayload 应包含所有必需字段：alert_type、target、trigger_name、current_value、threshold（可为 null）、level、risk_type、event_context、timestamp（ISO 8601 格式）。

**Validates: 需求 3.5, 6.2**

### Property 11: 预警记录持久化字段一致性

*For any* RiskAlert，持久化到 Data_Store 后，记录应包含 trigger_name（非 indicator）、risk_type、event_context 字段，且字段名与通知协议（需求 6.2）一致。

**Validates: 需求 3.8, 6.2**

### Property 12: Risk_Score 计算

*For any* 已触发的风险指标和风险信号集合，Risk_Score 应满足：各贡献值标准化到 [0, 1]；加权求和使用 risk_score_weights 配置；理论最大风险分 = Σ(当前标的所有适用风险指标/信号的配置权重)；最终结果 clamp 到 [0, 100]；无触发时为 0；与 Opportunity_Score 独立，不相互抵消。

**Validates: 需求 3.9**

### Property 13: UPSERT 幂等性

*For any* StockPriceRecord 或 FundPriceRecord，对同一条记录（相同 symbol + timestamp）执行两次 upsert 操作后，数据库中应仅存在一条记录，且字段值与最后一次写入一致。

**Validates: 需求 8.3**

### Property 14: 历史数据查询过滤

*For any* Data_Store 中的价格记录集合，按 symbol 和时间范围 [start, end] 查询时，返回的所有记录应满足：record.symbol == 查询 symbol 且 start ≤ record.timestamp ≤ end。

**Validates: 需求 8.5**

### Property 15: 数据清理保留周期

*For any* Data_Store 中的记录集合和保留天数 retention_days，执行 cleanup 后，所有时间戳早于 (当前时间 - retention_days) 的历史价格、预警记录和报告元数据应被删除，保留周期内的记录应保持不变。PredictionRecord、VerificationResult、ExperienceEntry 不受此清理影响。

**Validates: 需求 8.7, 8.8**

### Property 16: 报告包含所有标的分析小节

*For any* 包含 N 个 InvestmentTarget 的分析结果，生成的 Markdown 报告应包含恰好 N 个独立的标的分析小节，每个小节包含对应标的的 symbol。

**Validates: 需求 5.3**

### Property 17: 报告时间戳与版本号格式

*For any* 生成的报告，应包含合法的 ISO 8601 格式时间戳和符合 YYYYMMDD-HHMMSS-序列号 格式的数据快照版本号。

**Validates: 需求 5.5**

### Property 18: 多渠道并行分发

*For any* 包含 N 个已启用通知渠道的配置，当预警触发时，Alert_Dispatcher 应尝试向所有 N 个渠道发送通知。

**Validates: 需求 6.6**

### Property 19: 流水线阶段失败中止

*For any* 流水线执行中四个核心阶段（DATA_COLLECTION → OPPORTUNITY_ANALYSIS → RISK_MONITORING → REPORT_GENERATION）中第 K 阶段发生失败，第 K+1 至最后阶段不应被执行，且 PipelineResult 应标识 failed_stage 为第 K 阶段并包含错误信息。辅助子步骤（EVENT_CHECK、LABEL_ASSIGNMENT、PREDICTION_RECORDING）失败仅记录日志，不中止流水线。

**Validates: 需求 9.5**

### Property 20: 预测触发条件互斥性

*For any* 标的在同一天，Prediction_Recorder 应最多生成一批新预测记录（同一 prediction_batch_id 下恰好 3 条记录，分别对应 short/mid/long 三个维度）。若同一天多个触发条件同时满足，应合并为单次预测生成，不应产生多个 batch。同一 batch 内三条记录的 prediction_batch_id、target_code、base_price、trigger_signals、macro_context、key_assumptions、known_risks、event_triggered、event_id、has_conflict 字段值应完全一致。

**Validates: 需求 11.1**

### Property 21: 预测到期日交易日对齐

*For any* 预测记录，其各维度的 expiry_date 均应为有效交易日（非周末、非节假日），且距 created_at 的交易日间隔分别等于配置的 short_days、mid_days、long_days。交易日历按资产类别区分：美股/黄金 → NYSE，场外基金 → SSE。

**Validates: 需求 11.3**

### Property 22: 预测方向矛盾标注

*For any* PredictionRecord 的短/中/长期三个维度，若存在任意两个不同的非 sideways 方向值（即一个 UP、一个 DOWN），则 has_conflict 应为 true；若三者方向一致或差异仅涉及 sideways（如 UP/UP/SIDEWAYS 或 DOWN/SIDEWAYS/SIDEWAYS），has_conflict 应为 false。sideways 不参与冲突判定。

**Validates: 需求 11.4**

### Property 23: 验证覆盖所有到期预测

*For any* verification 模式执行日期 D，执行完成后，所有 expiry_date ≤ D 且执行前 status == pending 的预测记录，其 status 应变更为 verified（价格数据可用时）或保持 pending 并记录推迟原因（价格数据不可用时）。

**Validates: 需求 11.5, 11.9**

### Property 24: 归因三层完整性

*For any* VerificationResult，其 attribution_json 应同时包含非空的信号层归因、假设层归因（长度等于对应 PredictionRecord 的 key_assumptions 长度）、幅度层归因，三层缺一不可。

**Validates: 需求 11.7, 12.1**

### Property 25: what_worked / what_failed 填充规则

*For any* ExperienceEntry，what_worked 应包含信号层归因中 signals_held 和 signals_expired_trend_continued 的信号；what_failed 应包含 signals_reversed_early、signals_never_materialized 和 signals_overridden 的信号。direction_correct=true 且 what_worked 为空时回退为全部触发信号；direction_correct=false 且 what_failed 为空时回退为全部触发信号。

**Validates: 需求 12.6**

### Property 26: 经验权重衰减单调性

*For any* ExperienceEntry，经过 N 次月度衰减后，其 weight 应等于 initial_weight × (1 - decay_rate)^N，且 weight 值应单调递减，永远不会因衰减操作而增大。当 weight ≤ 0.05 时，status 应变更为 archived。

**Validates: 需求 13.2**

### Property 26A: active 超过 3 年强制归档

*For any* ExperienceEntry，若 status == active 且创建时间早于当前时间 3 个自然年，季度归档执行后其 status 必须变更为 archived；该规则独立于 weight 衰减阈值，不能因 weight 仍高于 archive_threshold 而跳过。

**Validates: 需求 14.5**

### Property 27: 跨资产经验迁移权重折扣

*For any* 通过跨资产迁移检索到的 ExperienceEntry，其在当前预测上下文中的有效权重应等于原始 weight × cross_asset_weight_factor（默认 0.6），且有效权重不应超过原始权重。

**Validates: 需求 13.4**

### Property 28: ExperienceSummary 永不清理

*For any* ExperienceSummary 记录，在任何清理、归档、季度整理操作执行后，该记录应仍然存在于 Data_Store 中，不应被任何自动清理流程删除。

**Validates: 需求 13.7, 14.5**

### Property 29: 驱动冲突判定

*For any* 同一标的的已触发信号集合，driver_conflict 为 true 当且仅当存在两个信号满足：direction 相反（一个 bullish、一个 bearish）且 Driver_Tag 集合无交集。仅 Driver_Tag 不同但 direction 相同不构成冲突。

**Validates: 需求 15.5**

### Property 30: Event_Window 合并规则

*For any* 同时存在于静态配置和 macro_events 表中的事件（按 event_name 匹配），合并后应以静态配置的窗口参数为准。仅存在于 macro_events 中的事件应使用全局默认窗口参数。

**Validates: 需求 15.2**

### Property 31: 跨市场背离标准化贡献值

*For any* Divergence_Signal，其标准化风险贡献值应等于 clamp(deviation_std / (trigger_std × 2), 0, 1)，即触发阈值的 2 倍偏离才映射为 1.0。

**Validates: 需求 3.9d, 16.4**

### Property 32: 场外基金风险检测排除规则

*For any* asset_type 为 fund 的标的，Risk_Monitor 应跳过 ETF 溢价监控和流动性代理风险检测，仅执行基金规模缩水预警和价格类风险指标计算。

**Validates: 需求 17.5**

### Property 33: 归因可信度分类正确性

*For any* ExperienceEntry，attributability 判定应严格遵循需求 20.1 的优先级：(1) |actual_change_pct| > 3 × std_60d → black_swan；(2) 三层归因均无明确解释 → noise；(3) 其余 → attributable。noise 和 black_swan 条目不参与 signal_reliability 权重更新。

**Validates: 需求 20.1, 20.2**

### Property 34: consistency_score 计算与约束

*For any* 信号的 consistency_score，应等于近 N 次 attributable 归因中最高频信号层枚举值的占比。attributable 样本 < 5 时保持默认 1.0。consistency_score < 0.4 时 reliability_weight 上限限制为 1.0。

**Validates: 需求 20.3**

### Property 35: 最小样本门槛约束

*For any* 信号，当其 sample_count_attributable < 5 时，reliability_weight 不得超过 1.0（不得放大）。仅当 sample_count_attributable ≥ 5 时方可突破 1.0 上限（最高 2.0）。

**Validates: 需求 20.4**

### Property 36: auto_lesson 免责前缀

*For any* attributability 为 noise 或 black_swan 的 ExperienceEntry，其 auto_lesson 文本应以"【归因可信度：{attributability}】"免责前缀开头。attributable 条目的 auto_lesson 不含此前缀。

**Validates: 需求 20.6**

### Property 37: 事件状态机合法流转

*For any* MacroEvent，其 status 流转应严格遵循需求 19.1 定义的状态机。不允许出现未定义的状态跳转（如 SCHEDULED 直接到 ANALYZING）。STALLED 恢复时 poll_count 重置为 0。stalled_count ≥ 2 时强制 CLOSED。

**Validates: 需求 19.1, 19.4**

### Property 38: NewsSignal 生命周期

*For any* NewsSignal，其有效期为事件发布日起至事件状态置为 CLOSED 为止。CLOSED 后该 NewsSignal 不再参与 Opportunity_Score 计算。

**Validates: 需求 19.5**

### Property 39: PredictionRecord 最小保留周期保护

*For any* retention 配置输入，PredictionRecord 的有效保留策略不得低于 180 个自然天；即使统一 retention_days 配置更小，系统仍须保持 PredictionRecord 至少满足 180 天下限，且 maintenance 模式不得提前删除 pending/verified PredictionRecord。

**Validates: 需求 8.7**

### Property 40: 用户自定义预警分档优先级

*For any* Risk_Monitor 预警级别判定，当 Strategy_Config.risk.alert_level_thresholds 配置了合法的 threshold_based 或 signal_based 分档时，对应类型的预警级别必须严格按用户配置区间判定；仅在该组配置缺失时才回退到默认分档。

**Validates: 需求 3.6**

### Property 41: event_triggered 独立执行

*For any* 由 NewsSignal 注入触发的 event_triggered 流水线，其执行必须作为当前主流水线完成后的独立运行发生；在单次 _run_pipeline 调用期间，不允许出现嵌套的第二次完整流水线执行。

**Validates: 需求 19.6**

### Property 42: 三维度方向可分化但可复现

*For any* 同一批次预测记录，short/mid/long 三个维度必须基于同一组原始触发信号生成，但允许因 dimension-specific adjusted_weight 不同而得到不同 direction；在给定相同 signals、dimension 和配置时，方向计算结果必须确定且可复现。

**Validates: 需求 11.2, 11.4**

### Property 43: 自定义预警分档区间合法性

*For any* Strategy_Config.risk.alert_level_thresholds，若配置存在，则同组区间必须按 level 严格有序、无重叠、覆盖从最小值到最大值；threshold_based 使用 min_excess_pct/max_excess_pct，signal_based 使用 min_contribution/max_contribution。任一组配置非法时，该组必须整体回退到默认规则并记录校验错误。

**Validates: 需求 3.6, 4.2**

### Property 44: bearish 信号聚合槽位唯一性

*For any* 单一标的的多个 bearish StrategySignal，Risk_Monitor 必须先将其标准化贡献值求和并 clamp 到 1.0，再以一个共享的 bearish_signal_weight 槽位参与加权求和；理论最大风险分中不得因 bearish 信号数量增加而重复累加多个 bearish_signal_weight。

**Validates: 需求 3.9**

### Property 45: signal overall_verdict 聚合一致性

*For any* SignalAttribution，overall_verdict 必须由 per_signal verdict 按设计文档规定的聚合优先级确定，且 Attributability 的 noise 判定仅依赖 overall_verdict，不要求全部 per_signal verdict 完全相同。

**Validates: 需求 12.2, 20.1**

### Property 46: event_triggered 防重复登记

*For any* MacroEvent，在其状态为 ANALYZING 且尚未 CLOSED 时，系统至多保留一个待处理的 event_triggered 请求；event_triggered 模式执行期间不得再次为同一 event_id 登记新的 event_triggered 请求。

**Validates: 需求 19.6**

### Property 47: bearish 预警单条聚合输出

*For any* 单一标的的多个 bearish StrategySignal，预警输出层必须聚合为一条 trigger_name = "bearish_signal" 的 RiskAlert；信号明细可作为上下文字段附带，但不得拆成多条重复 price 风险预警。

**Validates: 需求 3.5, 3.9**

### Property 48: 周度/季度摘要持久化链路完整

*For any* run_weekly_tidy 或 run_quarterly_archive 的执行结果，若结果对象中的 weekly_summary 或 quarterly_summary 非空，则 Skill_Engine 必须调用 Data_Store.save_experience_summary() 持久化该摘要；若为空，则不得生成空摘要记录。

**Validates: 需求 13.7, 14.2, 14.4**

## 测试策略（Testing Strategy）

### 测试框架与工具

- 测试框架：**pytest**
- 属性测试库：**Hypothesis**（Python 属性测试标准库）
- 覆盖率工具：**pytest-cov**
- Mock 工具：**unittest.mock**（标准库）

### 双轨测试方法

本项目采用单元测试与属性测试互补的双轨策略：

- **单元测试**：验证具体示例、边界条件、错误处理路径
- **属性测试**：验证跨所有输入的通用属性，使用 Hypothesis 生成随机输入

### 属性测试配置要求

- 每个属性测试最少运行 **100 次迭代**（`@settings(max_examples=100)`）
- 每个属性测试必须以注释引用设计文档中的属性编号
- 标签格式：`# Feature: investment_risk_skill, Property {N}: {property_text}`
- 每个正确性属性由**单个**属性测试实现

### 单元测试覆盖范围

| 模块 | 单元测试重点 |
|------|------------|
| Data_Collector | 数据源连接失败回退（1.4）、天天基金→AkShare 切换（1.5）、所有数据源不可用错误信息（1.6）、场外基金数据时效性标注（1.8）、黄金口径标注（1.9） |
| Opportunity_Analyzer | 五种策略类型可执行（2.3）、资产类别兼容性跳过（2.4）、配置语法错误（2.7）、综合判断标签（2.8）、Event_Window 折扣（15.3）、驱动冲突标注（15.5） |
| Risk_Monitor | 风险指标计算（3.3）、预警重试机制（3.7）、ETF 溢价监控（17.1）、流动性代理检测（17.3）、场外基金排除规则（17.5） |
| Alert_Dispatcher | 五种通知渠道可实例化（6.1）、Webhook JSON 载荷字段（6.2）、多渠道并行（6.6） |
| Report_Generator | Signal_Explanation 生成（18.1, 18.2）、摘要章节结构（18.3）、经验参考章节（13.5, 20.5）、报告保存路径（5.4） |
| Prediction_Recorder | 信号未变化时不生成新预测（11.1a）、保底刷新触发（11.1b）、价格突破触发（11.1c）、矛盾方向标注（11.4）、场外基金 ATR 替代（11.2） |
| Prediction_Verifier | 价格不可用时推迟验证（11.9）、三层归因均非空（11.7）、auto_lesson 不含主观评价 |
| Attribution_Engine | 信号层五种枚举值（12.2）、假设层映射规则（12.3）、幅度层分档（12.4）、black_swan 判定（20.1a）、noise 判定（20.1b）、免责前缀（20.6） |
| Experience_Accumulator | 权重衰减单调性（13.2）、archived 阈值触发（13.2）、月度整理生成 ExperienceSummary（14.3）、ExperienceSummary 不被清理（13.7）、consistency_score 计算（20.3）、最小样本门槛（20.4） |
| Experience_Loader | 冷启动返回空列表（13.3）、跨资产权重折扣 0.6（13.4）、top_k 限制生效、未配置映射时禁用迁移（13.4） |
| EventTracker | 状态机流转（19.1）、STALLED 恢复（19.4）、RESCHEDULED 回退（19.1）、手动关闭（19.4）、事件类型白名单（19.9） |
| Data_Store | 数据库自动创建（8.6）、保留周期最小下限（8.7）、报告元数据一致性清理（8.8） |
| Skill_Engine | 流水线顺序执行（9.4）、Python 版本检查（10.5）、执行模式分发（7.3） |
| Calendar | 交易日计算排除周末、NYSE/SSE 日历区分（11.3） |

### 属性测试覆盖范围

| Property | 测试描述 | Hypothesis 策略 |
|----------|---------|----------------|
| Property 1 | 数据源适配器路由 | 生成随机 asset_type + data_source 组合，验证适配器选择 |
| Property 2 | 数据标准化格式 | 生成随机原始数据，验证 StockPriceRecord/FundPriceRecord 字段完整性 |
| Property 3 | 价格数据持久化往返 | 生成随机价格记录列表，写入后读取验证等价 |
| Property 4 | Opportunity_Score 计算 | 生成随机 signals + asset_type + event/conflict 状态，验证公式和范围 |
| Property 5 | bearish 信号传递完整性 | 生成随机 bearish 信号，验证传递到 Risk_Monitor 且贡献值正确 |
| Property 6 | 综合判断标签一致性 | 生成随机 opp_score + risk_score，验证标签匹配规则 |
| Property 7 | 策略执行审计追溯 | 生成随机策略数量 N，验证记录条数 = N |
| Property 8 | 配置验证错误报告 | 生成随机合法/非法配置，验证验证结果一致性 |
| Property 9 | 预警级别判定 | 生成随机 (current, threshold, direction, is_threshold_based)，验证级别分档 |
| Property 10 | 预警通知载荷完整性 | 生成随机 RiskAlert，验证 AlertPayload 字段含 trigger_name/risk_type/event_context |
| Property 11 | 预警记录持久化字段一致性 | 生成随机 RiskAlert，写入后验证字段名一致 |
| Property 12 | Risk_Score 计算 | 生成随机风险指标/信号集合，验证公式和范围 |
| Property 13 | UPSERT 幂等性 | 生成随机价格记录，双次写入验证唯一性 |
| Property 14 | 历史数据查询过滤 | 生成随机记录和查询范围，验证过滤正确性 |
| Property 15 | 数据清理保留周期 | 生成随机时间戳记录和保留天数，验证清理正确性（不清理预测/经验） |
| Property 16 | 报告标的分析小节 | 生成随机 N 个标的，验证报告包含 N 个小节 |
| Property 17 | 报告时间戳与版本号 | 生成随机报告，验证格式匹配 |
| Property 18 | 多渠道并行分发 | 生成随机 N 个启用渠道，验证分发次数 = N |
| Property 19 | 流水线阶段失败中止 | 生成随机失败阶段 K，验证 K+1 后不执行 |
| Property 20 | 预测触发条件互斥性 | 生成随机多触发条件组合，验证同日最多一条预测记录 |
| Property 21 | 预测到期日交易日对齐 | 生成随机 report_date 和 horizon_days，验证 due_date 为有效交易日 |
| Property 22 | 预测方向矛盾标注 | 生成随机三维度方向组合，验证 has_conflict 判定逻辑 |
| Property 23 | 验证覆盖所有到期预测 | 生成随机 pending 预测集合，执行验证后检查无遗漏 |
| Property 24 | 归因三层完整性 | 生成随机 VerificationResult，验证三层归因字段均非空 |
| Property 25 | what_worked/what_failed 填充 | 生成随机归因结果，验证填充规则和回退逻辑 |
| Property 26 | 经验权重衰减单调性 | 生成随机初始权重和衰减次数，验证衰减公式和 archived 阈值 |
| Property 27 | 跨资产经验迁移权重折扣 | 生成随机 ExperienceEntry，验证迁移后有效权重 = weight × 0.6 |
| Property 28 | ExperienceSummary 永不清理 | 生成随机清理操作序列，验证 ExperienceSummary 始终存在 |
| Property 29 | 驱动冲突判定 | 生成随机信号对（方向+Driver_Tag），验证冲突判定逻辑 |
| Property 30 | Event_Window 合并规则 | 生成随机静态+动态事件组合，验证合并优先级 |
| Property 31 | 跨市场背离标准化贡献值 | 生成随机 deviation_std 和 trigger_std，验证贡献值公式 |
| Property 32 | 场外基金风险检测排除 | 生成随机 fund 标的，验证跳过 ETF 溢价和流动性检测 |
| Property 33 | 归因可信度分类 | 生成随机归因结果+actual_change_pct，验证 attributability 判定优先级 |
| Property 34 | consistency_score 计算 | 生成随机归因历史序列，验证计算规则和 < 5 样本默认值 |
| Property 35 | 最小样本门槛约束 | 生成随机 sample_count，验证 < 5 时 reliability_weight ≤ 1.0 |
| Property 36 | auto_lesson 免责前缀 | 生成随机 attributability，验证 noise/black_swan 含前缀 |
| Property 37 | 事件状态机合法流转 | 生成随机状态转换序列，验证仅允许合法流转 |
| Property 38 | NewsSignal 生命周期 | 生成随机事件状态变化，验证 CLOSED 后信号不参与计算 |
| Property 39 | PredictionRecord 最小保留周期保护 | 生成随机 retention_days 配置，验证 PredictionRecord 保留 ≥ 180 天 |
| Property 40 | 用户自定义预警分档优先级 | 生成随机自定义阈值配置，验证优先使用用户配置 |
| Property 41 | event_triggered 独立执行 | 验证 event_triggered 不在 _run_pipeline 内嵌套调用 |
| Property 42 | 三维度方向可分化但可复现 | 生成随机信号集合，验证相同输入产生相同维度方向 |
| Property 43 | 自定义预警分档区间合法性 | 生成随机分档配置，验证区间有序、无重叠、覆盖完整 |
| Property 44 | bearish 信号聚合槽位唯一性 | 生成随机多个 bearish 信号，验证理论最大风险分中仅一个槽位 |
| Property 45 | signal overall_verdict 聚合一致性 | 生成随机 per_signal verdict，验证 overall_verdict 聚合规则 |
| Property 46 | event_triggered 防重复登记 | 生成随机 event_triggered 请求序列，验证同一 event_id 最多一个待处理请求 |
| Property 47 | bearish 预警单条聚合输出 | 生成随机多个 bearish 信号，验证输出仅一条 RiskAlert |
| Property 48 | 周度/季度摘要持久化链路完整 | 生成随机整理结果，验证非空 summary 必须持久化 |

### 集成测试策略

除单元测试和属性测试外，需补充以下端到端集成测试：

**Smoke Test 1: 完整流水线正常执行**
- 配置 2 个标的（1 股票 + 1 基金）
- 模拟数据采集成功
- 验证四阶段顺序执行
- 验证生成报告文件

**Smoke Test 2: 预测验证完整周期**
- 生成预测记录
- 模拟到期日到达
- 执行 verification 模式
- 验证归因和经验沉淀

**Smoke Test 3: 事件驱动流水线**
- 模拟事件状态推进到 POLLING
- 模拟新闻采集成功
- 验证 event_triggered 独立执行
- 验证事件状态推进到 CLOSED

## 附录：配置示例补充

### DriverTag 使用示例

```json
{
  "strategies": {
    "moving_average_cross": {
      "driver_tags": ["rate_driven"]
    },
    "cross_market_divergence": {
      "driver_tags": ["safe_haven", "supply_demand"]
    }
  }
}
```

### 完整配置类层次结构

```
StrategyConfig (根配置)
├── targets: list[InvestmentTarget]
├── strategies: dict (策略配置)
├── risk: RiskConfig
├── market_pairs: list[MarketPair]
├── event_windows: list[EventWindow]
├── notifications: NotificationConfig
├── data_store: DataStoreConfig
├── report: ReportConfig
├── prediction: PredictionConfig
├── experience_module: ExperienceConfig
├── news: NewsConfig
└── market_environment_rules: dict
```
