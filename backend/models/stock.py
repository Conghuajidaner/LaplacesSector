"""个股分析。基本面 + 技术面 + 机构视角。"""
from loguru import logger
from backend.data.fetcher import get_fetcher


def analyze_stock(symbol: str) -> dict:
    """
    个股综合分析。输入 symbol（如 600519.SH），输出结构化分析报告。

    返回:
        {
            "basic": {...},       # 基本信息
            "fundamentals": {...},# 基本面指标
            "technicals": {...},  # 技术面（待实现）
            "valuation_raw": {...}, # 估值原始数据，传入 valuation.py 用
        }
    """
    fetcher = get_fetcher()

    # 1. 静态信息（EPS, BPS, board, 股本）
    logger.info(f"获取 {symbol} 静态信息...")
    static_infos = fetcher.get_static_info([symbol])
    if not static_infos:
        return {"error": f"未找到标的: {symbol}"}
    info = static_infos[0]

    # 2. 量化指标（PE, PB, 市值, 换手率, 涨跌幅）
    logger.info(f"获取 {symbol} 量化指标...")
    calc_results = fetcher.get_calc_indexes([symbol])
    calc = calc_results[0] if calc_results else {}

    # 3. 实时行情
    logger.info(f"获取 {symbol} 行情...")
    quotes = fetcher.get_quote([symbol])
    quote = quotes[0] if quotes else {}

    # 4. 组装
    return {
        "basic": {
            "symbol": info["symbol"],
            "name_cn": info["name_cn"],
            "name_en": info["name_en"],
            "board": info["board"],
            "exchange": info["exchange"],
            "currency": info["currency"],
            "lot_size": info["lot_size"],
        },
        "fundamentals": {
            "eps": info["eps"],
            "eps_ttm": info["eps_ttm"],
            "bps": info["bps"],
            "dividend_yield_static": info["dividend_yield"],  # 注意：可能为每股股利
            "dividend_ratio_ttm": calc.get("dividend_ratio_ttm"),  # 股息率(%)
            "pe_ttm": calc.get("pe_ttm_ratio"),
            "pb": calc.get("pb_ratio"),
            "total_market_value": calc.get("total_market_value"),
            "total_shares": info["total_shares"],
            "circulating_shares": info["circulating_shares"],
        },
        "market": {
            "last_done": quote.get("last_done"),
            "open": quote.get("open"),
            "high": quote.get("high"),
            "low": quote.get("low"),
            "prev_close": quote.get("prev_close"),
            "change_rate": calc.get("change_rate"),
            "ytd_change_rate": calc.get("ytd_change_rate"),
            "five_day_change_rate": calc.get("five_day_change_rate"),
            "volume": calc.get("volume"),
            "turnover": calc.get("turnover"),
            "turnover_rate": calc.get("turnover_rate"),
            "capital_flow": calc.get("capital_flow"),
            "amplitude": calc.get("amplitude"),
            "volume_ratio": calc.get("volume_ratio"),
        },
    }


def print_stock_report(analysis: dict) -> None:
    """CLI 格式的个股分析报告。"""
    if "error" in analysis:
        print(f"❌ {analysis['error']}")
        return

    basic = analysis["basic"]
    fund = analysis["fundamentals"]
    mkt = analysis["market"]

    print("\n" + "=" * 60)
    print(f"  {basic['name_cn']} ({basic['symbol']})")
    print("=" * 60)

    # 基本信息
    print(f"\n📌 基本信息")
    print(f"  交易所: {basic['exchange']} | 板块: {basic['board']}")
    total_s = fund.get("total_shares") or 0
    circ_s = fund.get("circulating_shares") or 0
    total_mv = fund.get("total_market_value") or 0
    print(f"  总股本: {float(total_s)/1e8:.2f}亿 | 流通股本: {float(circ_s)/1e8:.2f}亿")
    print(f"  总市值: {float(total_mv)/1e8:.2f}亿" if total_mv else "")

    # 行情
    print(f"\n📈 行情")
    chg = mkt.get("change_rate")
    chg_str = f"{chg:+.2f}%" if chg is not None else "N/A"
    print(f"  最新价: {mkt.get('last_done')} | 涨跌: {chg_str}")
    print(f"  今开: {mkt.get('open')} | 最高: {mkt.get('high')} | 最低: {mkt.get('low')}")
    ytd = mkt.get("ytd_change_rate")
    ytd_str = f"{ytd:+.2f}%" if ytd is not None else "N/A"
    print(f"  年初至今: {ytd_str}")

    # 估值
    print(f"\n💰 估值指标")
    print(f"  PE(TTM): {fund.get('pe_ttm', 'N/A')}")
    print(f"  PB: {fund.get('pb', 'N/A')}")
    print(f"  EPS(TTM): {fund.get('eps_ttm', 'N/A')}")
    print(f"  BPS: {fund.get('bps', 'N/A')}")
    div = fund.get("dividend_ratio_ttm")
    div_str = f"{div:.2f}%" if div is not None else "N/A"
    print(f"  股息率: {div_str}")

    # 成交
    turnover_val = mkt.get("turnover")
    turnover_str = f"{float(turnover_val)/1e8:.2f}亿" if turnover_val else "N/A"
    print(f"\n📊 成交")
    print(f"  成交额: {turnover_str} | 换手率: {mkt.get('turnover_rate', 'N/A')}%")
    cf = mkt.get("capital_flow")
    cf_str = f"{float(cf)/1e8:+.2f}亿" if cf else "N/A"
    print(f"  资金流向: {cf_str}")

    print("=" * 60 + "\n")
