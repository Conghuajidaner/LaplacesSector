# LaplacesSector

A 股量化分析工具。数据源：长桥 LongPort SDK（A股）。

## 核心使用场景

1. **看研报** — 获取个股基本面/财务数据，辅助阅读卖方研报
2. **看异动** — 监控涨跌停、长下影线、放量等异常信号
3. **小仓位轮动** — 基于技术面信号 + 板块轮动的短线交易

不是深度价值投资工具，更偏技术面异动捕捉和快速轮动。

## 项目结构

```
LaplacesSector/
├── README.md
├── CLAUDE.md                    # 本文件，Claude Code 自动读取
├── .env                         # LongPort 凭证 + 配置
├── requirements.txt
├── docs/
│   ├── design.md                # 系统设计
│   └── valuation-models.md      # 估值模型方法论
├── backend/
│   ├── config.py                # 配置加载
│   ├── data/
│   │   ├── fetcher.py           # LongPort SDK 封装
│   │   ├── cache.py             # 本地缓存
│   │   └── sync.py              # 全量同步脚本
│   ├── models/
│   │   ├── sector.py            # 板块异动分析
│   │   ├── stock.py             # 个股分析
│   │   ├── valuation.py         # 估值引擎
│   │   └── scanner.py           # 异动扫描（涨跌停/长下影线/天地板）
│   └── strategy/
│       ├── scoring.py           # 多因子打分
│       ├── signal.py            # 操作信号
│       └── backtest.py          # 回测
├── notebooks/                   # Jupyter 探索分析
└── config/
    └── sector_indices.json      # 板块指数映射表
```

## 待办

### 数据源
- [x] **龙虎榜数据**：AKShare `stock_lhb_detail_em` / `stock_lhb_ggtj_sina` ✅
  - 每日龙虎榜详情（上榜原因、净买额、机构/游资属性）
  - 个股上榜次数统计
  - 活跃营业部排名
  - 注意：东方财富接口偶尔不稳定，已加重试
- [ ] **个股→申万行业映射**：长桥 `board` 字段是交易所板块，非行业分类

### 财报分析 & Claude Code 集成
- [x] Claude 估值技能 `.claude/skills/valuation-analysis.md` ✅
  - DCF/PE/PB/PEG/Graham/EV_EBITDA 五种模型完整方法论
  - 数据质量检查（现金流/存货/应收/商誉）
  - 趋势判断框架（营收/毛利/ROE/现金流）
  - 风险提示清单
  - 结构化 JSON 输出
- [x] 财报上传接口（Streamlit, 个股页面） ✅
  - 支持 PDF/Excel/CSV/TXT
  - 存储到 `data/reports/{symbol}/`
- [x] 触发器脚本 `scripts/analyze_report.py` ✅
  - 读取财报 + 市场缓存 → 组装 prompt → 调用 Claude CLI
- [ ] Claude Code 全流程联调测试
- [ ] 财报上传后自动触发 Claude 分析（目前需手动执行脚本）
- [ ] 网页端一键触发 Claude 分析（而非复制命令到终端）
- [ ] 分析结果 visual 化（前端展示 Claude 输出的估值报告）

### 异动扫描 `backend/models/scanner.py`
- [ ] **涨跌停筛选**：change_rate ≈ ±10%（主板）或 ±20%（科创/创业）
- [ ] **天地板检测**：日内高触涨停 + 低触跌停（或反之），需日内 K 线
- [ ] **长下影线识别**：`(min(open,close) - low) / (high - low) > 0.6` 且 `close ≈ open`
- [ ] **放量异动**：当日成交量超过 N 日均量 2 倍以上
- [ ] **龙虎榜 + 形态共振**：长下影线 + 机构席位净买入 = 高信号

### 板块轮动
- [ ] 板块排名变化追踪（连续走弱后突然放量领涨 → 反转信号）
- [ ] 板块内龙头股识别（涨得最早、涨得最多的那个）

## 数据能力速查

### LongPort SDK 已验证可用
- `security_list(Market.CN)` → 8088 只 A 股
- `static_info` → EPS, BPS, 每股股利, 股本, board（交易所板块）
- `calc_indexes` → PE, PB, 市值, 换手率, 涨跌幅(日/YTD), 资金流向, 振幅
- `quote` → 实时价/开/高/低/昨收/成交额
- `candlesticks` → K 线（日/周/月），可用于计算技术形态
- `market_temperature` → 全市场温度/情绪/估值水平
- `capital_flow` → 日内资金流入流出时序

### LongPort SDK 不支持的
- 龙虎榜
- 申万/中信行业分类
- 完整三表财务数据（利润表/资产负债表/现金流量表）
- 日内分时数据（只有日线 OHLCV）

## 开发约定

- Python 3.12+
- 数据缓存到 `data/` 目录（JSON + SQLite）
- 所有 LongPort 调用经过 `backend/data/fetcher.py` 统一封装
- 敏感信息放 `.env`（gitignore）
- 有好的建议随时提，不拘泥于现有设计
