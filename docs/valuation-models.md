# 估值模型方法论 & 实现计划

## 为什么需要多个模型？

单一估值模型都有盲区：

| 模型 | 盲区 |
|---|---|
| DCF | 假设敏感（增长率/WACC 微调结果差很大），不适合周期股和亏损公司 |
| PE | 利润可以被会计手段操纵，不适用于亏损公司 |
| PB | 轻资产公司净资产少，PB 天然高，没参考意义 |
| PEG | 需要靠谱的增长预测，只适用于成长股 |

所以用**多模型并行 + 交叉验证**：每个模型给出自己的估值区间，最后按适用场景加权综合。

---

## 模型一：DCF（自由现金流折现）

### 理论

企业的内在价值 = 未来能产生的全部自由现金流，折现到今天。

### 公式

**两阶段模型**（高增长期 + 永续期）：

```
企业价值 = Σ FCFF_t / (1+WACC)^t  +  TV / (1+WACC)^n
           ├── 高增长期（n年）──┤    ├── 永续期 ──┤

TV = FCFF_n × (1+g) / (WACC - g)    （Gordon 永续增长）
```

其中：
- `FCFF` = 自由现金流 = 经营现金流 - 资本支出
  - 或者近似：净利润 + 折旧摊销 - 资本支出 - 营运资本增加
- `WACC` = 加权平均资本成本
- `g` = 永续增长率（通常取 2-3%，不超过 GDP 增速）
- `n` = 高增长期年数（通常 5-10 年）

**WACC 计算**：

```
WACC = E/(E+D) × Re  +  D/(E+D) × Rd × (1-T)

Re = Rf + β × (Rm - Rf)    （CAPM）
```

| 参数 | 含义 | A股常用值 |
|---|---|---|
| Rf | 无风险利率 | 10 年期国债收益率 ≈ 2.5-3% |
| Rm - Rf | 市场风险溢价 | 5-6%（A股历史均值） |
| β | 个股相对大盘的波动 | 从 K 线回归计算，或取行业均值 |
| Rd | 债务成本 | 企业债利率 ≈ 4-5% |
| T | 所得税率 | 一般企业 25%，高新企业 15% |

### 实现步骤

```python
def dcf_valuation(
    fcff_current: float,        # 当前自由现金流
    growth_rate_high: float,    # 高增长期增速 (比如 0.15)
    growth_rate_terminal: float,# 永续增速 (0.025-0.03)
    high_growth_years: int,     # 高增长持续年数 (5-10)
    wacc: float,                # 折现率
    shares_outstanding: float,  # 总股本
    net_debt: float = 0,        # 净负债
) -> dict:
    """
    返回: {
        'enterprise_value': 企业价值,
        'equity_value': 股权价值,
        'fair_price': 每股公允价值,
        'sensitivity': 不同 WACC/growth 组合下的估值矩阵
    }
    """
```

**关键**：必须输出**敏感性分析矩阵**（WACC 从 8% 到 12%，终值增速从 2% 到 4%），展示估值区间而非单个数字。

### 适用 & 不适用

| 适用 | 不适用 |
|---|---|
| 盈利稳定、可预测的白马股（茅台、美的） | 强周期股（钢铁、化工） |
| 有正自由现金流的公司 | 亏损或现金流为负的公司 |
| 业务模式成熟的 | 高速变化行业（部分科技股） |

---

## 模型二：PE 相对估值

### 理论

一只股票的合理 PE 应该和同类公司差不多。一只股比同行便宜，要么被低估，要么有硬伤。

### 方法

```
合理股价 = EPS × 合理PE

合理PE = 行业PE中位数 × 调整系数
```

**调整系数考虑**：
- 成长性高于同行 → PE 溢价（系数 > 1）
- ROE 高于同行 → PE 溢价
- 杠杆率过高 → PE 折价
- 市值大小（小市值折价/溢价视市场风格）

### 实现

```python
def pe_valuation(
    eps_ttm: float,            # 当前 EPS(TTM)
    eps_forecast: float,       # 分析师一致预期 EPS（如有）
    peer_pe_median: float,     # 同行业 PE 中位数
    peer_pe_p25: float,        # 同行业 PE 25分位
    peer_pe_p75: float,        # 同行业 PE 75分位
    historical_pe_median: float, # 自身历史 PE 中位数
) -> dict:
    """
    用同业分位数 + 自身历史分位数 交叉定位
    
    返回: {
        'fair_price_by_peer': 同业对标合理价,
        'fair_price_by_history': 历史对标合理价,
        'valuation_percentile': 当前PE在同业中的分位,
        'status': '低估' | '合理' | '高估'
    }
    """
```

### 适用 & 不适用

| 适用 | 不适用 |
|---|---|
| 盈利稳定的成熟公司 | 亏损公司（PE 为负无意义） |
| 行业内有足够多可比公司 | 非经常性损益扭曲利润的公司 |
| 银行、消费等传统行业 | 强周期股高点 PE 低反而是卖出信号 |

---

## 模型三：PB 相对估值

### 理论

净资产是公司清算时股东能拿回的钱，PB 是市价相对净资产的倍数。适合用资产规模衡量价值的行业。

### 方法

```
合理股价 = BPS × 合理PB

合理PB = 行业PB中位数 × (公司ROE / 行业ROE)
```

ROE 越高的公司，PB 越贵是合理的（因为同样净资产能产生更多利润）。

### 适用

| 适用 | 不适用 |
|---|---|
| 银行、保险、券商 | 互联网、软件（净资产极少） |
| 重资产制造业（钢铁、化工） | 品牌消费品（品牌价值不入表） |
| 房地产（看 NAV） | 医药（核心是管线，不是资产） |

---

## 模型四：PEG 估值

### 理论

彼得·林奇的方法——PE 应该和盈利增速匹配。PEG = PE / 盈利增速(%)。PEG < 1 被认为低估。

### 公式

```
PEG = PE_TTM / 净利润增速(%)

合理PE = 净利润增速 × 1.0
合理股价 = EPS × 净利润增速 × 1.0
```

增速可以是：
- 过去 3 年净利润 CAGR
- 分析师一致预期未来增速
- 或两者取较保守者

### 实现

```python
def peg_valuation(
    pe_ttm: float,
    growth_rate: float,        # 净利润增速(小数, 如 0.25 = 25%)
    dividend_yield: float = 0, # 股息率（彼得·林奇修正）
) -> dict:
    peg = pe_ttm / (growth_rate * 100)
    pegy = pe_ttm / (growth_rate * 100 + dividend_yield * 100)
    
    return {
        'peg': peg,
        'pegy': pegy,  # < 1 低估, = 1 合理, > 1 高估
        'fair_pe': growth_rate * 100,
        'fair_price': eps * growth_rate * 100,
        'status': '低估' if peg < 0.8 else ('高估' if peg > 1.2 else '合理')
    }
```

### 适用

| 适用 | 不适用 |
|---|---|
| 高成长股（增速 > 15%） | 增速 < 5% 的成熟公司（PEG 失去意义） |
| 科技、消费成长 | 扭亏为盈的公司（基数效应导致增速失真） |
| 有清晰增长路径的 | 周期股（增长波动大） |

---

## 模型五：格雷厄姆公式（价值投资）

### 理论

本杰明·格雷厄姆在《聪明的投资者》中提出的保守估值公式。

### 公式

**原始版**：

```
V = EPS × (8.5 + 2g)
```
其中 `g` = 预期 7-10 年增长率(%)，8.5 是零增长公司的基准 PE

**修正版**（考虑利率环境）：

```
V = EPS × (8.5 + 2g) × 4.4 / Y
```
其中 `Y` = AAA 级企业债收益率，4.4 是格雷厄姆时代的基准利率

**格雷厄姆数字**（Graham Number）：

```
Graham_Number = √(22.5 × EPS × BPS)
```
股价低于 Graham Number 才有可能被低估。22.5 = 15(PE) × 1.5(PB) 的上限。

### 实现

```python
def graham_valuation(
    eps_ttm: float,
    bps: float,
    growth_rate: float,         # 预期长期增长率(小数)
    aaa_bond_yield: float = 0.04,  # 当前 AAA 企业债收益率
) -> dict:
    graham_number = math.sqrt(22.5 * eps_ttm * bps)
    fair_value_v1 = eps_ttm * (8.5 + 2 * growth_rate * 100)
    fair_value_v2 = fair_value_v1 * 4.4 / (aaa_bond_yield * 100)
    
    return {
        'graham_number': graham_number,
        'fair_value_original': fair_value_v1,
        'fair_value_adjusted': fair_value_v2,
        'margin_of_safety': 1 - current_price / graham_number  # > 0.3 为安全
    }
```

### 适用

| 适用 | 不适用 |
|---|---|
| 价值型、有稳定资产和盈利的公司 | 高成长轻资产公司（Graham Number 严重低估） |
| 作为保守估值的底线参考 | 亏损/净资产为负的公司 |

---

## 模型六：DDM 股利折现

### 理论

股票的价值 = 未来所有股利的现值。适合买来吃分红的防御型股票。

### 公式

**Gordon 增长模型**（股利以恒定 g 增长）：

```
V = DPS × (1+g) / (r - g) = DPS_next / (r - g)
```

其中：
- `DPS` = 每股股利
- `g` = 股利增长率（通常参考过去 5 年股利 CAGR）
- `r` = 要求回报率（可用 CAPM 的 Re，或直接设 8-10%）

**多阶段 DDM**（先高增长后稳定）：

```
V = Σ DPS_0 × (1+g_high)^t / (1+r)^t  +  DPS_n × (1+g_stable) / ((r - g_stable) × (1+r)^n)
```

### 适用

| 适用 | 不适用 |
|---|---|
| 银行、电力、高速公路等稳定派息股 | 不派息或派息率极低的公司（大部分科技股） |
| 红利策略的估值底线 | 股利波动大的公司 |

---

## 模型七：EV/EBITDA（企业价值倍数）

### 理论

PE 的升级版——剔除资本结构和折旧政策差异，更适合跨公司比较。

### 公式

```
EV  = 市值 + 总负债 - 现金
EBITDA = 营业利润 + 折旧 + 摊销

合理 EV = EBITDA × 行业 EV/EBITDA 倍数
合理股价 = (合理 EV - 净负债) / 总股本
```

### 适用

| 适用 | 不适用 |
|---|---|
| 重资产行业（折旧差异大） | 轻资产公司（和 PE 差别不大） |
| 并购估值 | 金融企业（不适用） |
| 跨市场比较（税率/折旧政策不同） | 资本结构异常的公司 |

---

## 综合估值：怎么把七个模型揉成一个结论？

### 思路

不是简单平均，而是根据**股票类型**给不同模型不同的权重：

```python
VALUATION_WEIGHTS = {
    'stable_blue_chip': {  # 稳定蓝筹（茅台、美的）
        'dcf':      0.35,
        'pe':       0.20,
        'pb':       0.10,
        'peg':      0.10,
        'graham':   0.10,
        'ddm':      0.10,
        'ev_ebitda':0.05,
    },
    'high_growth': {       # 高成长（宁德、比亚迪）
        'dcf':      0.25,
        'pe':       0.10,
        'pb':       0.05,
        'peg':      0.35,
        'graham':   0.05,
        'ddm':      0.00,
        'ev_ebitda':0.20,
    },
    'cyclical': {          # 周期股（宝钢、万华）
        'dcf':      0.10,
        'pe':       0.10,
        'pb':       0.40,  # 周期股重点看 PB
        'peg':      0.05,
        'graham':   0.15,
        'ddm':      0.05,
        'ev_ebitda':0.15,
    },
    'dividend': {          # 红利股（银行、电力）
        'dcf':      0.20,
        'pe':       0.10,
        'pb':       0.20,
        'peg':      0.05,
        'graham':   0.10,
        'ddm':      0.30,
        'ev_ebitda':0.05,
    },
    'unprofitable': {      # 亏损/微利（创新药、SaaS）
        'dcf':      0.30,  # DCF 可以预测未来扭亏
        'pe':       0.00,  # PE 无意义
        'pb':       0.30,  # 看资产
        'peg':      0.00,  # PEG 无意义
        'graham':   0.00,
        'ddm':      0.00,
        'ev_ebitda':0.40, # EV/EBITDA 如果 EBITDA 为正
    },
}
```

### 输出

每个模型的估值结果 + 综合加权区间：

```
贵州茅台 (600519.SH)
├── DCF:         ¥1,850 - ¥2,100
├── PE 相对:      ¥1,720 - ¥1,950
├── PEG:         ¥1,680
├── 格雷厄姆:     ¥1,200（保守底线）
├── DDM:         ¥1,550
└── 综合估值区间:  ¥1,650 - ¥1,980
    当前价格: ¥1,720 → 合理偏低 · 安全边际 12%
```

---

## 实现优先级

### Phase 1（核心）
- [x] PE/PB/PEG — 数据直接可从 LongPort `calc_indexes` 获取
- [x] 格雷厄姆公式 — 只需 EPS + BPS，数据齐全
- [ ] DCF — 需要额外估算 FCFF 和 WACC
- [ ] 综合打分框架

### Phase 2
- [ ] DDM
- [ ] EV/EBITDA（需要 EBITDA 数据，长桥可能不直接提供）
- [ ] 敏感性分析矩阵

### Phase 3
- [ ] 股票自动分类（蓝筹/成长/周期/红利/亏损）
- [ ] 动态权重调整
- [ ] 回测验证各模型的准确率

---

## 参考

- Damodaran, *Investment Valuation* — 估值圣经
- Graham & Dodd, *Security Analysis* — 价值投资基础
- Peter Lynch, *One Up on Wall Street* — PEG 来源
- McKinsey, *Valuation* — DCF 实践指南
- 中国证券业协会, *证券投资分析* — A股估值实务
