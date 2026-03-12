# 投资机会与风险预警系统：核心逻辑整理

本文档从实现视角提炼 [requirements.md](/Users/huohuo/skillsSpace/risk_aaa/.kiro/specs/investment_risk_skill/requirements.md) 的核心业务逻辑，目标是快速回答 4 个问题：

1. 系统的主执行链路是什么
2. 机会分与风险分分别如何形成
3. 预测、验证、归因、经验如何形成闭环
4. 哪些配置和数据源是系统稳定运行的关键前提

## 1. 系统定位

这是一个 `Skill`，不是常驻 `Service`。

- 运行方式：被外部调度器或用户手动调用，执行一次后退出
- 主职责：采集市场快照、识别机会、监控风险、生成报告
- 扩展职责：按独立模式执行预测验证、经验整理、数据清理
- 监控粒度：近实时或日频快照，不承诺毫秒级或交易所级实时预警

## 2. 资产与数据源边界

首版支持的资产范围：

- 美股
- ETF
- A 股场外基金
- 黄金代理标的

默认数据源：

- `yfinance`
  - 美股、ETF、黄金代理标的
  - 黄金默认代码为 `GLD`
- `eastmoney`
  - A 股场外基金
- `AkShare`
  - 中国市场补充源
  - 场外基金备用源
  - ETF 溢价等补充数据

资产处理规则：

- 黄金代理标的默认按 `ETF` 类资产处理
- 场外基金是单独一类，价格口径与 ETF/股票不同
- 同一时刻只允许一个黄金口径

```mermaid
flowchart LR
    A["Investment Target"] --> B{"Asset Type"}
    B -->|"US Stock / ETF"| C["yfinance"]
    B -->|"Gold Proxy (default: GLD)"| C
    B -->|"CN OTC Fund"| D["eastmoney"]
    D -->|"fallback"| E["AkShare"]
    C --> F["Normalized Market Data"]
    D --> F
    E --> F
    F --> G["Data_Store"]
```

## 3. 主执行链路

主流水线只有一条：

`数据采集 -> 机会分析 -> 风险监控 -> 报告生成`

其他能力以独立模式执行：

- `verification`
- `maintenance`
- `tidy_weekly`
- `tidy_monthly`
- `tidy_quarterly`

```mermaid
flowchart TD
    A["External Scheduler / Manual Trigger"] --> B["Skill_Engine"]
    B --> C["Data_Collector"]
    C --> D["Opportunity_Analyzer"]
    D --> E["Risk_Monitor"]
    E --> F["Report_Generator"]
    C --> G["Data_Store"]
    D --> G
    E --> G
    F --> G
    E --> H["Alert_Dispatcher"]
```

## 4. 机会分析主逻辑

### 4.1 策略层

机会分析器基于策略配置生成统一信号结构：

- `signal_type`
- `direction`: `bullish / bearish / neutral`
- `strength`: `0.0 - 1.0`
- `weight`: `0.0 - 1.0`

当前主要机会策略：

- 均线交叉
- RSI
- 价值评估
- 净值偏离
- 跨市场背离

资产适配原则：

- 美股 / ETF / 黄金代理标的：偏技术和背离类策略
- 场外基金：净值偏离、基金相关估值逻辑
- 黄金代理标的不使用 `P/E`、`P/B`、净值偏离

### 4.2 Opportunity_Score

核心规则：

- 只有 `bullish` 信号参与 `Opportunity_Score`
- `bearish` 信号不计入机会分，转给 `Risk_Monitor`
- `neutral` 只审计，不计分

计算过程：

1. 原始机会分 = 所有 `bullish` 信号的 `strength × weight` 之和
2. 若处于事件窗口，乘以 `event_window_factor`
3. 若存在驱动冲突，再乘以 `driver_conflict_factor`
4. 用理论最大分归一化到 `0-100`

综合判断标签由 `Opportunity_Score` 与 `Risk_Score` 联合决定，而不是合成一个总分。

```mermaid
flowchart LR
    A["Strategy Signals"] --> B{"direction"}
    B -->|"bullish"| C["Enter Opportunity_Score"]
    B -->|"bearish"| D["Pass to Risk_Monitor"]
    B -->|"neutral"| E["Audit Only"]
    C --> F["Raw Opportunity Sum"]
    F --> G["Event Window Discount"]
    G --> H["Driver Conflict Discount"]
    H --> I["Normalize to 0-100"]
    I --> J["Opportunity_Score"]
```

## 5. 风险监控主逻辑

### 5.1 风险来源

风险不是单一指标体系，而是两类来源叠加：

- 风险指标
  - 波动率
  - 最大回撤
  - 夏普比率
  - VaR
  - 跟踪误差
- 风险信号
  - ETF 溢价折价
  - 基金规模缩水
  - 流动性代理风险
  - 跨市场背离信号
  - 来自机会分析器的 `bearish` 策略信号

### 5.2 风险事件结构

每条 `RiskAlert` 最少包含：

- `trigger_name`
- `risk_type`
  - `price`
  - `product`
  - `liquidity`
- `event_context`
- `current_value`
- `threshold`
- `level`

其中：

- `risk_type` 是主分类
- `event_context` 是正交上下文，不单独作为风险类型

### 5.3 Risk_Score

核心规则：

- 已触发的风险指标和风险信号都参与 `Risk_Score`
- `bearish` 策略信号也作为价格风险输入
- 各类风险先标准化到 `0.0 - 1.0`
- 再按 `risk_score_weights` 加权
- 最终归一化到 `0-100`

```mermaid
flowchart TD
    A["Risk Inputs"] --> B["Threshold Indicators"]
    A --> C["Product Signals"]
    A --> D["Liquidity Signals"]
    A --> E["Divergence Signals"]
    A --> F["Bearish Strategy Signals"]
    B --> G["Normalize 0-1"]
    C --> G
    D --> G
    E --> G
    F --> G
    G --> H["Weighted Sum"]
    H --> I["Normalize to 0-100"]
    I --> J["Risk_Score"]
    J --> K["Alert Level / RiskAlert"]
```

## 6. 机会与风险的联合判断

系统不生成单一总分，而是保留两个独立分数：

- `Opportunity_Score`
- `Risk_Score`

再映射为综合标签：

| 条件 | 标签 |
|---|---|
| `Opportunity >= 70` 且 `Risk <= 30` | `positive` |
| `Opportunity >= 50` 且 `Risk <= 50` | `watchlist` |
| `Opportunity >= 50` 且 `Risk > 50` | `speculative` |
| `Opportunity < 50` 且 `Risk > 50` | `avoid` |
| 其他 | `neutral` |

这意味着：

- 高机会和高风险可以同时成立
- 报告解释必须围绕“两轴判断”展开

## 7. 事件窗口与驱动上下文

事件窗口不是自动抓取，而是首版纯配置驱动：

- 事件名称
- 预计日期
- 前置窗口
- 后置窗口

系统在运行时判断：

- 当前是否处于事件窗口
- 哪个事件窗口生效
- 与当前策略信号关联的 `Driver_Tag`
- 是否存在驱动冲突

驱动冲突定义：

- 至少两个已触发信号
- 信号方向相反
- 对应 `Driver_Tag` 集合无交集

```mermaid
flowchart LR
    A["Strategy_Config"] --> B["Event_Window Rules"]
    A --> C["Driver_Tag Mapping"]
    B --> D["event_window_active"]
    C --> E["driver_context"]
    E --> F{"Opposite directions and no shared tags?"}
    F -->|"Yes"| G["driver_conflict = true"]
    F -->|"No"| H["driver_conflict = false"]
    D --> I["Opportunity_Score Discount"]
    G --> I
```

## 8. 预测闭环

预测模块并不是每天机械生成，而是信号驱动。

触发预测的典型条件：

- 信号组合变化
- 超过保底刷新天数
- 价格偏离上次预测基准价阈值
- 事件标签触发

每次预测同时生成：

- 短期
- 中期
- 长期

每条预测包含：

- 方向
- 目标价区间
- 置信度
- 到期日
- 基准价
- 触发信号
- 宏观背景
- 假设与风险

### 8.1 预测置信度

预测置信度不是 `Opportunity_Score` 的直接拷贝，而是基于：

- 本次触发信号强度
- 信号历史可靠性权重
- 多空一致性系数

### 8.2 到期验证

验证模式会：

1. 找出到期且 `pending` 的预测
2. 拉取到期日实际收盘价
3. 计算方向是否正确
4. 判断目标价是否命中
5. 写入 `VerificationResult`
6. 触发 `Attribution_Engine`

```mermaid
sequenceDiagram
    participant R as Prediction_Recorder
    participant DS as Data_Store
    participant V as Prediction_Verifier
    participant A as Attribution_Engine
    participant E as Experience_Accumulator

    R->>DS: Save PredictionRecord
    V->>DS: Load pending predictions
    V->>V: Validate actual close / direction / target_hit
    V->>DS: Save VerificationResult
    V->>A: Trigger attribution
    A->>E: Emit attribution JSON + lesson
    E->>DS: Save ExperienceEntry
```

## 9. 归因与经验闭环

验证之后进入归因链路：

- 信号层
- 假设层
- 幅度层

归因引擎输出：

- 结构化归因 JSON
- lesson 文本

经验沉淀器补充：

- `what_worked`
- `what_failed`
- `missed_factors`
- `market_environment`
- 权重与衰减参数

经验随后被两处使用：

- 新预测生成时做经验注入
- 周/月/季度整理时做统计、归档和权重衰减

## 10. 数据存储逻辑

数据存储分为 4 层：

1. 市场原始数据
   - `price_data_stock`
   - `price_data_fund`
2. 执行与预警结果
   - 预警记录
   - 报告元数据
3. 预测与验证
   - `prediction_records`
   - `verification_results`
4. 经验与整理
   - `experience_entries`
   - `experience_summaries`
   - `signal_reliability`
   - `quarterly_summaries`

```mermaid
flowchart TD
    A["Market Data"] --> B["price_data_stock / price_data_fund"]
    C["Risk Alerts"] --> D["alert_records"]
    E["Reports"] --> F["report_metadata"]
    G["Predictions"] --> H["prediction_records"]
    I["Verification"] --> J["verification_results"]
    K["Experience"] --> L["experience_entries"]
    M["Periodic Tidy"] --> N["experience_summaries / quarterly_summaries / signal_reliability"]
```

## 11. 独立执行模式

系统不是单模式，而是多模式 Skill：

- `manual`
- `external_schedule`
- `maintenance`
- `verification`
- `tidy_weekly`
- `tidy_monthly`
- `tidy_quarterly`

理解方式：

- `main pipeline` 负责“看现在”
- `verification` 负责“看过去”
- `tidy_*` 负责“提炼经验”
- `maintenance` 负责“做清理”

## 12. 当前需求的真正核心

如果把整份需求压缩成一句话，核心逻辑是：

> 系统在每次外部触发时，先获取市场快照，再分别形成“机会判断”和“风险判断”，随后输出结构化报告；同时通过预测、验证、归因、经验沉淀构建一个可持续学习的投研闭环。

再压缩成 3 条主线：

- 主线 1：`数据 -> 信号 -> Opportunity_Score / Risk_Score -> 报告 / 预警`
- 主线 2：`信号变化 -> 预测 -> 到期验证 -> 归因`
- 主线 3：`归因 -> 经验条目 -> 经验检索 / 周月季整理 -> 信号可靠性更新`

## 13. 适合继续细化的地方

后续如果继续拆文档，建议优先补这几个子文档：

- `score-model.md`
  - 专门写清 `Opportunity_Score / Risk_Score / label`
- `prediction-lifecycle.md`
  - 专门写清预测、验证、归因、经验
- `data-model.md`
  - 专门整理所有表结构与生命周期
- `event-news-loop.md`
  - 专门整理事件窗口、新闻采集、宏观上下文
