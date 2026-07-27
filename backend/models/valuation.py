"""估值引擎。多模型并行估值，综合输出结论。

目前支持的模型（Phase 1）：
- PE 相对估值（行业分位数 + 历史分位数）
- PB 相对估值
- PEG 估值
- 格雷厄姆公式
- DDM 股利折现

Phase 2 待实现：
- DCF 两阶段模型（需要 FCFF 估计）
- EV/EBITDA
"""
import math
from loguru import logger
from backend.data.fetcher import get_fetcher


# ── PE 相对估值 ──────────────────────────────────

def pe_valuation(
    eps_ttm: float,
    pe_current: float,
    pe_peer_median: float | None = None,
    pe_peer_p25: float | None = None,
    pe_peer_p75: float | None = None,
    pe_historical_median: float | None = None,
) -> dict:
    """
    PE 相对估值。

    逻辑：
    - 与同行业 PE 分位数比较
    - 与自身历史 PE 比较
    - 如果行业数据不可得，仅用 PEG 反推合理 PE 交叉验证
    """
    result = {
        "model": "PE_Relative",
        "current_pe": pe_current,
        "fair_pe_range": None,
        "fair_price_range": None,
        "status": "unknown",
        "detail": {},
    }

    fairness_signals = []

    if pe_peer_median is not None:
        result["detail"]["peer_median"] = pe_peer_median
        result["detail"]["peer_p25"] = pe_peer_p25
        result["detail"]["peer_p75"] = pe_peer_p75

        # 判断当前 PE 在行业中的位置
        if pe_peer_p25 is not None and pe_current < pe_peer_p25:
            fairness_signals.append("undervalued")
            result["detail"]["peer_position"] = f"低于行业25分位({pe_peer_p25})"
        elif pe_peer_p75 is not None and pe_current > pe_peer_p75:
            fairness_signals.append("overvalued")
            result["detail"]["peer_position"] = f"高于行业75分位({pe_peer_p75})"
        else:
            fairness_signals.append("fair")
            result["detail"]["peer_position"] = "在行业25-75分位之间"

        # 公平价格区间 = EPS × [P25, P75]
        result["fair_price_range"] = (
            round(eps_ttm * pe_peer_p25, 2) if pe_peer_p25 else None,
            round(eps_ttm * pe_peer_p75, 2) if pe_peer_p75 else None,
        )

    if pe_historical_median is not None:
        result["detail"]["historical_median"] = pe_historical_median
        if pe_current < pe_historical_median * 0.8:
            fairness_signals.append("undervalued")
        elif pe_current > pe_historical_median * 1.2:
            fairness_signals.append("overvalued")
        else:
            fairness_signals.append("fair")

    # 综合判断
    if "undervalued" in fairness_signals and "overvalued" not in fairness_signals:
        result["status"] = "低估"
    elif "overvalued" in fairness_signals and "undervalued" not in fairness_signals:
        result["status"] = "高估"
    elif "fair" in fairness_signals:
        result["status"] = "合理"
    else:
        result["status"] = "数据不足"

    return result


# ── PB 相对估值 ──────────────────────────────────

def pb_valuation(
    bps: float,
    pb_current: float,
    roe: float | None = None,
    pb_peer_median: float | None = None,
    roe_peer_median: float | None = None,
) -> dict:
    """
    PB 相对估值。

    逻辑：公司的 PB 应该和 ROE 成正比（同样净资产，ROE 高 → PB 高合理）。
    合理PB = 行业PB中位数 × (公司ROE / 行业ROE)
    """
    result = {
        "model": "PB_Relative",
        "current_pb": pb_current,
        "fair_pb": None,
        "fair_price": None,
        "status": "unknown",
        "detail": {},
    }

    if pb_peer_median is not None and roe and roe_peer_median and roe_peer_median > 0:
        fair_pb = pb_peer_median * (roe / roe_peer_median)
        result["fair_pb"] = round(fair_pb, 2)
        result["fair_price"] = round(bps * fair_pb, 2)
        result["detail"]["roe"] = roe
        result["detail"]["roe_peer"] = roe_peer_median

        ratio = pb_current / fair_pb
        if ratio < 0.8:
            result["status"] = "低估"
        elif ratio > 1.2:
            result["status"] = "高估"
        else:
            result["status"] = "合理"
        result["detail"]["price_to_fair_ratio"] = round(ratio, 2)
    else:
        # 没有行业 ROE 数据时，退化为简单的 PB 历史比较或跳过
        result["status"] = "数据不足（需行业 ROE）"

    return result


# ── PEG 估值 ─────────────────────────────────────

def peg_valuation(
    pe_ttm: float,
    growth_rate: float,          # 净利润增速（小数，如 0.25 = 25%）
    eps_ttm: float,
    dividend_yield: float = 0,   # 小数，如 0.02 = 2%
) -> dict:
    """
    PEG / PEGY 估值。

    彼得·林奇：合理 PEG = 1，PEGY 修正版考虑股息。

    增速可以用：
    - 过去 3 年净利润 CAGR
    - 分析师一致预期未来增速
    """
    if growth_rate <= 0:
        return {"model": "PEG", "status": "不适用（增速非正）", "peg": None}

    growth_pct = growth_rate * 100
    peg = pe_ttm / growth_pct
    pegy = pe_ttm / (growth_pct + dividend_yield * 100) if dividend_yield > 0 else peg

    fair_pe = growth_pct * 1.0  # PEG=1 时的合理 PE
    fair_price = eps_ttm * fair_pe

    if peg < 0.8:
        status = "低估"
    elif peg > 1.2:
        status = "高估"
    else:
        status = "合理"

    return {
        "model": "PEG",
        "peg": round(peg, 2),
        "pegy": round(pegy, 2) if dividend_yield > 0 else None,
        "growth_rate_used": growth_rate,
        "fair_pe": round(fair_pe, 1),
        "fair_price": round(fair_price, 2),
        "status": status,
        "detail": {
            "growth_rate_pct": growth_pct,
            "note": f"增速取 {growth_pct}%，PEG={'低估' if peg < 1 else '合理' if peg < 1.2 else '偏高'}",
        },
    }


# ── 格雷厄姆公式 ────────────────────────────────

def graham_valuation(
    eps_ttm: float,
    bps: float,
    growth_rate: float,              # 预期长期增长率（小数）
    aaa_bond_yield_pct: float = 4.0, # AAA 企业债收益率(%)
) -> dict:
    """
    格雷厄姆估值（两版 + Graham Number）。

    原始版: V = EPS × (8.5 + 2g)       , g = 预期增长率(%)
    修正版: V = EPS × (8.5 + 2g) × 4.4 / Y    , Y = AAA 企业债收益率
    Graham Number = sqrt(22.5 × EPS × BPS)    , 22.5 = 15(PE) × 1.5(PB)
    """
    g = growth_rate * 100  # 转为百分比

    fair_value_original = eps_ttm * (8.5 + 2 * g)
    fair_value_adjusted = fair_value_original * 4.4 / aaa_bond_yield_pct
    graham_number = math.sqrt(max(0, 22.5 * eps_ttm * bps))

    return {
        "model": "Graham",
        "fair_value_original": round(fair_value_original, 2),
        "fair_value_adjusted": round(fair_value_adjusted, 2),
        "graham_number": round(graham_number, 2),
        "detail": {
            "growth_rate_used": growth_rate,
            "aaa_bond_yield": aaa_bond_yield_pct,
            "formula_original": f"EPS × (8.5 + 2 × {g})",
            "formula_adjusted": f"V × 4.4 / {aaa_bond_yield_pct}",
            "formula_number": f"√(22.5 × {eps_ttm} × {bps})",
        },
    }


# ── DDM 股利折现 ────────────────────────────────

def ddm_valuation(
    dps: float,               # 每股股利
    dividend_growth: float,   # 股利增长率（小数）
    required_return: float = 0.09,  # 要求回报率
) -> dict:
    """
    Gordon 增长模型：V = DPS × (1 + g) / (r - g)

    适合稳定派息的价值股。
    """
    if dividend_growth >= required_return:
        return {
            "model": "DDM",
            "status": "不适用（股利增速 ≥ 要求回报率，模型发散）",
            "fair_price": None,
        }

    dps_next = dps * (1 + dividend_growth)
    fair_price = dps_next / (required_return - dividend_growth)

    return {
        "model": "DDM",
        "dps": dps,
        "dps_next": round(dps_next, 4),
        "dividend_growth": dividend_growth,
        "required_return": required_return,
        "fair_price": round(fair_price, 2),
        "detail": {
            "formula": f"{dps_next:.4f} / ({required_return:.4f} - {dividend_growth:.4f})",
        },
    }


# ── 综合估值 ────────────────────────────────────

# 股票类型 → 各模型权重
TYPE_WEIGHTS = {
    "stable_blue_chip": {
        "pe": 0.20, "pb": 0.10, "peg": 0.15, "graham": 0.15, "ddm": 0.15, "dcf": 0.25,
    },
    "high_growth": {
        "pe": 0.10, "pb": 0.05, "peg": 0.40, "graham": 0.10, "ddm": 0.05, "dcf": 0.30,
    },
    "cyclical": {
        "pe": 0.10, "pb": 0.40, "peg": 0.10, "graham": 0.15, "ddm": 0.05, "dcf": 0.20,
    },
    "dividend": {
        "pe": 0.10, "pb": 0.20, "peg": 0.10, "graham": 0.10, "ddm": 0.35, "dcf": 0.15,
    },
    "unprofitable": {
        "pe": 0.00, "pb": 0.35, "peg": 0.00, "graham": 0.00, "ddm": 0.00, "dcf": 0.65,
    },
}


def classify_stock_type(
    eps_ttm: float,
    pe_ttm: float | None,
    dividend_yield: float,
    growth_rate: float | None,
) -> str:
    """根据财务特征自动判断股票类型。"""
    if eps_ttm <= 0:
        return "unprofitable"
    if dividend_yield > 0.03 and pe_ttm and pe_ttm < 15:
        return "dividend"
    if growth_rate and growth_rate > 0.20:
        return "high_growth"
    if pe_ttm and 10 <= pe_ttm <= 25:
        return "stable_blue_chip"
    return "cyclical"


def comprehensive_valuation(
    symbol: str,
    growth_rate: float | None = None,
    dividend_growth: float | None = None,
    peer_pe_data: dict | None = None,
    peer_pb_data: dict | None = None,
    stock_type: str | None = None,
) -> dict:
    """
    综合估值：对所有可用模型估值，加权得出最终结论。

    Args:
        symbol: 股票代码
        growth_rate: 净利润增速（用于 PEG + 格雷厄姆），如果不传则用 5%
        dividend_growth: 股利增速（用于 DDM），不传则用 3%
        peer_pe_data: {"median": 25, "p25": 18, "p75": 35}
        peer_pb_data: {"pb_median": 3.5, "roe_median": 0.15}
        stock_type: 手动指定类型，不传则自动判断
    """
    fetcher = get_fetcher()

    # 获取基础数据
    static_infos = fetcher.get_static_info([symbol])
    if not static_infos:
        return {"error": f"未找到标的: {symbol}"}
    info = static_infos[0]

    calc_results = fetcher.get_calc_indexes([symbol])
    calc = calc_results[0] if calc_results else {}

    eps_ttm = info["eps_ttm"] or 0
    bps = info["bps"] or 0
    pe_ttm = calc.get("pe_ttm_ratio")
    pb_current = calc.get("pb_ratio")
    div_yield = (calc.get("dividend_ratio_ttm") or 0) / 100  # 转为小数

    # 默认增速
    if growth_rate is None:
        growth_rate = 0.05  # 默认 5%
    if dividend_growth is None:
        dividend_growth = 0.03  # 默认 3%

    # 自动判断股票类型
    if stock_type is None:
        stock_type = classify_stock_type(eps_ttm, pe_ttm, div_yield, growth_rate)

    # 并行跑所有模型
    results = {}

    # PE 估值
    if pe_ttm and pe_ttm > 0 and eps_ttm > 0:
        results["pe"] = pe_valuation(
            eps_ttm=eps_ttm,
            pe_current=pe_ttm,
            pe_peer_median=peer_pe_data.get("median") if peer_pe_data else None,
            pe_peer_p25=peer_pe_data.get("p25") if peer_pe_data else None,
            pe_peer_p75=peer_pe_data.get("p75") if peer_pe_data else None,
        )

    # PB 估值
    if pb_current and pb_current > 0 and bps > 0:
        roe = eps_ttm / bps if bps > 0 else None
        results["pb"] = pb_valuation(
            bps=bps,
            pb_current=pb_current,
            roe=roe,
            pb_peer_median=peer_pb_data.get("pb_median") if peer_pb_data else None,
            roe_peer_median=peer_pb_data.get("roe_median") if peer_pb_data else None,
        )

    # PEG 估值
    if pe_ttm and pe_ttm > 0 and growth_rate > 0:
        results["peg"] = peg_valuation(
            pe_ttm=pe_ttm,
            growth_rate=growth_rate,
            eps_ttm=eps_ttm,
            dividend_yield=div_yield,
        )

    # 格雷厄姆
    if eps_ttm > 0 and bps > 0:
        results["graham"] = graham_valuation(
            eps_ttm=eps_ttm,
            bps=bps,
            growth_rate=growth_rate,
        )

    # DDM
    dps = info["dividend_yield"] or 0
    # static_info.dividend_yield 可能是每股股利或收益率，做一下判断
    if dps > 1:  # 大概率是每股股利（元），茅台 52 元/股
        pass  # 直接用
    elif 0 < dps < 1:  # 可能是收益率
        dps = dps * (calc.get("last_done") or 0) if calc.get("last_done") else 0

    if dps > 0 and dividend_growth > 0:
        results["ddm"] = ddm_valuation(
            dps=dps,
            dividend_growth=dividend_growth,
        )

    # 加权综合
    weights = TYPE_WEIGHTS.get(stock_type, TYPE_WEIGHTS["stable_blue_chip"])
    fair_prices = []
    weighted_sum = 0
    weight_total = 0

    for model_key, model_result in results.items():
        w = weights.get(model_key, 0)
        if w == 0:
            continue

        price = None
        if model_key == "pe":
            price_range = model_result.get("fair_price_range")
            if price_range and price_range[1]:
                price = price_range[1]  # 取上界作为乐观估计
        elif model_key == "graham":
            price = model_result.get("graham_number")
        elif model_key == "ddm":
            price = model_result.get("fair_price")
        elif model_key == "peg":
            price = model_result.get("fair_price")

        if price and price > 0:
            fair_prices.append({"model": model_key, "price": price, "weight": w})
            weighted_sum += price * w
            weight_total += w

    if weight_total == 0:
        return {
            "symbol": symbol,
            "stock_type": stock_type,
            "models": results,
            "composite_fair_price": None,
            "status": "数据不足，无法综合估值",
        }

    composite_price = weighted_sum / weight_total

    # 当前价格从 quote 获取（calc_indexes 的 last_done 可能为 None）
    quotes = fetcher.get_quote([symbol])
    current_price = quotes[0].get("last_done") or 0 if quotes else 0

    # 安全边际
    if current_price > 0:
        margin = (composite_price - current_price) / current_price
        if margin > 0.15:
            verdict = "低估 · 安全边际充足"
        elif margin > 0.05:
            verdict = "合理偏低 · 有一定安全边际"
        elif margin > -0.05:
            verdict = "合理"
        elif margin > -0.15:
            verdict = "合理偏高"
        else:
            verdict = "高估 · 建议观望"
    else:
        margin = None
        verdict = "无法判断（无当前价格）"

    return {
        "symbol": symbol,
        "name_cn": info["name_cn"],
        "current_price": current_price,
        "composite_fair_price": round(composite_price, 2),
        "margin_of_safety": round(margin, 4) if margin is not None else None,
        "stock_type": stock_type,
        "verdict": verdict,
        "models": results,
        "weights_applied": {
            k: w for k, w in weights.items() if k in results
        },
    }


def print_valuation_report(val: dict) -> None:
    """CLI 格式的估值报告。"""
    if "error" in val:
        print(f"❌ {val['error']}")
        return

    print("\n" + "=" * 60)
    print(f"  {val.get('name_cn', val['symbol'])} 估值报告")
    print("=" * 60)

    print(f"\n  类型: {val['stock_type']}")
    print(f"  当前价: {val.get('current_price')}")
    print(f"  综合公允价值: {val.get('composite_fair_price')}")
    margin = val.get("margin_of_safety")
    if margin is not None:
        print(f"  安全边际: {margin*100:+.1f}%")
    print(f"  结论: {val['verdict']}")

    print(f"\n  各模型结果:")
    for key, m in val.get("models", {}).items():
        model_name = m.get("model", key)
        status = m.get("status", "")
        if "fair_price" in m:
            print(f"    {model_name}: 公允价 {m['fair_price']} ({status})")
        elif "graham_number" in m:
            print(f"    {model_name}: Graham价 {m['graham_number']} ({status})")
        elif "fair_price_range" in m:
            print(f"    {model_name}: 公允区间 {m['fair_price_range']} ({status})")
        else:
            print(f"    {model_name}: {status}")

    print("=" * 60 + "\n")
