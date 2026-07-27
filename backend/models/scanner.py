"""异动扫描器。扫全市场或指定范围，识别技术面异常信号。

关注的信号：
- 涨跌停（±10%/±20%）
- 天地板（涨停→跌停 或 跌停→涨停）
- 长下影线（砸下去又拉回来）
- 放量（成交量远超近期均值）
"""
from loguru import logger
from backend.data.fetcher import get_fetcher


def detect_limit_up_down(
    symbols: list[str],
    board_map: dict[str, str] | None = None,
) -> list[dict]:
    """
    检测涨跌停股票。

    主板 ±10%，科创板/创业板 ±20%。
    board_map 可以从 static_info 预取，格式 {symbol: board_str}。
    如果不传，默认按 ±10% 判断。
    """
    fetcher = get_fetcher()
    results = fetcher.get_calc_indexes(symbols)

    hits = []
    for r in results:
        chg = r.get("change_rate")
        if chg is None:
            continue

        sym = r["symbol"]
        board = (board_map or {}).get(sym, "")

        # 科创/创业板 20% 涨跌停，其余 10%
        is_20pct = any(k in board for k in ("SHSTAR", "GEM", "STAR"))
        limit = 20 if is_20pct else 10

        # 接近涨跌停（距限 0.5% 以内算）
        if abs(chg) >= limit - 0.5:
            hits.append({
                "symbol": sym,
                "change_rate": chg,
                "type": "涨停" if chg > 0 else "跌停",
                "board": board,
                "limit": limit,
                "turnover_rate": r.get("turnover_rate"),
                "volume": r.get("volume"),
                "capital_flow": r.get("capital_flow"),
            })

    # 按换手率排序（越活跃越靠前）
    hits.sort(key=lambda x: x.get("turnover_rate") or 0, reverse=True)
    return hits


def detect_long_lower_shadow(
    symbols: list[str],
    shadow_ratio: float = 0.6,   # 下影线占整根 K 线比例
    body_ratio: float = 0.3,     # 实体相对较小（十字星特征）
    close_near_open_pct: float = 1.0,  # 收盘与开盘差距 < 1%
) -> list[dict]:
    """
    检测长下影线形态。

    形态特征：
    - 盘中被打到低位（长下影线）
    - 收盘拉回到开盘价附近（实体很小）
    - 下影线长度 / 总振幅 > shadow_ratio

    含义：有人砸盘但被更强的买盘接回来了，可能是短期底部信号。
    如果配合龙虎榜机构买入，信号更强。
    """
    fetcher = get_fetcher()

    # 用 candlesticks 获取日线 OHLC
    hits = []
    for sym in symbols:
        try:
            candles = fetcher.get_candlesticks(sym, period="Day", count=1)
            if not candles:
                continue

            # candlesticks 返回的是对象列表
            c = candles[0] if hasattr(candles, '__iter__') else candles

            # 提取 OHLC
            open_p = float(c.open) if c.open else 0
            high = float(c.high) if c.high else 0
            low = float(c.low) if c.low else 0
            close = float(c.close) if c.close else 0

            if high <= low:
                continue

            total_range = high - low
            upper_shadow = high - max(open_p, close)
            lower_shadow = min(open_p, close) - low
            body = abs(close - open_p)

            # 条件 1：下影线占比足够大
            if lower_shadow / total_range < shadow_ratio:
                continue

            # 条件 2：实体相对较小
            if body / total_range > body_ratio:
                continue

            # 条件 3：收盘价接近开盘价
            if open_p > 0 and abs(close - open_p) / open_p * 100 > close_near_open_pct:
                continue

            # 是否翻红
            turned_red = close > open_p

            hits.append({
                "symbol": sym,
                "open": open_p,
                "high": high,
                "low": low,
                "close": close,
                "lower_shadow_pct": round(lower_shadow / total_range * 100, 1),
                "body_pct": round(body / total_range * 100, 1),
                "turned_red": turned_red,
                "total_range_pct": round(total_range / open_p * 100, 2) if open_p > 0 else None,
            })

        except Exception as e:
            logger.warning(f"检测 {sym} 长下影线失败: {e}")
            continue

    # 按下影线占比排序
    hits.sort(key=lambda x: x["lower_shadow_pct"], reverse=True)
    return hits


def detect_sudden_volume(
    symbols: list[str],
    volume_multiple: float = 2.0,  # 当日量是 N 日均量的几倍
    lookback_days: int = 5,
) -> list[dict]:
    """
    检测放量异动。当日成交量远超近期均值。
    """
    fetcher = get_fetcher()
    hits = []

    for sym in symbols:
        try:
            candles = fetcher.get_candlesticks(sym, period="Day", count=lookback_days + 1)
            if not candles or len(candles) < lookback_days + 1:
                continue

            # 最近 N+1 天的成交量
            volumes = [float(c.volume) if c.volume else 0 for c in candles]
            today_vol = volumes[-1]
            avg_vol = sum(volumes[:-1]) / lookback_days if lookback_days > 0 else today_vol

            if avg_vol <= 0:
                continue

            ratio = today_vol / avg_vol
            if ratio >= volume_multiple:
                # 同时获取涨跌幅
                calc = fetcher.get_calc_indexes([sym])
                chg = calc[0].get("change_rate") if calc else None

                hits.append({
                    "symbol": sym,
                    "volume_ratio": round(ratio, 2),
                    "today_volume": today_vol,
                    "avg_volume_5d": round(avg_vol, 0),
                    "change_rate": chg,
                })

        except Exception as e:
            logger.warning(f"检测 {sym} 放量失败: {e}")
            continue

    hits.sort(key=lambda x: x["volume_ratio"], reverse=True)
    return hits


def scan_all(
    symbols: list[str] | None = None,
    board_map: dict[str, str] | None = None,
    limit: int = 50,
) -> dict:
    """
    全市场异动扫描，返回三类信号的汇总。

    如果 symbols 不传，默认使用全 A 股列表（8088 只，较慢）。
    """
    if symbols is None:
        fetcher = get_fetcher()
        stocks = fetcher.get_all_cn_stocks()
        symbols = [s["symbol"] for s in stocks]
        logger.info(f"全市场扫描: {len(symbols)} 只股票")

    logger.info(f"扫描涨跌停...")
    limit_hits = detect_limit_up_down(symbols, board_map)

    logger.info(f"扫描长下影线...")
    # 长下影线需要逐个调 candle，较慢，先扫涨跌停池 + 放量池
    shadow_hits = detect_long_lower_shadow(symbols[:limit])

    logger.info(f"扫描放量...")
    volume_hits = detect_sudden_volume(symbols[:limit])

    return {
        "limit_up_down": limit_hits,
        "long_lower_shadow": shadow_hits,
        "sudden_volume": volume_hits,
        "scanned_count": len(symbols),
    }


def print_scan_report(scan_result: dict) -> None:
    """CLI 格式的异动扫描报告。"""
    print("\n" + "=" * 60)
    print(f"  异动扫描报告（扫描 {scan_result['scanned_count']} 只）")
    print("=" * 60)

    # 涨跌停
    lud = scan_result["limit_up_down"]
    print(f"\n🔴🟢 涨跌停 ({len(lud)} 只)")
    print("-" * 40)
    for s in lud[:20]:
        emoji = "🔴" if s["type"] == "涨停" else "🟢"
        chg = s["change_rate"]
        chg_str = f"{chg:+.2f}%" if chg is not None else ""
        print(f"  {emoji} {s['symbol']} {chg_str} | {s['type']}({s['limit']}%) | 换手:{s['turnover_rate']}%")

    # 长下影线
    shadow = scan_result["long_lower_shadow"]
    print(f"\n📏 长下影线 ({len(shadow)} 只)")
    print("-" * 40)
    for s in shadow[:20]:
        flag = "🔴翻红" if s["turned_red"] else "⚪"
        print(f"  {s['symbol']} | 开:{s['open']} 收:{s['close']} 低:{s['low']}")
        print(f"    下影线:{s['lower_shadow_pct']}% | 实体:{s['body_pct']}% | {flag}")

    # 放量
    vol = scan_result["sudden_volume"]
    print(f"\n📊 放量异动 ({len(vol)} 只)")
    print("-" * 40)
    for s in vol[:20]:
        chg = s.get("change_rate")
        chg_str = f"{chg:+.2f}%" if chg is not None else ""
        print(f"  {s['symbol']} | 量比:{s['volume_ratio']}倍 | 涨跌:{chg_str}")

    print("=" * 60 + "\n")
