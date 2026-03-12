# 需求文档：投资机会与风险预警系统 Skill 项目

## 简介

本项目旨在开发一个"投资机会识别与风险预警系统"，以 Kiro Skill 项目的形式交付。该系统能够对多种投资标的（美股、ETF、A 股场外基金、黄金代理标的）进行数据采集、分析评估，识别潜在投资机会，并在风险指标异常时发出预警。系统采用单次调用、执行、返回的 Skill 模式，由外部调度器按需触发分析流程，执行完毕后退出，属于快照式检查模式而非流式监控，不承诺毫秒级或交易所级实时预警。

## 术语表

- **Skill_Engine**: 核心技能引擎，负责协调数据采集、分析、预警等模块的运行
- **Data_Collector**: 数据采集模块，负责从外部数据源获取市场行情、财务指标等原始数据
- **Opportunity_Analyzer**: 投资机会分析器，基于预设策略和指标模型识别潜在投资机会
- **Risk_Monitor**: 风险监控器，在每次 Skill 执行时计算风险指标快照并在阈值突破时触发预警
- **Alert_Dispatcher**: 预警分发器，负责将风险预警信息通过配置的渠道发送给用户
- **External_Scheduler**: 外部调度器，由操作系统 cron、CI/CD 或其他任务编排器负责触发 Skill 执行
- **Data_Store**: 数据持久化模块，负责历史价格数据、预警记录、报告文件的本地存储
- **Investment_Target**: 投资标的，首版包括美股、ETF、A 股场外基金、黄金代理标的
- **Risk_Indicator**: 风险指标，用于量化投资风险的可测量参数（如波动率、最大回撤、夏普比率等）
- **Strategy_Config**: 策略配置，用户自定义的投资机会识别规则和风险阈值参数
- **Report_Generator**: 报告生成器，将分析结果格式化为结构化报告输出
- **Opportunity_Score**: 机会评分，基于机会类策略信号加权计算的做多/关注强度评分（计算方法见需求 2）
- **Risk_Score**: 风险评分，基于风险类指标和风险信号聚合计算的风险暴露评分（计算方法见需求 3）
- **EventTracker**: 事件追踪器，负责维护宏观事件的完整生命周期状态，从预期排期到分析关闭（见需求 19）
- **NewsCollector**: 新闻采集器，负责在事件发布后从外部数据源（Tavily、News Aggregator）获取相关新闻报告（见需求 19）
- **MacroContextBuilder**: 宏观上下文构建器，将采集到的新闻内容转化为结构化 Driver_Context 和 NewsSignal（见需求 19）
- **EventLifecycleStatus**: 事件生命周期状态枚举（SCHEDULED / CONFIRMED / IMMINENT / POLLING / ANALYZING / CLOSED / STALLED / RESCHEDULED）（见需求 19）
- **NewsSignal**: 新闻信号，由 MacroContextBuilder 从新闻内容中提取的结构化信号，包含情感倾向、Driver_Tag 和影响强度（见需求 19）
- **Attributability**: 归因可信度分类，标注每条 ExperienceEntry 的偏差是否具有可学习价值（attributable / noise / black_swan）（见需求 20）
- **ConsistencyScore**: 一致性评分，衡量某信号在历史归因中结论的稳定性，用于识别归因不稳定的信号（见需求 20）
- **Prediction_Recorder**: 预测记录器，负责在信号变化或保底刷新时生成结构化预测记录（见需求 11）
- **Prediction_Verifier**: 预测验证器，负责在预测到期时自动获取实际价格并判定预测结果（见需求 11）
- **Attribution_Engine**: 归因引擎，负责在预测验证完成后执行三层结构化归因分析（见需求 12）
- **Experience_Accumulator**: 经验沉淀器，负责将验证结果转化为结构化经验条目（见需求 13）
- **Experience_Loader**: 经验注入器，负责在生成新预测时检索并注入相关历史经验（见需求 13）
- **Driver_Context**: 驱动上下文，描述当前信号背后的宏观或制度驱动因素（见需求 15）
- **Event_Window**: 事件窗口，指重要宏观事件前后的高风险时间段（见需求 15）
- **Driver_Tag**: 驱动标签，对驱动类型的枚举分类（rate_driven / safe_haven / policy_driven / sentiment_driven / supply_demand）（见需求 15）
- **Market_Pair**: 市场对，由两个具有历史相关性的标的组成，用于背离检测（见需求 16）
- **Divergence_Signal**: 背离信号，当两个相关市场的价格方向或相关系数出现异常分叉时触发（见需求 16）
- **Product_Risk**: 产品机制风险，指因产品规则、交易通道或申赎机制变化导致的非价格类风险（见需求 17）
- **Risk_Type**: 风险类型主分类枚举（price / product / liquidity），事件窗口状态通过独立的 event_context 布尔字段表示（见需求 17）

## 数据源说明

### 默认数据源

| 数据源 | 覆盖范围 | 免费 Tier 限制 |
|--------|---------|---------------|
| Yahoo Finance (yfinance) | 美股、ETF、黄金代理标的（如黄金 ETF） | 无官方 API Key 限制，但有请求频率软限制（建议间隔 1-2 秒/请求），数据延迟约 15 分钟 |
| 天天基金（eastmoney） | 中国大陆公募基金（场外基金） | 无官方 API Key 限制，可获取基金净值、持仓、评级等数据，建议间隔 1-2 秒/请求；净值通常为前一交易日数据 |
| AkShare | 中国大陆股票、基金、ETF（聚合数据源） | 开源免费，无需 API Key，聚合天天基金、东方财富、同花顺等多源数据，建议间隔 1-2 秒/请求 |
| CSV 文件导入 | 任意标的 | 无限制，用户自行准备数据文件 |

> 首版默认支持的资产范围为：美股、ETF、A 股场外基金、黄金代理标的。黄金 SHALL 使用单一明确口径配置，首版默认使用 GLD（SPDR Gold Shares）作为黄金代理代码，通过 Yahoo Finance 采集；用户可在 Strategy_Config 中将默认黄金代码替换为其他黄金 ETF（如 IAU）或黄金代理代码，但同一时间仅允许配置一个黄金口径；系统不支持在首版中混用现货黄金、期货黄金、黄金 ETF 等多种口径进行统一分析。
>
> 用户可在 Strategy_Config 中覆盖默认数据源配置，指定自定义 API 端点或 API Key，但若启用自定义数据源，仍 SHALL 在配置中声明资产口径、数据频率和预期延迟。

## 需求

### 需求 1：市场数据采集

**用户故事：** 作为投资者，我希望系统能自动采集多种投资标的的市场数据，以便我能基于最新信息做出投资决策。

#### 验收标准

1. WHEN 用户指定一个 Investment_Target 列表时，THE Data_Collector SHALL 从配置的数据源获取对应标的的近实时或日频快照数据；数据时效性 SHALL 以数据源实际能力为准
2. WHEN 数据采集完成时，THE Data_Collector SHALL 将原始数据标准化为统一的内部数据格式
3. THE Data_Collector SHALL 默认使用 Yahoo Finance（yfinance）采集美股、ETF 和黄金代理标的数据，使用天天基金（eastmoney）采集中国大陆公募基金数据，同时支持 CSV 文件导入和手动输入作为补充数据源
4. IF 数据源连接失败，THEN THE Data_Collector SHALL 记录错误日志并尝试从备用数据源获取数据
5. IF 天天基金数据源不可用，THEN THE Data_Collector SHALL 自动切换至 AkShare 作为备用数据源
6. IF 所有数据源均不可用，THEN THE Data_Collector SHALL 向用户返回明确的错误信息，包含失败原因和建议操作
7. WHEN 数据采集完成时，THE Data_Collector SHALL 将采集到的价格数据持久化到 Data_Store，以供历史查询使用
8. THE Data_Collector SHALL 在采集场外基金数据时，标注数据时效性说明：场外基金净值通常在交易日 15:00 后更新，当日采集到的净值为前一交易日数据；系统 SHALL 在报告中注明基金数据的实际更新时间
9. THE Data_Collector SHALL 在采集黄金代理标的数据时，在报告中注明所使用的黄金口径、代码和数据源，并明确说明该数据用于趋势与风险分析，不等同于交易所实时成交价


### 需求 2：投资机会识别

**用户故事：** 作为投资者，我希望系统能根据预设策略自动识别潜在的投资机会，以便我能及时把握市场机遇。

#### 验收标准

1. WHEN 新的市场数据可用时，THE Opportunity_Analyzer SHALL 基于 Strategy_Config 中定义的规则对数据进行分析
2. WHEN 某个 Investment_Target 满足机会识别条件时，THE Opportunity_Analyzer SHALL 生成一条包含标的名称、触发条件、机会评分（Opportunity_Score）的机会记录
3. THE Opportunity_Analyzer SHALL 支持以下策略类型，并按资产类别区分适用范围：均线交叉策略（适用于股票、ETF（场内））、RSI 策略（适用于股票、ETF（场内））、价值评估策略（对股票使用 P/E、P/B 指标；对场外基金使用净值相对历史均值偏离度、基金折溢价率）、净值偏离策略（仅适用于场外基金，基于单位净值相对 N 日均值的偏离幅度触发信号）
4. IF Investment_Target 的资产类别与所配置策略不兼容，THEN THE Opportunity_Analyzer SHALL 跳过该策略并记录警告日志；黄金代理标的（如 GLD）SHALL 默认按 ETF 类资产处理，适用均线交叉策略、RSI 策略和跨市场背离策略，不适用 P/E、P/B 类估值策略和净值偏离策略
5. THE Opportunity_Analyzer SHALL 按以下方法计算 Opportunity_Score：
   - 每个机会类策略 SHALL 输出统一的 StrategySignal 结构，至少包含：signal_type、direction（bullish / bearish / neutral）、strength（0.0-1.0）、weight（0.0-1.0）
   - 仅 bullish 信号参与 Opportunity_Score 计算；bearish 信号不计入 Opportunity_Score，SHALL 传递给 Risk_Monitor 作为补充风险输入：Risk_Monitor SHALL 将 bearish 信号视为 price 类风险信号，其标准化风险贡献值 = strength × weight，与其他风险指标一同参与 Risk_Score 加权计算；neutral 信号仅记录审计日志
   - 原始机会分 SHALL 为所有 bullish 信号的 strength × weight 之和
   - 若处于 Event_Window，则原始机会分 SHALL 乘以 event_window_factor（默认 0.8）
   - 若存在 driver_conflict，则原始机会分 SHALL 再乘以 driver_conflict_factor（默认 0.85）
   - Opportunity_Score 计算时序：THE Opportunity_Analyzer SHALL 按以下顺序执行：（1）各策略独立产生 StrategySignal；（2）判定 Event_Window 状态和 driver_conflict 状态（需求 15.5）；（3）汇总 bullish 信号计算原始机会分；（4）依次应用 event_window_factor 和 driver_conflict_factor 折扣；（5）归一化到 0-100
   - 最终 Opportunity_Score SHALL 归一化到 0-100 区间，归一化公式为：Opportunity_Score = (折扣后原始分 / 理论最大分) × 100，其中理论最大分 = Σ(当前标的资产类别所适用的全部策略的 weight)（即所有适用策略均以 strength=1.0 触发 bullish 信号时的最大可能原始分，无论本次是否实际触发）；适用策略范围见需求 2.3 和 2.4 的资产类别兼容性规则；归一化后执行截断（clamp to 0-100），其中 0 表示无明显机会、100 表示机会信号最强；IF 当前无任何 bullish 信号触发，THEN Opportunity_Score SHALL 为 0
6. WHILE 分析过程执行中，THE Opportunity_Analyzer SHALL 记录每个策略的执行状态和中间结果，以便审计追溯
7. IF 策略配置存在语法错误，THEN THE Opportunity_Analyzer SHALL 返回具体的配置错误位置和修正建议
8. THE Skill_Engine SHALL 在 Opportunity_Score 与 Risk_Score 均计算完成后生成与 Opportunity_Score 独立的综合判断标签，用于报告展示；Opportunity_Analyzer 负责输出 Opportunity_Score 和信号上下文，Skill_Engine 负责基于 Opportunity_Score 与 Risk_Score 的组合规则生成最终标签；默认判定规则如下：positive（Opportunity_Score ≥ 70 且 Risk_Score ≤ 30）、watchlist（Opportunity_Score ≥ 50 且 Risk_Score ≤ 50，且不满足 positive 条件）、speculative（Opportunity_Score ≥ 50 且 Risk_Score > 50）、avoid（Opportunity_Score < 50 且 Risk_Score > 50）、neutral（不满足以上任何条件时的兜底标签）；用户可在 Strategy_Config 中覆盖各标签的 Opportunity_Score 和 Risk_Score 阈值

### 需求 3：风险指标监控与预警

**用户故事：** 作为投资者，我希望系统能在每次 Skill 执行时检查风险指标并在异常时发出预警，以便我能及时规避潜在损失。

#### 验收标准

1. WHEN Skill 被触发执行时，THE Risk_Monitor SHALL 计算各 Investment_Target 的 Risk_Indicator 值（快照式检查）
2. WHEN 任一 Risk_Indicator 超过用户在 Strategy_Config 中设定的阈值，或任一风险信号（ETF 溢价折价、基金规模缩水、流动性代理风险、跨市场背离信号、来自 Opportunity_Analyzer 的 bearish 策略信号）满足触发条件时，THE Risk_Monitor SHALL 触发风险预警事件
3. THE Risk_Monitor SHALL 支持以下风险指标的计算：波动率、最大回撤、夏普比率、VaR（在险价值）；VaR 默认使用 95% 置信区间、20 个交易日滚动窗口计算，用户可在 Strategy_Config 中覆盖；对于指数基金，额外支持跟踪误差计算；对于所有基金类型，额外支持基金规模急剧缩水预警（当基金规模单日下降超过 Strategy_Config 中配置的阈值百分比时触发）
4. WHEN 风险预警事件触发时，THE Alert_Dispatcher SHALL 在单次 Skill 执行期间内尽快通过用户配置的渠道发送预警通知；该目标 SHALL 受数据源和网络条件影响，不作为硬实时 SLA 承诺
5. THE Alert_Dispatcher SHALL 在预警通知中包含：标的名称、触发源名称（trigger_name，统一字段名，适用于风险指标如波动率、VaR，也适用于风险信号如 ETF 溢价折价、流动性代理风险、跨市场背离信号、bearish 策略信号）、当前值、阈值（信号类触发源无阈值时填 null）、预警级别（低/中/高/紧急）
6. THE Risk_Monitor SHALL 按以下默认规则判定预警级别：（A）阈值类风险指标（波动率、最大回撤、夏普比率、VaR、跟踪误差）：Strategy_Config 中每个风险指标 SHALL 标注方向属性（"higher_is_worse" 或 "lower_is_worse"）；对于 higher_is_worse 指标（如波动率、最大回撤、VaR），相对超出幅度计算方式为 (当前值 - 阈值) / 阈值 × 100%；对于 lower_is_worse 指标（如夏普比率），相对超出幅度计算方式为 (阈值 - 当前值) / 阈值 × 100%；以相对超出幅度为计算基准，0-25% 为低、25-50% 为中、50-100% 为高、超过 100% 为紧急；（B）非阈值类风险信号（ETF 溢价折价、基金规模缩水、流动性代理风险、跨市场背离信号、bearish 策略信号）：以需求 3.9 中定义的标准化风险贡献值（0.0-1.0）为计算基准，0.0-0.25 为低、0.25-0.5 为中、0.5-0.75 为高、超过 0.75 为紧急；WHERE 用户在 Strategy_Config 中自定义了分档规则，THE Risk_Monitor SHALL 使用用户自定义的分档区间替代默认规则（阈值类和信号类可分别配置）
7. IF 预警通知发送失败，THEN THE Alert_Dispatcher SHALL 在当次流水线执行期间内按指数退避策略重试最多 3 次（间隔 5s、15s、30s），若仍失败则将预警信息持久化到本地日志等待下次流水线触发
8. WHEN 风险预警事件触发时，THE Data_Store SHALL 持久化预警记录，包含触发时间、标的、触发源名称（trigger_name，与需求 3.5 和需求 6.2 的通知协议一致）、当前值、阈值（信号类触发源无阈值时为 null）、预警级别、风险类型（risk_type）和事件上下文（event_context）
9. THE Risk_Monitor SHALL 按以下方法计算 Risk_Score：对每个已触发的风险指标（波动率、最大回撤、夏普比率、VaR、跟踪误差等）或风险信号（ETF 溢价折价、基金规模缩水、流动性代理风险、跨市场背离信号、来自 Opportunity_Analyzer 的 bearish 策略信号）计算标准化风险贡献值，标准化方式分别为：（a）阈值类指标（波动率、回撤、VaR、夏普比率、跟踪误差）：按其相对超出幅度（计算方式同需求 3.6）映射到 0.0-1.0（超出 0% 映射 0.0，超出 ≥ 100% 映射 1.0，中间线性插值）；（b）产品类信号（ETF 溢价折价、基金规模缩水）：按超出配置阈值的幅度比例映射到 0.0-1.0（超出 0% 映射 0.0，超出 ≥ 100% 映射 1.0，中间线性插值，与阈值类指标上限规则一致）；（c）流动性代理信号：按成交量萎缩幅度和波动率放大幅度的较大值映射到 0.0-1.0；（d）跨市场背离信号：按偏离标准差数 / 触发阈值标准差数的比值映射到 0.0-1.0（比值 ≥ 2 时映射为 1.0）；注：此设计有意保守——触发阈值默认为 1.5σ，需达到 3σ 偏离才映射为 1.0，反映跨市场背离信号的低频特性，3σ 以上才视为"紧急"级别风险贡献；（e）bearish 策略信号：单个 StrategySignal 的标准化风险贡献值 = signal.strength × signal.weight，其中 signal.weight 指策略信号自身权重；同一标的的多个 bearish 信号先聚合后再进入 Risk_Score 加权求和；聚合后的 bearish 槽位在 Risk_Score 中的风险权重 SHALL 在 Strategy_Config 的 risk_score_weights 配置节中单独配置（键名 bearish_signal_weight，默认 0.3），与其他风险指标/信号的权重独立；然后按 Strategy_Config 中 risk_score_weights 配置节中各信号的权重（默认等权）加权求和；Risk_Score 归一化公式为：Risk_Score = (加权求和值 / 理论最大风险分) × 100，其中理论最大风险分 = Σ(当前标的所有适用的风险指标和风险信号的配置权重)（即该标的资产类别所适用的全部风险指标和风险信号均以标准化贡献值 1.0 触发时的最大可能加权和，无论本次是否实际触发；适用范围由需求 3.3 的资产类别规则和需求 17.5 的场外基金排除规则确定），归一化后执行截断（clamp to 0-100）；IF 当前无任何风险指标或信号触发，THEN Risk_Score SHALL 为 0；Risk_Score SHALL 与 Opportunity_Score 独立存储和展示，不得直接与 Opportunity_Score 相互抵消

### 需求 4：策略配置管理

**用户故事：** 作为投资者，我希望能灵活配置投资策略和风险阈值，以便系统能适应我的个人投资风格。

#### 验收标准

1. THE Skill_Engine SHALL 支持通过 JSON 格式的配置文件定义 Strategy_Config
2. WHEN 用户提交新的 Strategy_Config 时，THE Skill_Engine SHALL 验证配置的完整性和合法性
3. IF Strategy_Config 验证失败，THEN THE Skill_Engine SHALL 返回所有验证错误的列表，包含字段路径和错误描述
4. THE Skill_Engine SHALL 提供默认的 Strategy_Config 模板，覆盖常见的投资策略场景
5. WHEN Strategy_Config 更新成功时，THE Skill_Engine SHALL 在下一次 Skill 执行时应用新配置到 Opportunity_Analyzer、Risk_Monitor 和外部触发入口

### 需求 5：分析报告生成

**用户故事：** 作为投资者，我希望系统能生成结构化的分析报告，以便我能清晰地了解投资分析结果。

#### 验收标准

1. WHEN 用户请求生成报告时，THE Report_Generator SHALL 汇总当前所有 Investment_Target 的机会分析和风险评估结果，并同时输出 Opportunity_Score、Risk_Score 与综合判断标签
2. THE Report_Generator SHALL 以 Markdown 格式输出报告，包含：摘要、机会列表、风险预警列表、建议操作
3. THE Report_Generator SHALL 在报告中为每个 Investment_Target 生成独立的分析小节
4. WHEN 报告生成完成时，THE Report_Generator SHALL 将报告保存到用户指定的输出路径
5. THE Report_Generator SHALL 在每份报告中包含生成时间戳（ISO 8601 格式）和数据快照版本号（格式：YYYYMMDD-HHMMSS-序列号）


### 需求 6：通知渠道配置

**用户故事：** 作为投资者，我希望能灵活配置预警通知的发送渠道，以便我能通过最方便的方式接收预警信息。

#### 验收标准

1. THE Alert_Dispatcher SHALL 支持以下通知渠道：控制台输出、日志文件、Webhook、Telegram、企业微信
2. WHEN 用户配置 Webhook 渠道时，THE Alert_Dispatcher SHALL 以 HTTP POST 方式发送 JSON 格式的预警数据，请求体包含字段：alert_type、target、trigger_name（统一字段名，取代原 indicator，适用于风险指标和风险信号）、current_value、threshold（信号类触发源无阈值时为 null）、level、risk_type、event_context、event_window_name（仅 event_context=true 时非空）、timestamp
3. THE Alert_Dispatcher SHALL 支持在 Strategy_Config 中配置 Webhook 的目标 URL、自定义 Headers（用于认证）和超时时间
4. WHERE 用户配置了 Telegram 渠道，THE Alert_Dispatcher SHALL 通过 Telegram Bot API 发送预警消息，需在 Strategy_Config 中配置 bot_token 和 chat_id
5. WHERE 用户配置了企业微信渠道，THE Alert_Dispatcher SHALL 通过企业微信群机器人 Webhook 发送预警消息，需在 Strategy_Config 中配置 webhook_key
6. THE Alert_Dispatcher SHALL 支持同时配置多个通知渠道，预警触发时向所有已启用渠道发送通知

### 需求 7：定时任务调度

**用户故事：** 作为投资者，我希望系统能按照我设定的时间周期自动执行数据采集与分析流程，以便我无需手动触发即可获得持续的市场监控。

#### 验收标准

1. THE Skill_Engine SHALL 采用外部调度触发模型；系统本身不维护常驻 Scheduler，也不在进程内部解析或执行 cron
2. WHEN 外部调度器或用户手动调用 Skill 时，THE Skill_Engine SHALL 触发完整的单次流水线执行（数据采集 → 机会分析 → 风险监控 → 报告生成）
3. WHEN 单次执行开始时，THE Skill_Engine SHALL 记录执行日志，包含：触发时间、执行模式（manual / external_schedule / maintenance / verification / tidy_weekly / tidy_monthly / tidy_quarterly / event_triggered）、请求参数摘要、执行状态；其中 maintenance 为数据清理模式，verification 为预测验证模式，tidy_weekly / tidy_monthly / tidy_quarterly 分别对应需求 14 中的三个整理执行模式，event_triggered 为由 NewsSignal 注入后自动触发的事件驱动流水线执行模式（见需求 19.6）
4. WHEN 单次执行完成时，THE Skill_Engine SHALL 记录完成日志，包含：完成时间、执行耗时、执行结果（成功/失败）
5. THE Skill_Engine SHALL 提供手动触发入口，允许用户通过命令行参数立即执行一次完整流水线
6. THE README SHALL 提供外部 cron 或等价任务编排器的配置示例，但这些调度配置不属于 Skill 内部职责
7. IF 用户在 Strategy_Config 中提供调度建议参数，THEN THE Skill_Engine SHALL 仅将其视为文档化配置，不在进程内直接执行调度

### 需求 8：数据持久化

**用户故事：** 作为投资者，我希望系统能持久化存储历史数据和分析记录，以便我能进行历史回顾。

#### 验收标准

1. THE Data_Store SHALL 使用 SQLite 作为默认持久化存储引擎，数据库文件存储在用户配置的路径下
2. THE Data_Store SHALL 持久化以下数据类型：历史价格数据、预警记录、生成的报告文件元数据、PredictionRecord、VerificationResult、ExperienceEntry、ExperienceSummary、信号可靠性权重（signal_reliability）
3. WHEN 新的价格数据采集完成时，THE Data_Store SHALL 根据资产类别将数据写入对应的历史价格表：对于股票、ETF 和黄金代理标的（如黄金 ETF），写入 price_data_stock 表，包含字段：标的代码、时间戳、开盘价、最高价、最低价、收盘价、成交量；对于场外基金，写入 price_data_fund 表，包含字段：标的代码、时间戳、单位净值（NAV）、累计净值、日涨跌幅；两张表均以 asset_type 字段区分资产类别，并以（标的代码 + 时间戳）组合作为唯一键，WHEN 写入的数据与已有记录的唯一键冲突时，THE Data_Store SHALL 执行 UPSERT（更新已有记录）而非插入重复行
3a. THE Data_Store SHALL 在首次初始化时创建以下额外数据表（编号 3a 为需求 8.3 的补充条目，与 8.3 共同定义完整表结构；为避免影响现有交叉引用，本版保留 3a 编号）：
   - prediction_records 表：prediction_id（主键）、prediction_batch_id（同一次触发生成的 short/mid/long 三条记录共享的批次 ID）、target_code、asset_type、dimension（short/mid/long）、direction、target_price_low、target_price_high、confidence、base_price、expiry_date、trigger_signals（JSON）、macro_context（TEXT）、key_assumptions（JSON）、known_risks（JSON）、status（pending/verified/expired）、event_triggered（BOOLEAN，默认 false，标识该预测是否由 event_triggered 模式生成）、event_id（TEXT，可空，当 event_triggered=true 时关联 macro_events 表的 event_id）、has_conflict（BOOLEAN，默认 false，标识同一批次短/中/长期方向是否存在矛盾）、created_at、updated_at
   - verification_results 表：verification_id（主键）、prediction_id（外键）、actual_close_price、actual_direction、actual_change_pct、direction_correct（BOOLEAN）、target_hit（BOOLEAN）、attribution_json（JSON，含信号层/假设层/幅度层三部分归因结果）、auto_lesson（TEXT）、verified_at
   - experience_entries 表：experience_id（主键）、prediction_id（外键）、dimension、prediction_result（correct_direction/wrong_direction/partial_direction_hit/partial_target_hit）、what_worked（JSON）、what_failed（JSON）、missed_factors（JSON，结构体数组）、lesson（TEXT）、applicable_conditions（JSON）、market_environment（bull/bear/sideways/crisis）、weight（REAL，默认 1.0）、decay_rate（REAL，默认 0.1）、status（active/archived）、attributability（TEXT，枚举值 attributable/noise/black_swan，默认 attributable，由需求 20.1 定义）、created_at、updated_at
   - experience_summaries 表：summary_id（主键）、period_type（weekly/monthly/quarterly）、period_start、period_end、total_predictions、direction_accuracy_short、direction_accuracy_mid、direction_accuracy_long、target_hit_rate、most_reliable_signals（JSON）、least_reliable_signals（JSON）、best_conditions（JSON，按市场环境标签 × 信号组合分组，取方向准确率最高的前 3 组，每组包含 market_environment、signal_combination、accuracy_rate、sample_count）、worst_conditions（JSON，结构同 best_conditions，取方向准确率最低的前 3 组）、core_lessons（JSON）、created_at
   - signal_reliability 表：signal_name（主键）、reliability_weight（REAL，默认 1.0，范围 0.1-2.0）、last_4w_hit_rate（REAL）、sample_count_4w（INTEGER，近 4 周滚动窗口内参与命中率计算的样本数，每周更新时重新统计）、sample_count_attributable（INTEGER，历史累计 attributability="attributable" 的总样本数，单调递增，用于需求 20.4 的最小样本门槛判定）、consistency_score（REAL，默认 1.0，范围 0.0-1.0，由需求 20.3 定义）、updated_at
   - quarterly_summaries 表：summary_id（主键）、target_code、quarter（如 2025Q1）、prediction_count、direction_accuracy、target_hit_rate、avg_risk_score、avg_opportunity_score、created_at
   所有表均以 SQLite 实现，表结构在首次运行时自动创建；macro_events 表结构由需求 19.8 定义（字段摘要：event_id、event_name、event_type、scheduled_date、actual_date、status、poll_count、stalled_count、event_triggered_fail_count、news_signal_json、created_at、updated_at），与本节共同构成完整的数据库表结构
4. WHEN 报告生成完成时，THE Data_Store SHALL 记录报告元数据（生成时间、文件路径、涵盖标的列表），报告文件本身以 Markdown 文件形式存储在输出目录
5. THE Data_Store SHALL 支持按时间范围和标的代码查询历史数据
6. IF 数据库文件不存在，THEN THE Data_Store SHALL 在首次运行时自动创建数据库并初始化表结构
7. THE Data_Store SHALL 支持在 Strategy_Config 中配置数据保留周期，默认保留 365 天；数据保留周期 SHALL 不得低于系统最小保留周期下限：历史价格数据最小保留 180 自然天（以满足跨市场背离检测的 120 交易日基准窗口需求）、PredictionRecord 最小保留 180 自然天（以满足最长 90 交易日到期验证需求，90 个交易日在含长假的日历中约 130-140 自然天，取 180 天留足安全余量）；所有保留周期均以自然天计算；IF 用户配置的保留周期低于最小下限，THEN Data_Store SHALL 在启动时输出警告日志并自动使用最小下限值；注意：此处数据保留周期配置仅适用于历史价格数据、预警记录和报告元数据；PredictionRecord、VerificationResult、ExperienceEntry 的生命周期由需求 14.5 单独管理，不受此配置影响，maintenance 模式不清理这三类数据
8. WHEN 执行 maintenance 模式时，THE Data_Store SHALL 自动清理超过保留周期的历史价格数据、预警记录和报告元数据，并同步删除对应的 Markdown 报告文件；IF 报告元数据与对应 Markdown 文件存在不一致（元数据存在但文件缺失，或文件存在但元数据缺失），THEN THE Data_Store SHALL 记录警告日志并将两侧均清理以保持一致性

### 需求 9：Skill 项目结构与集成

**用户故事：** 作为开发者，我希望该系统以标准的 Kiro Skill 项目形式交付，以便能方便地集成和复用。

#### 验收标准

1. THE Skill_Engine SHALL 采用以下项目目录结构：项目根目录包含 pyproject.toml、requirements.txt、README.md、strategy_config.json（默认配置模板）；src/ 目录包含主入口模块和各功能子模块（data_collector、opportunity_analyzer、risk_monitor、alert_dispatcher、report_generator、prediction、experience、data_store、event_tracker、news_collector）；tests/ 目录包含单元测试和集成测试；docs/ 目录包含补充文档
2. THE Skill_Engine SHALL 提供清晰的入口文件，定义 Skill 的输入参数、输出格式和调用方式
3. THE Skill_Engine SHALL 在项目根目录包含 README 文档，说明安装步骤、配置方法和使用示例
4. WHEN Skill 被调用时，THE Skill_Engine SHALL 按照"数据采集 → 机会分析 → 风险监控 → 报告生成"的流水线顺序执行；验证与清理 SHALL 作为独立执行模式暴露，不自动视为主流水线步骤
5. IF 流水线中任一阶段执行失败，THEN THE Skill_Engine SHALL 中止后续阶段并返回包含失败阶段信息的错误报告

### 需求 10：运行环境要求

**用户故事：** 作为开发者，我希望项目有明确的运行环境要求和依赖管理方式，以便我能快速搭建开发和运行环境。

#### 验收标准

1. THE Skill_Engine SHALL 要求 Python 3.10 或更高版本作为运行环境
2. THE Skill_Engine SHALL 使用 pyproject.toml 管理项目依赖，并提供 requirements.txt 作为备选安装方式
3. THE Skill_Engine SHALL 在 README 中列出所有核心依赖及其最低版本要求
4. WHEN 用户执行安装命令时，THE Skill_Engine SHALL 通过 pip install 一次性安装所有必要依赖
5. IF 运行环境的 Python 版本低于 3.10，THEN THE Skill_Engine SHALL 在启动时输出明确的版本不兼容提示并退出

### 需求 11：预测记录与到期验证

**用户故事：** 作为投资者，我希望系统能记录每次对资产走势的预测，并在预测到期时自动验证结果，以便我能量化判断系统的预测质量。

#### 术语补充

- **Prediction_Recorder**: 预测记录器，负责在信号变化或保底刷新时生成结构化预测记录
- **Prediction_Verifier**: 预测验证器，负责在预测到期时自动获取实际价格并判定预测结果
- **PredictionRecord**: 预测记录，包含短/中/长期三个时间维度的方向预测、目标价区间、置信度及预测依据
- **VerificationResult**: 验证结果，包含实际价格、方向是否正确、目标价是否命中及结构化归因

#### 验收标准

1. THE Prediction_Recorder SHALL 采用信号驱动模式生成预测，而非每日固定生成：满足以下任一条件时触发新预测：（a）当前信号组合相较上次预测发生变化（信号组合变化定义为：触发信号的 signal_type 集合发生增减，或任一已触发信号的 direction 发生变化；strength 数值变化不触发新预测）；（b）距上次预测超过配置的保底刷新天数（默认 5 个交易日）；（c）价格相较上次预测基准价突破配置的阈值幅度（默认 ±3%）；（d）宏观事件标签触发（如 FOMC、CPI 发布后）

2. WHEN 触发新预测时，THE Prediction_Recorder SHALL 同时生成短期、中期、长期三个维度的预测，每个维度包含：方向（up/down/sideways）、目标价区间（低/高）、置信度（0-100）、到期日、预测依据（触发信号列表、宏观背景描述、关键假设列表、已知风险因素列表）、基准价格（预测发出时的当前价格）；预测方向判定规则：IF bullish 信号的加权强度总和 > bearish 信号的加权强度总和，THEN direction = up；IF bearish 信号的加权强度总和 > bullish 信号的加权强度总和，THEN direction = down；IF 仅存在 neutral 信号（无 bullish 也无 bearish），或 bullish 与 bearish 加权强度总和之差的绝对值 < direction_threshold（默认 0.1，可在 Strategy_Config 中覆盖），THEN direction = sideways；此处加权强度 = Σ(signal.strength × signal.weight)，分别对 bullish 和 bearish 信号计算；实现允许在 short / mid / long 三个维度上对不同信号类别施加固定的维度化系数后再执行上述比较，以反映近端技术信号与长期宏观/估值信号的重要性差异；若采用该扩展，系数规则 SHALL 在设计文档中明确，并保持三维度可审计与可复现；注：direction_threshold 为绝对值阈值，适用于 strength 范围 0.0-1.0、weight 范围 0.0-1.0 的标准信号配置；若用户配置了大量低权重信号导致加权强度总和普遍偏低，应相应调低此阈值；置信度 SHALL 按以下公式计算：confidence = clamp(Σ(signal_i.strength × signal_i.reliability_weight) / Σ(signal_i.reliability_weight) × 100 × agreement_factor, 0, 100)，其中 signal_i 为本次触发的所有策略信号（仅包含 Opportunity_Analyzer 产生的 bullish / bearish / neutral 信号，不包含 Risk_Monitor 的风险指标和风险信号），strength 为信号强度（0.0-1.0），reliability_weight 来自 signal_reliability 表（默认 1.0）；注：neutral 信号参与置信度加权平均计算（分子分母均计入），其 strength 会适度拉低置信度数值，反映信号方向不明确时的不确定性；这与 agreement_factor 的方向一致性判定是两个独立维度，neutral 不影响 agreement_factor 的计算；agreement_factor 为信号一致性系数：统计参与计算的信号中 bullish 和 bearish 的数量，IF 仅存在单一方向（全部 bullish 或全部 bearish，neutral 不影响）THEN agreement_factor = 1.0；IF 同时存在 bullish 和 bearish 信号 THEN agreement_factor = 0.6；IF 仅存在 neutral 信号（无 bullish 也无 bearish）THEN agreement_factor = 0.85；IF signal_reliability 表中无对应信号记录，THEN 使用默认 reliability_weight = 1.0；目标价区间 SHALL 按以下规则计算：以基准价格为中心，基于近 N 个交易日的 ATR（Average True Range）乘以时间维度系数确定区间半宽，即区间半宽 = ATR × time_factor，其中 time_factor 默认值为短期 1.5、中期 2.5、长期 4.0（可在 Strategy_Config 中覆盖）；IF 标的资产类别为场外基金，THEN 由于场外基金仅有 NAV 数据而无开盘/最高/最低价，ATR 替换为近 14 日 NAV 日收益率的标准差 × 基准价格（即以收益率标准差代替 ATR），其余目标价区间计算规则不变；IF 预测方向为 up，THEN 目标价低 = 基准价格 × (1 + ATR_ratio × 0.3)，目标价高 = 基准价格 × (1 + ATR_ratio × time_factor)；IF 预测方向为 down，THEN 目标价低 = 基准价格 × (1 - ATR_ratio × time_factor)，目标价高 = 基准价格 × (1 - ATR_ratio × 0.3)；IF 预测方向为 sideways，THEN 目标价低 = 基准价格 × (1 - ATR_ratio × 0.5)，目标价高 = 基准价格 × (1 + ATR_ratio × 0.5)；其中 ATR_ratio = ATR / 基准价格，ATR 默认使用 14 日窗口计算

3. THE Prediction_Recorder SHALL 支持在 Strategy_Config 中按资产类别配置短/中/长期的交易日天数，默认值为：黄金 5/15/45，美股 5/20/60，基金 10/30/90；到期日计算 SHALL 使用交易日历排除非交易日；交易日历按资产类别区分：美股和黄金代理标的使用 NYSE 交易日历，A 股场外基金使用中国大陆交易日历（SSE）；交易日历数据 SHALL 通过 exchange_calendars 开源库获取（pip install exchange-calendars），Strategy_Config 中可按标的代码覆盖默认日历映射；IF 同一标的涉及多个市场（如跨市场背离检测中的 Market_Pair），THEN 到期日计算 SHALL 以该标的自身所属市场的交易日历为准

4. WHEN 同一标的同一天的短/中/长期预测方向存在矛盾时，THE Prediction_Recorder SHALL 在预测记录中明确标注矛盾字段，并在报告中以显著方式提示用户；矛盾判定规则为：IF 三个维度中存在任意两个不同的非 sideways 方向值（即 up 与 down 同时出现），THEN 视为存在矛盾；IF 差异仅涉及 sideways（例如 up/sideways/sideways、down/sideways/sideways），THEN 不视为矛盾

5. WHEN Skill 以 verification 模式执行时，THE Prediction_Verifier SHALL 查询所有到期日 ≤ 当日且状态为 pending 的预测记录，逐一获取到期日的实际收盘价并执行验证

6. WHEN 验证执行时，THE Prediction_Verifier SHALL 判定以下指标并写入 VerificationResult：实际收盘价、实际涨跌方向、相对基准价的实际涨跌幅、方向是否正确（direction_correct）、实际价格是否落入目标价区间（target_hit）

7. WHEN 验证判定完成时，THE Prediction_Verifier SHALL 将 VerificationResult 持久化后触发 Attribution_Engine 执行三层结构化归因（详见需求 12）；Prediction_Verifier 自身不执行归因逻辑，仅负责验证判定（方向是否正确、目标价是否命中）和触发归因流程

8. WHEN Attribution_Engine 归因完成时，THE Prediction_Verifier SHALL 将归因结果关联到对应的 VerificationResult 记录中，确保验证结果与归因结果一一对应

9. IF 到期日的实际价格数据不可用（如节假日、数据源故障），THEN THE Prediction_Verifier SHALL 将验证推迟至下一个有效交易日，并在报告中注明推迟原因

10. THE Data_Store SHALL 持久化所有 PredictionRecord 和 VerificationResult，pending 状态的预测记录永不自动清理

11. 预测验证和归因分析为规则引擎驱动的启发式系统，结果质量取决于 Strategy_Config 中规则的完善程度，系统不保证归因结论的因果正确性；具体实现约束如下：key_assumptions 的成立判定 SHALL 基于 Strategy_Config 中预定义的假设-指标映射规则，每条假设关联一个可量化的验证条件（如"美联储维持利率不变"映射为"联邦基金利率未变化"）；missed_factors SHALL 基于到期时新出现的、预测时未记录的信号变化自动提取，不做主观推断；market_environment 判定 SHALL 基于近 20 日价格趋势斜率和波动率的量化规则（趋势斜率 > +0.5%/日 为 bull，< -0.5%/日 为 bear，波动率 > 历史均值 2 倍为 crisis，其余为 sideways），阈值可在 Strategy_Config 中覆盖；auto_lesson SHALL 严格基于三层归因的结构化模板生成，不做自由文本推断

12. WHEN 每日报告生成时，THE Report_Generator SHALL 在报告中包含：当日新生成的预测（如有，含短/中/长期方向、目标价区间和置信度）、当日到期的历史预测验证结果（如有，含方向是否正确、目标价是否命中、归因摘要）；IF 当日无新预测触发，THEN Report_Generator SHALL 在报告中输出"信号未变化，持续观察中"状态及当前信号监控摘要（各策略信号的当前状态和距上次预测的天数）

### 需求 12：自动归因分析

**用户故事：** 作为投资者，我希望系统能在预测验证后自动分析预测正确或错误的原因，以便我能理解预测偏差的来源。

#### 术语补充

- **Attribution_Engine**: 归因引擎，负责在预测验证完成后执行三层结构化归因分析
- **SignalAttribution**: 信号层归因结果，描述预测时信号在到期时的状态变化
- **AssumptionAttribution**: 假设层归因结果，描述各关键假设的成立情况
- **MagnitudeAttribution**: 幅度层归因结果，描述实际涨跌幅与预测目标区间的偏差

#### 验收标准

1. WHEN 预测验证完成时，THE Attribution_Engine SHALL 自动执行三层归因分析并生成归因记录

2. THE Attribution_Engine SHALL 执行信号层归因：对比预测时触发的信号与到期时的信号状态，判定信号是否持续有效、提前反转、或被外部因素覆盖，归因结论使用以下枚举值之一：signals_held（信号持续有效）、signals_reversed_early（信号提前反转）、signals_overridden（信号有效但被外部因素覆盖）、signals_expired_trend_continued（信号消失但趋势惯性延续）、signals_never_materialized（信号在预测时触发，但到期时既未持续也未反转，而是从未在价格行为中体现）

3. THE Attribution_Engine SHALL 执行假设层归因：逐条检查预测时记录的 key_assumptions，基于 Strategy_Config 中预定义的假设-指标映射规则判定每条假设是否成立，并标注其对预测结果的影响程度（high/medium/low）

4. THE Attribution_Engine SHALL 执行幅度层归因：计算实际收盘价与预测目标区间的偏差百分比，偏差计算规则为：target_mid = (target_price_low + target_price_high) / 2，deviation_pct = |actual_close - target_mid| / target_mid × 100%；IF actual_close 落在 [target_price_low, target_price_high] 区间内，THEN deviation_pct 按上述公式计算但判定结果至少为 magnitude_accurate；按以下规则判定：deviation_pct < 10% 为 magnitude_accurate；10% ≤ deviation_pct < 30% 时，按预测方向分支判定：IF predicted_direction = up，THEN actual_close > target_high 为 magnitude_underestimated（低估了涨幅），actual_close < target_low 为 magnitude_overestimated（高估了涨幅）；IF predicted_direction = down，THEN actual_close < target_low 为 magnitude_underestimated（低估了跌幅），actual_close > target_high 为 magnitude_overestimated（高估了跌幅）；IF predicted_direction = sideways，THEN 首先检查区间内优先规则：IF actual_close 落在 [target_price_low, target_price_high] 区间内，THEN 判定为 magnitude_accurate（与全局区间内优先规则一致）；ELSE IF deviation_pct ≥ 30%，THEN 判定为 magnitude_severely_off（严重偏离优先级高于方向特定判定，不区分方向，统一标记为严重偏离）；ELSE actual_close 偏离区间任一方向均为 magnitude_deviated（偏离了横盘预期，不区分 over/under；此规则适用于 deviation_pct < 30% 的所有分档，包括 deviation_pct < 10% 但 actual_close 不在区间内的边界情况）

5. THE Attribution_Engine SHALL 基于三层归因结果自动生成一条 lesson 文本，严格基于结构化模板生成，仅陈述信号状态、假设成立情况和幅度偏差事实，不含主观评价或自由文本推断

6. WHEN 归因完成时，THE Attribution_Engine SHALL 触发 Experience_Accumulator 生成一条 ExperienceEntry（字段定义见需求 13.1 为权威定义）；Attribution_Engine 负责提供归因结果 JSON（含信号层、假设层、幅度层三部分）和 lesson 文本，Experience_Accumulator 负责补充 what_worked、what_failed、missed_factors、市场环境标签等经验字段并持久化；what_worked 和 what_failed 的填充规则为：what_worked = 信号层归因中 status 为 signals_held（信号持续有效）的信号名称列表；what_failed = 信号层归因中 status 为 signals_reversed_early（信号提前反转）或 signals_never_materialized（信号未兑现）的信号名称列表；signals_expired_trend_continued（信号消失但趋势惯性延续）的信号归入 what_worked（趋势延续说明信号方向判断有效，尽管信号本身已消失）；signals_overridden（信号被外部因素覆盖）的信号归入 what_failed（信号判断被外部因素否定，视为失效）；IF direction_correct = true 且 what_worked 为空（即无信号被判定为 held 或 expired_trend_continued），THEN what_worked 回退为本次预测的全部触发信号列表（视为整体有效）；IF direction_correct = false 且 what_failed 为空，THEN what_failed 回退为本次预测的全部触发信号列表（视为整体失效）

7. THE Attribution_Engine SHALL 为归因分析的每一层输出结构化 JSON，而非自由文本，以便后续经验检索和统计分析能基于字段精确匹配

### 需求 13：经验沉淀与应用

**用户故事：** 作为投资者，我希望系统能从历次预测的验证结果中自动提炼经验，并在生成新预测时参考历史经验，使预测质量随时间持续提升。

#### 术语补充

- **Experience_Accumulator**: 经验沉淀器，负责将验证结果转化为结构化经验条目
- **Experience_Loader**: 经验注入器，负责在生成新预测时检索并注入相关历史经验
- **ExperienceEntry**: 经验条目，包含归因结论、适用条件、经验权重及衰减参数
- **ExperienceSummary**: 经验摘要，对一段时间内的经验条目进行聚合统计，永久保留

#### 验收标准

1. WHEN 预测验证完成时，THE Experience_Accumulator SHALL 自动生成一条 ExperienceEntry，包含：来源预测 ID、时间维度、预测结果（correct_direction：方向正确且目标价命中 / wrong_direction：方向错误且目标价未命中 / partial_direction_hit：方向正确但实际收盘价未落入目标价区间 / partial_target_hit：方向错误但实际收盘价落入目标价区间，典型场景为 sideways 预测中实际走出明确方向但价格仍在宽幅区间内）、有效信号列表（what_worked）、失效判断列表（what_failed）、事后识别的遗漏因素（missed_factors，每条遗漏因素为一个结构体，包含 factor_name（因素名称）、factor_type（信号类型枚举）、impact（影响程度，枚举值 high/medium/low）、description（简要描述））、核心教训文本（lesson）、适用条件列表（applicable_conditions）、市场环境标签（bull / bear / sideways / crisis）、归因可信度分类（attributability，枚举值 attributable / noise / black_swan，由 Attribution_Engine 在需求 20.1 中判定并写入）

2. THE Experience_Accumulator SHALL 为每条 ExperienceEntry 设置初始权重 1.0 和衰减率（默认每月衰减 10%），权重衰减至 0.05 以下时自动标记为 archived 状态，archived 超过 1 年后可删除；权重衰减 SHALL 在以下两个时机执行：（a）月度大整理任务（需求 14.3）中批量执行所有 active 状态 ExperienceEntry 的衰减；（b）Experience_Loader 检索经验时，对检索结果按 created_at 到当前的月数实时计算衰减后权重（公式：decayed_weight = weight × (1 - decay_rate) ^ elapsed_months），用于排序和注入，但不回写数据库；数据库中的 weight 字段仅由月度整理任务更新

3. WHEN 生成新预测时，THE Experience_Loader SHALL 检索与当前场景最相关的历史经验，相关性基于：触发信号的重叠度、市场环境标签匹配度、经验权重（含衰减后的值）；检索结果按相关性排序，取前 5 条注入预测上下文

4. THE Experience_Loader SHALL 支持同类资产之间的经验迁移，迁移权重为原始权重的 0.6 倍（例如黄金 ETF 经验可迁移至其他商品类 ETF，美股个股经验可迁移至同行业其他美股，但置信度打折）；资产类别映射关系在 Strategy_Config 中可配置；IF Strategy_Config 中未配置资产类别映射关系，THEN 经验迁移功能默认禁用，不执行跨资产迁移

5. WHEN 报告生成且经验模块已启用时（Strategy_Config 中 experience_module.enabled 字段为 true，默认 true），THE Report_Generator SHALL 在"经验参考"章节输出：当前信号组合的历史准确率统计（短/中/长期分别列出）、最相关的历史经验摘要（最多 3 条）、需特别关注的风险提示（来自经验中的 missed_factors 高频项）；IF experience_module.enabled 为 false，THEN Report_Generator SHALL 跳过"经验参考"章节，不影响其他报告内容的生成

6. THE Experience_Accumulator SHALL 为经验条目打上市场环境标签，检索时优先匹配当前市场环境相同的经验；市场环境判断基于近 20 日价格趋势和波动率，规则在 Strategy_Config 中可配置

7. THE Data_Store SHALL 持久化所有 ExperienceEntry 和 ExperienceSummary；ExperienceSummary 永久保留，不参与任何清理流程

### 需求 14：定期经验整理

**用户故事：** 作为投资者，我希望系统能定期对积累的预测数据和经验条目进行整理归纳，以便我能清晰了解系统的预测能力演进情况，并保持数据库的整洁。

#### 验收标准

1. THE Skill_Engine SHALL 支持三个独立的整理执行模式：周度小整理（tidy_weekly）、月度大整理（tidy_monthly）、季度归档（tidy_quarterly）；这些模式 SHALL 通过命令行参数 --mode=tidy_weekly / --mode=tidy_monthly / --mode=tidy_quarterly 触发，由外部调度器按需调用，默认调度建议可在 README 中提供示例

2. WHEN 周度小整理触发时，THE Experience_Accumulator SHALL 执行：统计本周所有到期预测的方向准确率和目标价命中率（按短/中/长期分别统计）、更新各信号的可靠性权重（基于近 4 周的信号命中率滚动计算，可靠性权重作为独立乘数与 Strategy_Config 中的静态 weight 相乘，即实际权重 = static_weight × reliability_weight；可靠性权重持久化在 Data_Store 的 signal_reliability 表中，初始值为 1.0，范围 0.1-2.0，每周更新后覆盖写入；IF 可靠性权重表不存在或某信号无历史记录，THEN 使用默认值 1.0）、标记本周出现的异常经验条目（归因中 missed_factors 非空且任一 missed_factor 的 impact 为 high 的条目）

3. WHEN 月度大整理触发时，THE Experience_Accumulator SHALL 执行：生成当月 ExperienceSummary（包含预测总数、方向准确率、目标价命中率、最可靠信号列表、最不可靠信号列表、最佳预测条件（按市场环境标签 × 信号组合分组，取方向准确率最高的前 3 组，每组包含 market_environment、signal_combination、accuracy_rate、sample_count）、最差预测条件（结构同最佳预测条件，取方向准确率最低的前 3 组，sample_count < 3 的分组不参与排名）、核心经验列表）、对所有 ExperienceEntry 执行一次权重衰减计算、将权重衰减至 0.05 以下的条目标记为 archived

4. WHEN 季度归档触发时，THE Data_Store SHALL 执行：将 verified 状态且验证完成超过 2 年的 PredictionRecord 和 VerificationResult 压缩为季度聚合摘要（保留统计数据，删除逐条原始记录）、将 archived 状态超过 1 年的 ExperienceEntry 删除、将超过 2 年的 VerificationResult 逐条记录删除（已有季度摘要覆盖）；注意：验证完成 2 年内的记录不受季度归档影响，以确保与需求 14.5 的生命周期策略一致

5. THE Data_Store SHALL 按以下策略管理各类数据的生命周期：PredictionRecord（pending 状态永不清理；verified 状态保留 2 年完整记录，之后仅保留季度摘要，摘要保留 5 年）、VerificationResult（保留 2 年完整记录，2-5 年仅保留聚合统计）、ExperienceEntry（active 状态最长保留 3 年，超过 3 年仍为 active 的条目强制标记为 archived；archived 状态超过 1 年后删除；即一条经验的最长生命周期取决于其进入 archived 的时间点：若第 2 个月衰减至 archived，则第 14 个月删除；若始终保持 active 至第 3 年强制归档，则第 4 年删除）、ExperienceSummary（永久保留）、整理报告文件（保留 1 年后删除）

6. WHEN 任一整理任务执行完成时，THE Skill_Engine SHALL 生成整理报告，记录本次整理的执行时间、处理记录数、清理记录数、当前各类数据的存量统计，并通过已配置的通知渠道发送摘要

7. IF 外部调度器在同一时间窗口内触发主流水线任务与整理任务，THEN 任务优先级与延迟策略 SHALL 由外部调度器负责；THE Skill_Engine SHALL 仅保证每次单次执行的幂等性与日志完整性

### 需求 15：信号驱动上下文

**用户故事：** 作为投资者，我希望系统在识别机会时能标注当前信号背后的宏观驱动背景，以便我能区分"有催化的信号"和"裸跑的技术信号"，从而做出更有依据的判断。

#### 术语补充

- **Driver_Context**: 驱动上下文，描述当前信号背后的宏观或制度驱动因素
- **Event_Window**: 事件窗口，指重要宏观事件（如美联储议息、CPI、非农）前后的高风险时间段
- **Driver_Tag**: 驱动标签，对驱动类型的枚举分类（利率驱动 / 避险驱动 / 政策驱动 / 情绪驱动 / 供需驱动）

#### 验收标准

1. THE Opportunity_Analyzer SHALL 在每条 OpportunityRecord 中附加 driver_context 字段，包含：驱动标签列表（Driver_Tag，可多选）、宏观背景描述文本、当前是否处于 Event_Window（布尔值）、最近事件窗口名称及距离天数

2. THE Opportunity_Analyzer SHALL 支持在 Strategy_Config 中静态配置 Event_Window 列表，每条配置包含：事件名称、预计日期、前置窗口天数（默认 3 个交易日）、后置窗口天数（默认 2 个交易日）；系统在流水线执行时自动判断当前日期是否落入任一事件窗口；WHEN 需求 19 的动态事件采集模块启用时，THE Opportunity_Analyzer SHALL 同时查询 macro_events 表中状态为 CONFIRMED / IMMINENT / POLLING / ANALYZING 的事件记录，将其 scheduled_date 与全局默认窗口配置（前置 3 个交易日、后置 2 个交易日）组合为动态 Event_Window，与静态配置合并后统一判断；合并规则为：IF 同一事件同时存在于静态配置和 macro_events 表中（按 event_name 匹配），THEN 以静态配置的窗口参数为准（用户手动配置优先）；IF 仅存在于 macro_events 表中，THEN 使用全局默认窗口参数

3. WHEN 当前日期处于 Event_Window 内时，THE Opportunity_Analyzer SHALL 在机会记录中将 event_window_active 标记为 true，并在 Opportunity_Score 计算中对所有 bullish 信号的总分乘以 Strategy_Config 中配置的事件窗口折扣系数（默认 0.8），以反映事件窗口期间信号可靠性下降的风险

4. THE Opportunity_Analyzer SHALL 支持以下 Driver_Tag 枚举值：rate_driven（利率驱动）、safe_haven（避险驱动）、policy_driven（政策驱动）、sentiment_driven（情绪驱动）、supply_demand（供需驱动）；Driver_Tag 在 Strategy_Config 中与各策略信号关联配置，每个策略信号可关联一个或多个 Driver_Tag

5. WHEN 同一标的触发多个策略信号且 Driver_Tag 存在冲突时，THE Opportunity_Analyzer SHALL 在 OpportunityRecord 中标注 driver_conflict 字段为 true；冲突判定规则为：当同一标的的已触发信号中，存在两个或以上信号满足以下全部条件时判定为冲突：（a）两个信号的 direction 相反（一个 bullish、一个 bearish）；（b）两个信号关联的 Driver_Tag 集合无交集（即驱动来源不同）；仅 Driver_Tag 不同但 direction 相同的信号不构成冲突；THE Report_Generator SHALL 在报告中以显著方式提示用户存在驱动冲突，列出冲突信号对及其各自的 Driver_Tag 和 direction

6. IF Strategy_Config 中未配置任何 Event_Window，THEN THE Opportunity_Analyzer SHALL 正常执行机会分析，event_window_active 默认为 false，不影响现有 Opportunity_Score 计算逻辑

7. 首版采用纯配置驱动模式，所有事件窗口、驱动标签和宏观背景均来自 Strategy_Config 中的静态配置，系统不主动抓取或推断外部宏观事件；宏观背景描述文本 SHALL 由系统基于已配置的 Event_Window 和 Driver_Tag 自动拼接生成，不接入外部宏观数据源；未来版本可扩展为半自动推断模式，但首版不在范围内；注：当需求 19（新闻驱动与动态事件采集）实施后，本条"纯配置驱动"限制将被解除，静态配置继续作为动态采集的补充共存，详见需求 19.10

### 需求 16：跨市场背离检测

**用户故事：** 作为投资者，我希望系统能检测多个相关市场之间的异常背离，以便我能在市场定价逻辑即将发生修正之前收到预警。

#### 术语补充

- **Market_Pair**: 市场对，由两个具有历史相关性的标的组成，用于背离检测
- **Divergence_Signal**: 背离信号，当两个相关市场的价格方向或相关系数出现异常分叉时触发
- **Rolling_Correlation**: 滚动相关系数，基于配置的滚动窗口计算两个标的收益率的皮尔逊相关系数

#### 验收标准

1. THE Opportunity_Analyzer SHALL 支持跨市场背离检测策略（CrossMarketDivergenceStrategy），该策略基于 Market_Pair 配置，计算两个标的在滚动窗口内的 Rolling_Correlation，当相关系数相对历史均值的偏离超过配置阈值时触发 Divergence_Signal

2. THE Opportunity_Analyzer SHALL 支持在 Strategy_Config 中配置 Market_Pair 列表，每对配置包含：标的 A 代码、标的 B 代码、滚动窗口天数（默认 20 个交易日）、历史基准窗口天数（默认 120 个交易日，用于计算相关系数历史均值和标准差）、触发阈值（默认相关系数偏离历史均值 1.5 个标准差）

3. WHEN CrossMarketDivergenceStrategy 触发时，THE Opportunity_Analyzer SHALL 生成 Divergence_Signal，包含：标的 A 和 B 的代码、当前滚动相关系数、历史相关系数均值、偏离标准差数、背离方向（correlation_drop 表示相关性下降、correlation_spike 表示相关性异常上升）

4. THE Opportunity_Analyzer SHALL 将 Divergence_Signal 作为独立策略信号纳入 Opportunity_Score 或 Risk_Score 相关判断，具体方向 SHALL 在 Strategy_Config 中显式配置，默认权重 0.2；IF Strategy_Config 中未为某 Market_Pair 显式配置 Divergence_Signal 的方向（bullish/bearish），THEN 该 Divergence_Signal 默认作为 bearish 信号纳入 Risk_Score 计算（即默认视为风险信号），并在日志中记录警告提示用户补充方向配置；CrossMarketDivergenceStrategy 适用于所有资产类别，不受资产类别兼容性限制

5. IF 任一 Market_Pair 中的标的历史数据不足以覆盖基准窗口天数，THEN THE Opportunity_Analyzer SHALL 跳过该 Market_Pair 的背离检测，记录警告日志说明数据不足原因，不影响其他策略的执行

6. THE Opportunity_Analyzer SHALL 在 OpportunityRecord 的 driver_context 中附加背离检测结果摘要，说明哪些市场对出现背离及背离程度，以便 Report_Generator 在报告中提供结构化解释

### 需求 17：产品机制风险监控

**用户故事：** 作为投资者，我希望系统能监控投资标的的产品机制状态，以便我能及时发现申赎限制、ETF 溢价异常等非价格风险，避免在产品层面踩坑。

#### 术语补充

- **Product_Risk**: 产品机制风险，指因产品规则、交易通道或申赎机制变化导致的非价格类风险
- **ETF_Premium_Monitor**: ETF 溢价监控器，检测场内 ETF 的实时溢价率或折价率是否超出正常范围
- **Fund_Scale_Monitor**: 基金规模监控器，检测场外基金规模的异常缩水（已在需求 3.3 中定义，本需求扩展其风险分类）
- **Risk_Type**: 风险类型主分类枚举，用于区分 price（价格风险）、product（产品机制风险）、liquidity（流动性代理风险）；事件窗口状态通过独立的 event_context 布尔字段表示，不作为并列的风险类型
- **event_context**: 事件上下文标记（布尔值），表示该风险预警是否发生在 Event_Window 期间，与 risk_type 正交组合使用（如 risk_type=price + event_context=true 表示"事件窗口中的价格风险"）

#### 验收标准

1. THE Risk_Monitor SHALL 支持 ETF 溢价折价监控，当场内 ETF 的溢价率或折价率超过 Strategy_Config 中配置的阈值时（默认溢价超过 +1.5% 或折价超过 -1.5%）触发 Product_Risk 预警；ETF 溢价率数据通过 AkShare 采集，采集失败时记录警告日志并跳过该标的；ETF 溢价折价监控仅适用于 A 股场内 ETF；对于美股 ETF 和黄金代理标的（如 GLD），THE Risk_Monitor SHALL 跳过溢价监控并在日志中记录说明（AkShare 不覆盖美股 ETF 溢价数据）

2. THE Risk_Monitor SHALL 为每条 RiskAlert 附加 risk_type 字段和 event_context 字段；risk_type 枚举值为：price（价格风险，对应波动率、回撤、VaR、夏普比率等现有指标）、product（产品机制风险，对应 ETF 溢价、基金规模缩水）、liquidity（流动性代理风险，对应成交量萎缩与波动率放大的组合信号）；event_context 为布尔值，WHEN 预警触发时当前日期处于 Event_Window 内，THEN event_context SHALL 设为 true，否则为 false；risk_type 和 event_context 字段在预警通知和报告中均须输出

3. THE Risk_Monitor SHALL 支持流动性代理风险检测：当标的近 5 日平均成交量相对近 20 日平均成交量萎缩超过配置阈值（默认 50%），且同期价格波动率相对近 20 日均值放大超过配置阈值（默认 30%）时，触发 liquidity 类型的 RiskAlert；该检测适用于股票和场内 ETF，不适用于场外基金

4. WHEN event_context 为 true 时，THE Risk_Monitor SHALL 在 RiskAlert 中附加 event_window_name 字段，说明当前处于哪个事件窗口，以便用户区分事件驱动的临时风险与结构性风险

5. IF 标的资产类别为场外基金，THEN THE Risk_Monitor SHALL 跳过 ETF 溢价监控和流动性代理风险检测，仅执行基金规模缩水预警（需求 3.3 已定义）和价格类风险指标计算

6. THE Alert_Dispatcher SHALL 在预警通知中包含 risk_type 和 event_context 字段，使用户能在收到通知时立即区分风险类型及是否处于事件窗口，无需查阅完整报告

### 需求 18：报告结构化解释

**用户故事：** 作为投资者，我希望系统生成的报告不只告诉我"触发了什么指标"，还能解释"为什么触发、属于哪类风险、失效条件是什么"，以便我能做出更有依据的决策，而不是盲目响应指标报警。

#### 术语补充

- **Signal_Explanation**: 信号解释，对每条机会信号或风险预警的结构化说明，包含驱动背景、风险类型和失效条件
- **Invalidation_Condition**: 失效条件，描述当前信号在何种情况下应视为无效或需要重新评估

#### 验收标准

1. THE Report_Generator SHALL 在每条机会记录的输出中包含 Signal_Explanation，格式为：驱动背景（driver_context 的文字摘要）、触发信号列表（各信号名称及强度）、Opportunity_Score 及其构成、失效条件（Invalidation_Condition，描述哪些情况会使该机会信号失效）、是否处于事件窗口（event_window_active）

2. THE Report_Generator SHALL 在每条风险预警的输出中包含 Signal_Explanation，格式为：风险类型（risk_type）、事件上下文（event_context）、风险描述（说明为何当前值触发预警）、失效条件（描述风险何时可视为解除）、建议关注点（基于 risk_type 和 event_context 给出差异化提示：price 类提示止损位，product 类提示产品替代方案，event_context=true 时提示事件结束时间，liquidity 类提示成交量恢复条件）

3. THE Report_Generator SHALL 在报告摘要章节输出当前市场整体结构判断，包含：处于事件窗口的标的数量及事件名称、触发跨市场背离的市场对列表、各 risk_type 的预警数量分布（price / product / liquidity 分别计数）及 event_context=true 的预警数量

4. WHEN 某标的同时存在机会信号和风险预警时，THE Report_Generator SHALL 在该标的的分析小节中生成综合判断说明，明确指出机会信号与风险预警之间是否存在矛盾，并提示用户优先关注 risk_type 为 product 的预警以及 event_context=true 的预警

5. THE Report_Generator SHALL 支持在 Strategy_Config 中配置 Invalidation_Condition 模板，按 Driver_Tag 和 risk_type 的组合预设失效条件描述文本；IF 未配置对应模板，THEN Report_Generator SHALL 使用通用失效条件描述："当触发该信号的核心指标回归正常阈值范围时，信号视为失效"

### 需求 19：新闻驱动与动态事件采集

**用户故事：** 作为投资者，我希望系统能自动采集宏观事件日历并在事件发生后主动获取新闻报告进行分析，以便我能及时了解事件对市场的实际影响，而不是依赖手动维护静态配置。

注：本需求为在需求 15 静态配置驱动方案之上的扩展能力，可按版本计划后续启用；当本需求未启用时，系统仍按需求 15.7 的纯配置驱动模式运行。

#### 术语补充

- **EventTracker**: 事件追踪器，负责维护宏观事件的完整生命周期状态，从预期到关闭
- **NewsCollector**: 新闻采集器，负责在事件发布后从外部数据源获取相关新闻报告
- **MacroContextBuilder**: 宏观上下文构建器，将采集到的新闻内容转化为结构化 Driver_Context
- **EventLifecycleStatus**: 事件生命周期状态枚举（SCHEDULED / CONFIRMED / IMMINENT / POLLING / ANALYZING / CLOSED / STALLED / RESCHEDULED）
- **NewsSignal**: 新闻信号，由 MacroContextBuilder 从新闻内容中提取的结构化信号，包含情感倾向和 Driver_Tag

#### 验收标准

1. THE EventTracker SHALL 维护宏观事件的生命周期状态机，状态流转规则如下：SCHEDULED（已排期，距发布日超过 7 天）→ CONFIRMED（每周同步确认，距发布日 ≤ 7 天）→ IMMINENT（发布日前一天确认后）→ POLLING（事件发布日当天，开始轮询新闻）→ ANALYZING（获取到新闻报告后）→ CLOSED（分析完成）；异常状态：STALLED（轮询 3 次未获取到报告）、RESCHEDULED（发现事件日期变更，THE EventTracker SHALL 在更新事件日期后，根据新日期与当前日期的距离自动回退状态：IF 新日期距当前 > 7 天 THEN 回退为 SCHEDULED；IF 新日期距当前 ≤ 7 天 THEN 回退为 CONFIRMED；IF 新日期为当天 THEN 直接置为 POLLING）

2. THE EventTracker SHALL 按以下频率执行事件日历同步：（a）每周执行一次全量同步，采集未来 30 天内的宏观事件列表（美联储议息、CPI、非农、PCE 等），更新 EventLifecycleStatus 为 SCHEDULED 或 CONFIRMED；同步操作 SHALL 在 tidy_weekly 模式中作为扩展步骤执行；（b）当事件进入 CONFIRMED 状态后，在发布日前一天的主流水线执行时，THE EventTracker SHALL 再次确认该事件的日期是否发生变更；IF 发现变更，THEN 更新事件日期并将状态置为 RESCHEDULED，在当日日报中以显著方式提醒用户；IF 日期未发生变更，THEN THE EventTracker SHALL 将事件状态从 CONFIRMED 推进为 IMMINENT；（c）事件日历数据源优先使用 Investing.com 经济日历（通过 NewsCollector 采集），备用源为 Forex Factory；IF 所有数据源不可用，THEN EventTracker SHALL 保持现有事件记录不变，记录警告日志，不清空已有事件，并回退到 Strategy_Config 中的静态 Event_Window 配置（需求 15.2）作为补充，在日志中注明已启用静态配置降级模式

3. WHEN 事件进入 IMMINENT 状态时，THE Report_Generator SHALL 在当日日报的摘要章节中以显著方式提醒用户：明日将发生的事件名称、预计发布时间、可能影响的标的列表（基于 Strategy_Config 中 Driver_Tag 与标的的关联配置）

4. WHEN 事件到达发布日时，THE EventTracker SHALL 将状态置为 POLLING，并在每次主流水线执行时（包括 external_schedule 和 manual 模式）检查是否存在 POLLING 状态的事件，若存在则触发 NewsCollector 执行一次采集尝试；采集结果处理规则如下：WHEN 成功获取到包含事件数据的新闻报告时，将状态置为 ANALYZING，触发 MacroContextBuilder 执行分析，并将 poll_count 重置为 0；IF 本次采集未获取到有效报告，THEN 将 poll_count 递增 1 并持久化；IF poll_count ≥ 3，THEN 将状态置为 STALLED，通过 Alert_Dispatcher 向用户推送预警（预警内容包含：事件名称、预计发布时间、已轮询次数、轮询失败原因）；STALLED 状态的恢复规则：在下次主流水线执行时，THE EventTracker SHALL 自动将 STALLED 事件的 poll_count 重置为 0 并将状态回退为 POLLING，重新开始采集尝试；IF 同一事件累计进入 STALLED 状态 2 次（即总共轮询 6 次仍未获取到报告），THEN 将状态置为 CLOSED 并在报告中标注"事件数据采集失败，已自动关闭"，不再重试；用户也可通过命令行参数 --close-event=<event_id> 手动将任意状态的事件强制置为 CLOSED；注意：轮询计数跨多次独立 Skill 执行累计，不在单次执行内以 sleep 方式等待，以符合系统的快照式执行模型

5. WHEN MacroContextBuilder 完成新闻分析时，THE EventTracker SHALL 将状态置为 ANALYZING，MacroContextBuilder SHALL 输出结构化 NewsSignal，包含：情感倾向（bullish / bearish / neutral）、Driver_Tag 列表、关键数据摘要（如实际值 vs 预期值）、影响强度（0.0-1.0）；NewsSignal SHALL 作为新的 StrategySignal 注入 Opportunity_Analyzer，direction 字段映射自情感倾向，strength 字段映射自影响强度，weight 默认 0.3（可在 Strategy_Config 中覆盖）；NewsSignal 的有效期为事件发布日起至事件状态置为 CLOSED 为止（即 event_triggered 流水线执行完成后）；WHEN 事件状态置为 CLOSED 时，该 NewsSignal 不再参与后续主流水线的 Opportunity_Score 计算，Opportunity_Analyzer 应将其从当前活跃信号列表中移除；IF MacroContextBuilder 未能解析出有效的 affected_symbols，THEN NewsSignal SHALL 不注入 Opportunity_Analyzer，系统仅记录 warning 日志并保留事件审计记录；注：此设计有意保守——系统为快照式执行模型，NewsSignal 的影响已体现在 event_triggered 报告中；若事件影响持续数天（如 CPI 超预期），用户应在 Strategy_Config 中手动配置对应的 Event_Window 和 Driver_Tag 来捕捉后续影响，而非依赖 NewsSignal 持续存活

6. WHEN NewsSignal 注入完成后，THE Skill_Engine SHALL 立即触发一次完整流水线执行（执行模式标记为 event_triggered），生成事件驱动报告并通过 Alert_Dispatcher 推送给用户；WHEN event_triggered 流水线执行完成（报告生成并推送成功）时，THE EventTracker SHALL 将该事件状态从 ANALYZING 置为 CLOSED；IF event_triggered 流水线执行失败，THEN 系统 SHALL 在该次失败结束时立即将 event_triggered_fail_count 递增 1 并持久化，事件状态保持 ANALYZING，在下次主流水线执行时重试 NewsSignal 注入和流水线触发；IF 同一事件的 event_triggered 流水线累计失败 3 次，THEN 将状态置为 CLOSED 并在报告中标注"事件驱动流水线执行失败，已自动关闭"，不再重试；event_triggered 模式 SHALL 在需求 7.3 的执行模式枚举中新增，日志记录规则与其他模式一致

7. THE NewsCollector SHALL 支持以下新闻数据源，按优先级顺序尝试：Tavily Search API（首选，支持结构化搜索）、News Aggregator（备用）；采集关键词 SHALL 基于事件名称和相关标的代码自动生成；IF 所有新闻数据源均不可用，THEN 状态置为 STALLED，处理规则同验收标准 4；Tavily Search API 免费 tier 约 1000 次/月，Strategy_Config 中 SHALL 支持配置 tavily_api_key 字段；IF 未配置 tavily_api_key，THEN 系统使用免费 tier 并在启动时输出提示日志说明调用次数限制

8. THE EventTracker SHALL 将所有事件记录持久化到 Data_Store 的 macro_events 表，包含字段：event_id（主键）、event_name、event_type（fed / cpi / nonfarm / pce / other）、scheduled_date、actual_date（发布后更新）、status（EventLifecycleStatus）、poll_count（INTEGER，默认 0，记录 POLLING 状态下已执行的采集尝试次数，跨多次 Skill 执行累计，达到 3 次后触发 STALLED）、stalled_count（INTEGER，默认 0，记录累计进入 STALLED 状态的次数，达到 2 次后自动 CLOSED）、event_triggered_fail_count（INTEGER，默认 0，记录 ANALYZING 状态下 event_triggered 流水线累计失败次数，达到 3 次后自动 CLOSED）、news_signal_json（NewsSignal 序列化，分析完成后填入）、created_at、updated_at；事件记录保留周期与历史价格数据一致（默认 365 天）；动态采集事件的 Event_Window 范围使用 Strategy_Config 中的全局默认值（前置窗口 3 个交易日、后置窗口 2 个交易日，与需求 15.2 一致），不在 macro_events 表中单独存储窗口配置；若需为特定动态事件自定义窗口范围，用户应在 Strategy_Config 的静态 Event_Window 列表中手动配置该事件

9. THE EventTracker SHALL 支持在 Strategy_Config 中配置事件类型白名单（默认包含 fed / cpi / nonfarm / pce），仅追踪白名单内的事件类型；用户可在 Strategy_Config 中新增自定义事件类型及其采集关键词

10. 需求 15.7 中"首版采用纯配置驱动模式"的限制 SHALL 在本需求实施后解除；需求 15.2 中的静态 Event_Window 配置 SHALL 继续支持，作为动态采集的补充（用户手动配置的事件优先级高于自动采集的事件，两者可共存）

### 需求 20：归因系统约束（防叙事谬误）

**用户故事：** 作为投资者，我希望系统的经验沉淀模块能区分"可学习的预测偏差"和"随机噪声或黑天鹅"，避免系统对不可归因的偏差强行构建因果解释，导致经验库质量下降、预测越来越偏。

#### 术语补充

- **Attributability**: 归因可信度分类，标注每条 ExperienceEntry 的偏差是否具有可学习价值（attributable / noise / black_swan）
- **ConsistencyScore**: 一致性评分，衡量某信号在历史归因中结论的稳定性，用于识别归因不稳定的信号

#### 验收标准

1. THE Attribution_Engine SHALL 在生成每条 ExperienceEntry 时，同时判定并写入 attributability 字段，判定规则如下：（a）IF 实际涨跌幅（actual_change_pct）的绝对值超过该标的近 60 日收益率标准差的 3 倍，THEN attributability = "black_swan"；IF 该标的历史数据不足 60 日，THEN 使用实际可用天数（最少 20 日）计算收益率标准差；IF 可用天数 < 20 日，THEN 跳过 black_swan 判定（即不会被判定为 black_swan），直接进入后续规则判定，并在归因记录中标注 "insufficient_data_for_black_swan_check"；（b）ELSE IF 三层归因（信号层、假设层、幅度层）均未找到明确的解释因素（即 signal_verdict IN (signals_overridden, signals_never_materialized) 且所有 assumption_checks.held = false 且 magnitude_verdict = magnitude_severely_off），THEN attributability = "noise"；（c）OTHERWISE attributability = "attributable"；attributability 字段 SHALL 持久化到 experience_entries 表（新增字段）

2. THE Experience_Accumulator 在执行周度信号可靠性权重更新时（需求 14.2），SHALL 仅使用 attributability = "attributable" 的 ExperienceEntry 参与 signal_reliability 权重计算；attributability 为 "noise" 或 "black_swan" 的条目 SHALL 被排除在权重更新之外，但仍保留在数据库中供审计查阅

3. THE signal_reliability 表 SHALL 新增 consistency_score 字段（REAL，默认 1.0，范围 0.0-1.0），计算规则为：对于某个特定信号，取其近 N 次（默认 N=10，可在 Strategy_Config 中覆盖）参与 attributable 归因的记录中，该信号被判定的信号层归因状态（即需求 12.2 中按单个信号独立判定的枚举值：signals_held / signals_reversed_early / signals_overridden / signals_expired_trend_continued / signals_never_materialized）出现频率最高的枚举值占比（即出现次数最多的枚举值次数 / 总次数）；IF 某信号的 attributable 样本数 < 5，THEN consistency_score 保持默认值 1.0，不执行计算更新（与需求 20.4 的最小样本门槛保持一致）；consistency_score 在每次周度整理时更新；IF 某信号的 consistency_score < 0.4，THEN 该信号的 reliability_weight 上限 SHALL 被限制为 1.0（即不允许放大），无论其命中率如何；sample_count_4w 仅统计近 4 周内 attributability = "attributable" 且实际参与命中率计算的样本，不包含 noise 或 black_swan 条目

4. THE Experience_Accumulator SHALL 在最小样本门槛约束下更新 reliability_weight：IF 某信号的 attributable 样本数（sample_count_attributable，仅计 attributability = "attributable" 的记录）< 5，THEN 该信号的 reliability_weight SHALL 不得超过 1.0（即不得放大）；WHEN sample_count_attributable ≥ 5 时，reliability_weight 方可根据命中率突破 1.0 上限（最高 2.0）；此约束 SHALL 覆盖需求 14.2 中的原始权重更新规则

5. THE Report_Generator SHALL 在"经验参考"章节（需求 13.5）中新增归因质量提示：输出当前信号组合中 consistency_score < 0.4 的信号列表，并标注"该信号历史归因结论不稳定，参考价值有限"；输出近期 black_swan 和 noise 类条目的数量，提示用户近期市场存在较多不可归因的随机扰动

6. WHEN 生成 auto_lesson 文本时（需求 12.5），THE Attribution_Engine SHALL 在 attributability 为 "noise" 或 "black_swan" 的条目中，在 auto_lesson 开头强制添加免责前缀："【归因可信度：{attributability}】本次偏差被判定为{noise: 随机噪声 / black_swan: 黑天鹅事件}，以下归因仅供参考，不建议作为信号调整依据。"；attributable 条目的 auto_lesson 格式保持需求 12.5 原有规则不变
