# LaplacesSector 设计文档

## 数据源：长桥（LongPort）

### 鉴权

长桥使用三要素鉴权，凭证复用 AutoTrade 项目的配置：

```
APP_KEY:     c977211dbd256ba14524ccb9bff78f30
APP_SECRET:  e6df4e21648bf02ecbec1ff5f5100cbde9a8e79571f437ec6cfa03642b90edbe
ACCESS_TOKEN: m_eyJ...(JWT，从 .env 读取，过期后需刷新)
```

ACCESS_TOKEN 会过期。刷新方式：长桥 App 内重新登录获取。

### 会用到的 LongPort SDK 接口

| 接口 | 用途 | 关键返回字段 |
|---|---|---|
| `QuoteContext.security_list(Market.CN)` | 获取全部 A 股列表 | `symbol`, `name_cn`, `name_en` |
| `QuoteContext.static_info(symbols)` | 个股基本面元数据 | `board`, `exchange`, `eps`, `eps_ttm`, `bps`, `dividend_yield`, `total_shares`, `circulating_shares`, `lot_size`, `currency` |
| `QuoteContext.calc_indexes(symbols, indexes)` | 批量获取量化指标 | `PeTtmRatio`, `PbRatio`, `TotalMarketValue`, `TurnoverRate`, `ChangeRate`, `FiveDayChangeRate`, `YtdChangeRate`, `Volume`, `Turnover`, `CapitalFlow`, `VolumeRatio`, `Amplitude`, `DividendRatioTtm` |
| `QuoteContext.quote(symbols)` | 实时行情 | `last_done`, `open`, `high`, `low`, `prev_close`, `volume`, `turnover`, `timestamp`, `trade_status` |
| `QuoteContext.candlesticks(symbol, period, count, adjust_type)` | K 线数据 | OHLCV + timestamp |
| `QuoteContext.history_candlesticks_by_date(symbol, period, adjust_type, start, end)` | 历史 K 线（按日期） | 同上 |
| `QuoteContext.market_temperature(Market.CN)` | 全市场温度 | `temperature`, `sentiment`, `valuation`, `description` |
| `QuoteContext.capital_flow(symbol)` | 个股日内资金流向 | `inflow` 时序数据 |
| `QuoteContext.capital_distribution(symbol)` | 个股资金分布 | `capital_in`, `capital_out` |

### 板块数据获取策略

长桥没有直接的"板块涨跌幅排名"接口，需要自行聚合：

```
security_list(Market.CN)
    → 获取全部 A 股 symbol 列表
        ↓
static_info(symbols) 
    → 每只股票的 board 字段（行业/板块归属）
        ↓
calc_indexes(symbols, [ChangeRate, TurnoverRate, CapitalFlow, ...])
    → 每只股票的当日表现
        ↓
按 board 分组聚合
    → 板块平均涨跌幅、资金净流入、成交额
    → 生成热力图 / 云图数据
```

**优化策略**：
- 股票→板块映射表变化频率极低（季度调整），全量拉一次后缓存到本地 SQLite/JSON
- 每日只需增量更新 `calc_indexes`（涨跌幅等动态指标）
- 首次全量同步可能涉及 5000+ 只股票，需分批调用（SDK 单次能传多少 symbols 待验证）

---

## 系统架构

```
┌──────────────────────────────────────────┐
│             CLI / Web Dashboard           │
├──────────────────────────────────────────┤
│              核心引擎层                    │
│  ┌──────────┬──────────┬──────────────┐  │
│  │ 板块引擎  │ 个股分析  │  估值引擎     │  │
│  │ Sector   │ Stock    │  Valuation   │  │
│  │ Engine   │ Analyzer │  Engine      │  │
│  ├──────────┴──────────┴──────────────┤  │
│  │         策略 & 回测引擎              │  │
│  │         Strategy + Backtest        │  │
│  └────────────────────────────────────┘  │
├──────────────────────────────────────────┤
│              数据层                       │
│  ┌──────────┬──────────┬──────────────┐  │
│  │ 数据采集  │ 缓存管理  │  定时任务     │  │
│  │ Fetcher  │ Cache    │  Scheduler   │  │
│  └──────────┴──────────┴──────────────┘  │
├──────────────────────────────────────────┤
│         LongPort SDK (QuoteContext)       │
│              A股 (Market.CN)              │
└──────────────────────────────────────────┘
```

### 各层职责

**数据层**：
- 封装 LongPort SDK 调用，统一错误处理和重试
- 本地缓存：股票列表 + board 映射（慢变）、日级别行情快照（按天存）
- 定时任务：盘后自动拉取当日数据、更新缓存

**引擎层**：
- 板块引擎：按 board 聚合，输出板块排名、资金流向、热力图数据
- 个股分析：基本面评分卡、技术面指标、机构动向
- 估值引擎：多模型并行估值，输出综合结论
- 策略引擎：多因子打分 → 操作信号 → 仓位建议

**展示层**：
- 先做 CLI（每日市场速览、个股查询）
- 后续 Streamlit Web 看板

---

## 模块划分

### 模块一：数据基础 `backend/data/`

**目标**：把 A 股数据稳定地拉到本地。

| 子任务 | 说明 |
|---|---|
| `fetcher.py` | 封装 LongPort SDK 调用，统一接口 |
| `cache.py` | 本地缓存层。股票列表/board 映射 → JSON 文件；日行情 → SQLite |
| `sync.py` | 全量同步脚本：首次拉全部股票列表 + static_info + 当日 calc_indexes |
| `scheduler.py` | 定时任务：交易日盘后自动同步 |
| `cn_stock_list.json` | 缓存：全 A 股 symbol → name → board 映射 |
| `market_snapshot.db` | 缓存：每日板块/个股行情快照 |

**关键问题待验证**：
- `calc_indexes` 一次最多传多少个 symbols？（决定分多少批）
- `board` 字段的具体值长什么样？粒度是申万一级行业还是其他分类？
- API 频率限制？

### 模块二：板块异动 `backend/models/sector.py`

**输入**：当日全市场 calc_indexes + 股票→board 映射
**输出**：
- 行业板块涨幅排名（Top/Bottom N）
- 概念板块热度变化
- 主力资金净流入/流出排名
- 板块轮动热力图数据（JSON 格式，前端可直接渲染）
- 异常放量板块预警

**计算逻辑**：
```
板块平均涨跌幅 = mean(板块内所有股票的 ChangeRate)
板块资金净流入 = sum(板块内所有股票的 CapitalFlow)
板块成交额   = sum(板块内所有股票的 Turnover)
板块换手率   = mean(板块内所有股票的 TurnoverRate)
```

### 模块三：个股分析 `backend/models/stock.py`

**基本面评分卡**：

| 维度 | 指标 | 数据来源 |
|---|---|---|
| 盈利能力 | ROE、毛利率、净利率趋势 | 财报数据（需额外数据源，长桥暂不提供完整财报） |
| 成长性 | 营收/利润 CAGR | 财报/分析师预期 |
| 估值 | PE 分位数、PB 分位数 | `calc_indexes` + 历史数据 |
| 质量 | 经营现金流/净利润 | 财报 |
| 技术面 | 均线排列、量价关系、MACD/RSI | `candlesticks` 自行计算 |
| 机构 | 北向资金持仓变化 | 需额外数据源 |

**注意**：长桥 SDK 提供 PE/PB/市值/股息率等核心指标，但**完整三表数据（利润表、资产负债表、现金流量表）需要额外数据源**。Phase 1 先用长桥能拿到的指标，后续再补充。

### 模块四：估值引擎 `backend/models/valuation.py`

详见 `docs/valuation-models.md`。

### 模块五：策略引擎 `backend/strategy/`

| 子模块 | 说明 |
|---|---|
| `scoring.py` | 多因子打分：基本面 + 估值 + 技术 + 资金，加权求和 |
| `signal.py` | 操作信号：综合分数 → 买/加仓/持有/减仓/卖 |
| `position.py` | 仓位计算：凯利公式 / 等权重 / 风险平价 |
| `stop_loss.py` | 止损止盈价位：ATR / 支撑压力位 |
| `backtest.py` | 回测框架：历史数据回放，输出收益/回撤/夏普/胜率 |

---

## 数据流

### 每日流程（盘后）

```
1. scheduler 触发（收盘后 30 分钟）
2. 检查交易日历 → 是交易日则继续
3. sync.py:
   a. 拉取全市场 calc_indexes（涨跌幅/PE/PB/资金/换手率）
   b. 如果缓存无 board 映射 → 拉 static_info 全量
   c. 写入 market_snapshot.db（按日期分区）
4. sector.py:
   a. 读取当日 snapshot + board 映射
   b. 按 board 聚合 → 板块排名
   c. 检测异动 → 记录预警
5. 生成每日市场速览报告（CLI 输出 / Markdown）
```

### 个股查询流程（按需）

```
1. 用户输入股票代码/名称
2. static_info → 基本信息（board, EPS, BPS, 股息率）
3. calc_indexes → PE/PB/市值/换手率/涨跌幅
4. candlesticks → 技术面指标计算
5. valuation.py → 多模型并行估值
6. scoring.py → 综合打分
7. 输出分析报告
```

---

## 待办 & 风险

- [ ] 验证 LongPort Token 是否有效（.env 中的 token 可能是新的）
- [ ] 验证 `board` 字段的实际格式和粒度
- [ ] 验证 `calc_indexes` 单次调用的 symbols 上限
- [ ] 验证 API 频率限制
- [ ] 财报数据（三表）需要额外数据源 — 先用长桥现有指标 Phase 1，后续评估 Tushare/AKShare
- [ ] 概念板块映射 — 长桥的 board 可能是行业分类，概念板块（低空经济、AI 等）可能需要自行维护映射表
