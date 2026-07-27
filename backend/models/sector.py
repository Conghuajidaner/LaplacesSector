"""板块异动分析。基于长桥 CNIX 板块指数数据。"""
import json
from pathlib import Path
from loguru import logger
from backend.data.fetcher import get_fetcher


def _load_sector_config() -> dict:
    config_path = Path(__file__).resolve().parent.parent.parent / "config" / "sector_indices.json"
    with open(config_path) as f:
        return json.load(f)


def get_sector_ranking() -> dict:
    """
    获取板块涨跌排名。

    返回:
        {
            "broad_market": {index_name: {change_rate, ytd, ...}},
            "sectors": [
                {category: "消费", "name": "食品饮料", symbol: "000807.SH", change_rate: 1.5, ...},
                ...按 change_rate 降序排列
            ],
            "top_gainers": [...前5],
            "top_losers": [...后5],
            "market_temp": {...},
        }
    """
    fetcher = get_fetcher()
    config = _load_sector_config()

    # 1. 收集所有需要查询的 symbol
    all_symbols = []
    symbol_to_meta = {}  # symbol -> {category, name}

    for idx_sym, idx_name in config["broad_indices"].items():
        all_symbols.append(idx_sym)
        symbol_to_meta[idx_sym] = {"category": "大盘指数", "name": idx_name}

    for category, indices in config["sectors"].items():
        for sym, name in indices.items():
            all_symbols.append(sym)
            symbol_to_meta[sym] = {"category": category, "name": name}

    # 2. 批量获取 calc_indexes
    logger.info(f"获取 {len(all_symbols)} 个板块指数数据...")
    calc_results = fetcher.get_calc_indexes(all_symbols)
    calc_map = {r["symbol"]: r for r in calc_results}

    # 3. 获取市场温度
    market_temp = fetcher.get_market_temperature()

    # 4. 组装结果
    broad_market = {}
    sectors = []

    for sym, meta in symbol_to_meta.items():
        data = calc_map.get(sym, {})
        entry = {
            "symbol": sym,
            "category": meta["category"],
            "name": meta["name"],
            "change_rate": data.get("change_rate"),
            "ytd_change_rate": data.get("ytd_change_rate"),
            "five_day_change_rate": data.get("five_day_change_rate"),
            "turnover_rate": data.get("turnover_rate"),
            "turnover": data.get("turnover"),
            "capital_flow": data.get("capital_flow"),
            "pe_ttm_ratio": data.get("pe_ttm_ratio"),
            "pb_ratio": data.get("pb_ratio"),
            "amplitude": data.get("amplitude"),
        }

        if meta["category"] == "大盘指数":
            broad_market[meta["name"]] = entry
        else:
            sectors.append(entry)

    # 5. 按涨跌幅排序
    sectors.sort(key=lambda x: x["change_rate"] or 0, reverse=True)
    valid_sectors = [s for s in sectors if s["change_rate"] is not None]

    return {
        "broad_market": broad_market,
        "sectors": valid_sectors,
        "top_gainers": valid_sectors[:5],
        "top_losers": valid_sectors[-5:][::-1] if len(valid_sectors) >= 5 else valid_sectors[::-1],
        "market_temperature": market_temp,
    }


def print_sector_report(ranking: dict) -> None:
    """CLI 格式的板块异动报告。"""
    print("\n" + "=" * 60)
    print("  A 股市场速览")
    print("=" * 60)

    # 大盘指数
    print("\n📊 大盘指数")
    print("-" * 40)
    for name, data in ranking["broad_market"].items():
        chg = data.get("change_rate")
        chg_str = f"{chg:+.2f}%" if chg is not None else "N/A"
        print(f"  {name:<12} {chg_str}")

    # 市场温度
    mt = ranking["market_temperature"]
    print(f"\n🌡️  市场温度: {mt['temperature']} | 情绪: {mt['sentiment']} | 估值: {mt['valuation']}")
    print(f"   {mt['description']}")

    # 涨幅前5板块
    print("\n🔥 涨幅前五板块")
    print("-" * 40)
    for s in ranking["top_gainers"]:
        chg = s["change_rate"]
        chg_str = f"{chg:+.2f}%" if chg is not None else "N/A"
        print(f"  {s['name']:<12} {chg_str}  ({s['category']})")

    # 跌幅前5板块
    print("\n❄️  跌幅前五板块")
    print("-" * 40)
    for s in ranking["top_losers"]:
        chg = s["change_rate"]
        chg_str = f"{chg:+.2f}%" if chg is not None else "N/A"
        print(f"  {s['name']:<12} {chg_str}  ({s['category']})")

    # 全部板块排名
    print("\n📋 全部板块排名")
    print("-" * 40)
    for i, s in enumerate(ranking["sectors"], 1):
        chg = s["change_rate"]
        chg_str = f"{chg:+.2f}%" if chg is not None else "N/A"
        ytd = s["ytd_change_rate"]
        ytd_str = f"(YTD {ytd:+.2f}%)" if ytd is not None else ""
        print(f"  {i:>2}. {s['name']:<12} {chg_str:<10} {ytd_str}")

    print("=" * 60 + "\n")


def get_sector_heatmap_data(ranking: dict) -> dict:
    """生成热力图数据，前端可直接渲染。"""
    sectors = ranking["sectors"]
    return {
        "categories": list(set(s["category"] for s in sectors)),
        "data": [
            {
                "category": s["category"],
                "name": s["name"],
                "change_rate": s["change_rate"],
                "capital_flow": s["capital_flow"],
            }
            for s in sectors
            if s["change_rate"] is not None
        ],
    }
