"""龙虎榜数据模块。基于 AKShare 东方财富接口。

核心能力：
- 每日龙虎榜详情（哪些股票上榜、谁在买卖、机构还是游资）
- 机构席位追踪（近一月/三月/六月/一年）
- 活跃营业部
- 与 scanner.py 的形态信号交叉筛选
"""
import time
from datetime import datetime, timedelta
from loguru import logger
import pandas as pd

try:
    import akshare as ak
except ImportError:
    logger.error("需要安装 akshare: pip install akshare --break-system-packages")
    raise


def _retry(func, *args, max_retries: int = 3, **kwargs):
    """带重试的 API 调用。东方财富接口偶尔抽风。"""
    for attempt in range(max_retries):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            if attempt < max_retries - 1:
                wait = (attempt + 1) * 2
                logger.warning(f"API 调用失败 ({e})，{wait}s 后重试 ({attempt+1}/{max_retries})")
                time.sleep(wait)
            else:
                raise


def get_daily_lhb(start_date: str, end_date: str | None = None) -> pd.DataFrame:
    """
    获取龙虎榜每日详情。

    Args:
        start_date: 开始日期 YYYYMMDD
        end_date: 结束日期，默认与 start_date 相同

    返回字段：
        代码, 名称, 上榜日, 解读, 收盘价, 涨跌幅,
        龙虎榜净买额, 龙虎榜买入额, 龙虎榜卖出额, 龙虎榜成交额,
        市场总成交额, 净买额占总成交比, 换手率, 流通市值,
        上榜原因, 上榜后1日, 上榜后2日, 上榜后5日, 上榜后10日
    """
    if end_date is None:
        end_date = start_date

    logger.info(f"获取龙虎榜数据: {start_date} → {end_date}")
    df = _retry(ak.stock_lhb_detail_em, start_date=start_date, end_date=end_date)

    # 标准化列名
    col_map = {
        "代码": "symbol",
        "名称": "name",
        "上榜日": "date",
        "解读": "analysis",
        "收盘价": "close",
        "涨跌幅": "change_pct",
        "龙虎榜净买额": "net_buy",
        "龙虎榜买入额": "buy_amount",
        "龙虎榜卖出额": "sell_amount",
        "龙虎榜成交额": "lhb_turnover",
        "市场总成交额": "total_turnover",
        "净买额占总成交比": "net_buy_ratio",
        "换手率": "turnover_rate",
        "流通市值": "float_market_value",
        "上榜原因": "reason",
        "上榜后1日": "ret_1d",
        "上榜后2日": "ret_2d",
        "上榜后5日": "ret_5d",
        "上榜后10日": "ret_10d",
    }
    df = df.rename(columns=col_map)
    return df


def get_lhb_stock_detail(symbol: str, date: str) -> dict:
    """
    获取某只股票在某日的龙虎榜买卖席位详情。

    Args:
        symbol: 股票代码，如 "600519"
        date: 查询日期 YYYYMMDD

    Returns:
        {"buy": 买入席位DataFrame, "sell": 卖出席位DataFrame}
    """
    # 先检查是否有龙虎榜数据
    try:
        dates_df = ak.stock_lhb_stock_detail_date_em(symbol=symbol)
        available_dates = dates_df["交易日"].tolist()
        if date not in available_dates:
            return {"buy": None, "sell": None, "available_dates": available_dates}
    except Exception:
        pass

    buy_df = ak.stock_lhb_stock_detail_em(symbol=symbol, date=date, flag="买入")
    sell_df = ak.stock_lhb_stock_detail_em(symbol=symbol, date=date, flag="卖出")

    return {"buy": buy_df, "sell": sell_df}


def get_institutional_tracking(period: str = "近一月") -> pd.DataFrame:
    """
    机构席位追踪。看哪些股票近期被机构持续买入/卖出。

    Args:
        period: "近一月" | "近三月" | "近六月" | "近一年"

    返回字段：
        代码, 名称, 上榜次数, 机构买入额, 机构卖出额, 机构净买额,
        机构买入额占成交额比, 机构卖出额占成交额比, ...
    """
    return ak.stock_lhb_jgstatistic_em(symbol=period)


def get_active_trading_desks(date: str) -> pd.DataFrame:
    """
    获取某日活跃营业部排名。
    用于判断是游资主导还是机构主导的市场风格。
    """
    return ak.stock_lhb_hyyyb_em(start_date=date, end_date=date)


def get_lhb_ranking(days: str = "5") -> pd.DataFrame:
    """
    个股上榜次数统计（最近 N 天）。

    Args:
        days: "5" | "10" | "30" | "60"
    """
    return ak.stock_lhb_ggtj_sina(symbol=days)


# ── 筛选 & 分析 ──────────────────────────────────

def filter_institutional(df: pd.DataFrame) -> pd.DataFrame:
    """筛选有机构参与的龙虎榜股票。"""
    if "analysis" not in df.columns:
        return df.head(0)
    pattern = r"机构"
    return df[df["analysis"].str.contains(pattern, na=False)]


def filter_by_reason(df: pd.DataFrame, keywords: list[str]) -> pd.DataFrame:
    """按上榜原因筛选。如 ['涨幅', '涨停', '振幅', '换手']"""
    if "reason" not in df.columns:
        return df.head(0)
    pattern = "|".join(keywords)
    return df[df["reason"].str.contains(pattern, na=False)]


def top_net_buy(df: pd.DataFrame, n: int = 20) -> pd.DataFrame:
    """龙虎榜净买入额前 N 名。"""
    return df.nlargest(n, "net_buy") if "net_buy" in df.columns else df.head(0)


def cross_with_scanner(lhb_df: pd.DataFrame, scanner_hits: list[dict]) -> list[dict]:
    """
    龙虎榜与异动扫描结果交叉比对。
    找出同时出现在龙虎榜和异动扫描中的股票。

    scanner_hits: [{"symbol": "600519.SH", ...}, ...]
    """
    # 龙虎榜代码格式: 600519, scanner 格式: 600519.SH
    lhb_symbols = set(lhb_df["symbol"].str.replace(".SH", "").str.replace(".SZ", ""))
    crossed = []
    for hit in scanner_hits:
        raw_sym = hit["symbol"].replace(".SH", "").replace(".SZ", "")
        if raw_sym in lhb_symbols:
            lhb_row = lhb_df[lhb_df["symbol"].str.contains(raw_sym)]
            if not lhb_row.empty:
                row = lhb_row.iloc[0]
                crossed.append({
                    **hit,
                    "lhb_net_buy": row.get("net_buy"),
                    "lhb_analysis": row.get("analysis"),
                    "lhb_reason": row.get("reason"),
                })
    return crossed


# ── 报告输出 ─────────────────────────────────────

def print_lhb_report(df: pd.DataFrame, title: str = "龙虎榜报告") -> None:
    """CLI 格式的龙虎榜报告。"""
    print("\n" + "=" * 70)
    print(f"  {title}（{len(df)} 条）")
    print("=" * 70)

    # 摘要
    if "net_buy" in df.columns:
        total_net = df["net_buy"].sum()
        inst_count = len(filter_institutional(df))
        print(f"\n📊 总净买额: {total_net/1e8:.2f}亿 | 机构参与: {inst_count} 只")

    # 净买入 Top 10
    if "net_buy" in df.columns and "name" in df.columns:
        print(f"\n💰 净买入 Top 10")
        print("-" * 50)
        top = top_net_buy(df, 10)
        for _, row in top.iterrows():
            net = row.get("net_buy", 0) / 1e4
            chg = row.get("change_pct", 0)
            reason = row.get("reason", "")
            analysis = row.get("analysis", "")
            print(f"  {row.get('symbol','?'):<8} {row.get('name','?'):<10} "
                  f"净买:{net:+.0f}万 | 涨跌:{chg:+.2f}% | {analysis}")
            if reason:
                print(f"    → {reason}")

    # 按上榜原因分类
    if "reason" in df.columns:
        print(f"\n📋 上榜原因分布")
        print("-" * 50)
        reason_counts = df["reason"].value_counts().head(10)
        for reason, count in reason_counts.items():
            print(f"  {count:>3}只  {reason}")

    print("=" * 70 + "\n")


def print_combined_report(
    lhb_df: pd.DataFrame,
    scanner_result: dict | None = None,
    date: str | None = None,
) -> None:
    """
    综合报告：龙虎榜 + 异动扫描交叉。
    """
    if date is None:
        date = datetime.now().strftime("%Y%m%d")

    print_lhb_report(lhb_df, f"龙虎榜 {date}")

    if scanner_result:
        print(f"\n🔀 龙虎榜 × 异动扫描 共振")
        print("-" * 50)

        # 涨停 + 龙虎榜
        limit_hits = scanner_result.get("limit_up_down", [])
        crossed = cross_with_scanner(lhb_df, limit_hits)
        if crossed:
            print(f"  涨跌停 ∩ 龙虎榜: {len(crossed)} 只")
            for c in crossed[:10]:
                print(f"    {c['symbol']} | {c.get('type')} | {c.get('lhb_analysis','')}")
        else:
            print(f"  涨跌停 ∩ 龙虎榜: 无共振")

        # 长下影线 + 龙虎榜
        shadow_hits = scanner_result.get("long_lower_shadow", [])
        crossed_shadow = cross_with_scanner(lhb_df, shadow_hits)
        if crossed_shadow:
            print(f"\n  长下影线 ∩ 龙虎榜: {len(crossed_shadow)} 只 🔥")
            for c in crossed_shadow:
                print(f"    {c['symbol']} | 翻红:{c.get('turned_red')} | {c.get('lhb_analysis','')}")
        else:
            print(f"  长下影线 ∩ 龙虎榜: 无共振")

        # 放量 + 龙虎榜
        vol_hits = scanner_result.get("sudden_volume", [])
        crossed_vol = cross_with_scanner(lhb_df, vol_hits)
        if crossed_vol:
            print(f"\n  放量 ∩ 龙虎榜: {len(crossed_vol)} 只")
            for c in crossed_vol:
                print(f"    {c['symbol']} | 量比:{c.get('volume_ratio')} | {c.get('lhb_analysis','')}")
        else:
            print(f"  放量 ∩ 龙虎榜: 无共振")
