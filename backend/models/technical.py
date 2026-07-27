"""技术分析模块。计算常用技术指标，筛选超跌/超买信号。

参考：RSI, MACD, 布林带, KDJ, 均线系统
"""
import numpy as np
from loguru import logger
from backend.data.fetcher import get_fetcher


def calc_rsi(close_prices: list[float], period: int = 14) -> float | None:
    """计算 RSI（相对强弱指数）。< 30 超卖, > 70 超买。"""
    if len(close_prices) < period + 1:
        return None
    closes = np.array(close_prices[-period - 1:])
    deltas = np.diff(closes)
    gains = np.sum(deltas[deltas > 0]) / period
    losses = -np.sum(deltas[deltas < 0]) / period
    if losses == 0:
        return 100.0
    rs = gains / losses
    return round(100 - 100 / (1 + rs), 1)


def calc_macd(close_prices: list[float], fast=12, slow=26, signal=9):
    """计算 MACD。返回 (dif, dea, histogram)。DIF 上穿 DEA = 金叉买入。"""
    if len(close_prices) < slow + signal:
        return None, None, None
    closes = np.array(close_prices)
    ema_fast = _ema(closes, fast)
    ema_slow = _ema(closes, slow)
    dif = ema_fast - ema_slow
    dea = _ema(dif, signal)
    hist = (dif - dea) * 2  # 柱状图
    return round(dif[-1], 3), round(dea[-1], 3), round(hist[-1], 3)


def _ema(data: np.ndarray, period: int) -> np.ndarray:
    """指数移动平均。"""
    result = np.zeros_like(data)
    result[0] = data[0]
    multiplier = 2 / (period + 1)
    for i in range(1, len(data)):
        result[i] = (data[i] - result[i - 1]) * multiplier + result[i - 1]
    return result


def calc_bollinger(close_prices: list[float], period: int = 20, std_dev: float = 2.0):
    """布林带。返回 (upper, middle, lower, bandwidth%, current_position%)。
    current_position < 0 → 跌破下轨（超卖），> 100 → 突破上轨（超买）。
    """
    if len(close_prices) < period:
        return None, None, None, None, None
    closes = np.array(close_prices[-period:])
    middle = np.mean(closes)
    std = np.std(closes)
    upper = middle + std_dev * std
    lower = middle - std_dev * std
    current = closes[-1]
    # 当前价在布林带中的位置 (0=下轨, 100=上轨)
    if upper - lower > 0:
        position = (current - lower) / (upper - lower) * 100
    else:
        position = 50
    bandwidth = (upper - lower) / middle * 100  # 带宽百分比
    return round(upper, 2), round(middle, 2), round(lower, 2), round(bandwidth, 2), round(position, 1)


def calc_kdj(high_prices, low_prices, close_prices, period=9, m1=3, m2=3):
    """KDJ 指标。K < 20 超卖, K > 80 超买。"""
    if len(close_prices) < period + m1 + m2:
        return None, None, None
    high_arr = np.array(high_prices)
    low_arr = np.array(low_prices)
    close_arr = np.array(close_prices)

    k_values, d_values = [], []
    for i in range(period - 1, len(close_arr)):
        hh = np.max(high_arr[i - period + 1:i + 1])
        ll = np.min(low_arr[i - period + 1:i + 1])
        rsv = (close_arr[i] - ll) / (hh - ll) * 100 if hh != ll else 50
        if not k_values:
            k_values.append(rsv)
            d_values.append(rsv)
        else:
            k = k_values[-1] * (m1 - 1) / m1 + rsv / m1
            d = d_values[-1] * (m2 - 1) / m2 + k / m2
            k_values.append(k)
            d_values.append(d)

    if not k_values:
        return None, None, None
    k = k_values[-1]
    d = d_values[-1]
    j = 3 * k - 2 * d
    return round(k, 1), round(d, 1), round(j, 1)


def calc_ma_trend(close_prices: list[float]) -> dict:
    """计算均线排列状态。多头排列 = 短期均线 > 长期均线。"""
    closes = np.array(close_prices)
    ma5 = np.mean(closes[-5:]) if len(closes) >= 5 else None
    ma10 = np.mean(closes[-10:]) if len(closes) >= 10 else None
    ma20 = np.mean(closes[-20:]) if len(closes) >= 20 else None
    ma60 = np.mean(closes[-60:]) if len(closes) >= 60 else None

    if ma5 and ma10 and ma20:
        if ma5 > ma10 > ma20:
            trend = "多头排列"
        elif ma5 < ma10 < ma20:
            trend = "空头排列"
        else:
            trend = "震荡"
    else:
        trend = "数据不足"

    return {
        "ma5": round(ma5, 2) if ma5 else None,
        "ma10": round(ma10, 2) if ma10 else None,
        "ma20": round(ma20, 2) if ma20 else None,
        "ma60": round(ma60, 2) if ma60 else None,
        "trend": trend,
    }


# ── 超跌扫描 ────────────────────────────────────

def scan_oversold(symbols: list[str], lookback: int = 60) -> list[dict]:
    """
    扫描超跌股票。多条件共振时信号更强。

    信号权重（每满足一个 +1）：
    - RSI < 30（超卖）
    - 价格触及布林下轨
    - KDJ-K < 20
    - 空头排列（均线压制）
    - 近5日跌幅 > 10%（短期超跌）
    """
    fetcher = get_fetcher()
    hits = []

    for sym in symbols:
        try:
            candles = fetcher.get_candlesticks(sym, period="Day", count=lookback + 10)
            if not candles or len(candles) < 30:
                continue

            closes = [float(c.close) for c in candles if c.close]
            highs = [float(c.high) for c in candles if c.high]
            lows = [float(c.low) for c in candles if c.low]

            if len(closes) < 30:
                continue

            rsi = calc_rsi(closes)
            _, mid_bb, lower_bb, _, bb_pos = calc_bollinger(closes)
            k, d, j = calc_kdj(highs, lows, closes)
            ma_info = calc_ma_trend(closes)
            dif, dea, hist = calc_macd(closes)

            # 5日跌幅
            chg_5d = (closes[-1] / closes[-6] - 1) * 100 if len(closes) >= 6 else None

            signals = []
            score = 0

            if rsi is not None and rsi < 30:
                signals.append(f"RSI={rsi}(超卖)")
                score += 1
            if bb_pos is not None and bb_pos < 10:
                signals.append(f"布林触下轨({bb_pos:.0f}%)")
                score += 1
            if k is not None and k < 20:
                signals.append(f"K={k}(超卖)")
                score += 1
            if ma_info["trend"] == "空头排列":
                signals.append("空头排列")
                score += 1
            if chg_5d is not None and chg_5d < -10:
                signals.append(f"5日跌{chg_5d:.1f}%")
                score += 1

            if score >= 2:  # 至少两个信号共振
                hits.append({
                    "symbol": sym,
                    "rsi": rsi,
                    "bb_position": bb_pos,
                    "bb_lower": lower_bb,
                    "kdj_k": k,
                    "kdj_d": d,
                    "kdj_j": j,
                    "ma_trend": ma_info["trend"],
                    "macd_dif": dif,
                    "macd_dea": dea,
                    "change_5d": round(chg_5d, 2) if chg_5d else None,
                    "signals": signals,
                    "score": score,
                    "close": closes[-1],
                })

        except Exception as e:
            logger.debug(f"技术分析 {sym} 失败: {e}")
            continue

    hits.sort(key=lambda x: x["score"], reverse=True)
    return hits


def scan_overbought(symbols: list[str], lookback: int = 60) -> list[dict]:
    """扫描超买股票（RSI > 70、触上轨、K > 80 等）。"""
    fetcher = get_fetcher()
    hits = []

    for sym in symbols:
        try:
            candles = fetcher.get_candlesticks(sym, period="Day", count=lookback + 10)
            if not candles or len(candles) < 30:
                continue

            closes = [float(c.close) for c in candles if c.close]
            highs = [float(c.high) for c in candles if c.high]
            lows = [float(c.low) for c in candles if c.low]
            if len(closes) < 30:
                continue

            rsi = calc_rsi(closes)
            upper_bb, _, _, _, bb_pos = calc_bollinger(closes)
            k, d, j = calc_kdj(highs, lows, closes)

            chg_5d = (closes[-1] / closes[-6] - 1) * 100 if len(closes) >= 6 else None

            signals = []
            score = 0
            if rsi is not None and rsi > 70:
                signals.append(f"RSI={rsi}(超买)")
                score += 1
            if bb_pos is not None and bb_pos > 90:
                signals.append(f"布林触上轨({bb_pos:.0f}%)")
                score += 1
            if k is not None and k > 80:
                signals.append(f"K={k}(超买)")
                score += 1
            if chg_5d is not None and chg_5d > 15:
                signals.append(f"5日涨{chg_5d:.1f}%")
                score += 1

            if score >= 2:
                hits.append({
                    "symbol": sym,
                    "rsi": rsi,
                    "bb_position": bb_pos,
                    "bb_upper": upper_bb,
                    "kdj_k": k,
                    "change_5d": round(chg_5d, 2) if chg_5d else None,
                    "signals": signals,
                    "score": score,
                    "close": closes[-1],
                })
        except Exception as e:
            logger.debug(f"技术分析 {sym} 失败: {e}")
            continue

    hits.sort(key=lambda x: x["score"], reverse=True)
    return hits
