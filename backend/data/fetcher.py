"""LongPort SDK 封装。统一管理 QuoteContext，所有数据获取走这里。"""
from decimal import Decimal
from typing import Any, Optional
from loguru import logger
from longport.openapi import QuoteContext, Config, Market, CalcIndex, SecurityBoard


def _to_float(v: Any) -> float | None:
    """将 Decimal 或其他数值类型转为 float。None 保持 None。"""
    if v is None:
        return None
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    return v


class DataFetcher:
    """LongPort 数据获取的统一入口。"""

    def __init__(self):
        self._ctx: Optional[QuoteContext] = None

    @property
    def ctx(self) -> QuoteContext:
        if self._ctx is None:
            from backend.config import config

            lp_config = Config(
                app_key=config.LONGPORT_APP_KEY,
                app_secret=config.LONGPORT_APP_SECRET,
                access_token=config.LONGPORT_ACCESS_TOKEN,
            )
            self._ctx = QuoteContext(lp_config)
            logger.info("LongPort QuoteContext 已初始化")
        return self._ctx

    # ── 市场概况 ──────────────────────────────────

    def get_market_temperature(self) -> dict:
        """获取 A 股全市场温度。"""
        temp = self.ctx.market_temperature(Market.CN)
        return {
            "temperature": temp.temperature,
            "sentiment": temp.sentiment,
            "valuation": temp.valuation,
            "description": temp.description,
        }

    # ── 标的信息 ──────────────────────────────────

    def get_all_cn_stocks(self) -> list[dict]:
        """获取全部 A 股列表（symbol + 名称）。缓存友好，8088 只。"""
        securities = self.ctx.security_list(Market.CN)
        return [
            {
                "symbol": s.symbol,
                "name_cn": s.name_cn,
                "name_en": s.name_en,
            }
            for s in securities
        ]

    def get_static_info(self, symbols: list[str]) -> list[dict]:
        """获取个股基本面元数据。支持批量，单次上限未知（建议 ≤ 500）。"""
        infos = self.ctx.static_info(symbols)
        return [
            {
                "symbol": i.symbol,
                "name_cn": i.name_cn,
                "name_en": i.name_en,
                "board": str(i.board),
                "exchange": i.exchange,
                "currency": i.currency,
                "lot_size": _to_float(i.lot_size),
                "eps": _to_float(i.eps),
                "eps_ttm": _to_float(i.eps_ttm),
                "bps": _to_float(i.bps),
                "dividend_yield": _to_float(i.dividend_yield),  # 注意：可能是每股股利而非收益率
                "total_shares": _to_float(i.total_shares),
                "circulating_shares": _to_float(i.circulating_shares),
            }
            for i in infos
        ]

    # ── 行情 & 指标 ───────────────────────────────

    # 常用指标集合
    COMMON_INDEXES = [
        CalcIndex.ChangeRate,
        CalcIndex.YtdChangeRate,
        CalcIndex.FiveDayChangeRate,
        CalcIndex.PeTtmRatio,
        CalcIndex.PbRatio,
        CalcIndex.TotalMarketValue,
        CalcIndex.TurnoverRate,
        CalcIndex.Turnover,
        CalcIndex.Volume,
        CalcIndex.CapitalFlow,
        CalcIndex.Amplitude,
        CalcIndex.VolumeRatio,
        CalcIndex.DividendRatioTtm,
    ]

    def get_calc_indexes(
        self, symbols: list[str], indexes: Optional[list[CalcIndex]] = None
    ) -> list[dict]:
        """批量获取量化指标（PE/PB/涨跌幅/市值/换手率/资金流向等）。"""
        if indexes is None:
            indexes = self.COMMON_INDEXES
        results = self.ctx.calc_indexes(symbols, indexes)
        return [
            {
                "symbol": r.symbol,
                "change_rate": _to_float(r.change_rate),
                "ytd_change_rate": _to_float(r.ytd_change_rate),
                "five_day_change_rate": _to_float(r.five_day_change_rate),
                "pe_ttm_ratio": _to_float(r.pe_ttm_ratio),
                "pb_ratio": _to_float(r.pb_ratio),
                "total_market_value": _to_float(r.total_market_value),
                "turnover_rate": _to_float(r.turnover_rate),
                "turnover": _to_float(r.turnover),
                "volume": _to_float(r.volume),
                "capital_flow": _to_float(r.capital_flow),
                "amplitude": _to_float(r.amplitude),
                "volume_ratio": _to_float(r.volume_ratio),
                "dividend_ratio_ttm": _to_float(r.dividend_ratio_ttm),
            }
            for r in results
        ]

    def get_quote(self, symbols: list[str]) -> list[dict]:
        """获取实时行情。"""
        quotes = self.ctx.quote(symbols)
        return [
            {
                "symbol": q.symbol,
                "last_done": _to_float(q.last_done),
                "open": _to_float(q.open),
                "high": _to_float(q.high),
                "low": _to_float(q.low),
                "prev_close": _to_float(q.prev_close),
                "volume": _to_float(q.volume),
                "turnover": _to_float(q.turnover),
                "trade_status": str(q.trade_status),
                "timestamp": q.timestamp,
            }
            for q in quotes
        ]

    # ── K 线 ──────────────────────────────────────

    def get_candlesticks(
        self, symbol: str, period: str = "Day", count: int = 250, adjust_type: str = "NoAdjust"
    ):
        """获取 K 线数据。period: Day/Week/Month/Min_1/Min_5...。adjust_type: NoAdjust/ForwardAdjust。"""
        from longport.openapi import Period, AdjustType

        period_map = {
            "Day": Period.Day, "Week": Period.Week, "Month": Period.Month,
            "Min_1": Period.Min_1, "Min_5": Period.Min_5, "Min_15": Period.Min_15,
            "Min_30": Period.Min_30, "Min_60": Period.Min_60,
        }
        adjust_map = {
            "ForwardAdjust": AdjustType.ForwardAdjust,
            "NoAdjust": AdjustType.NoAdjust,
        }

        return self.ctx.candlesticks(
            symbol,
            period_map.get(period, Period.Day),
            count,
            adjust_map.get(adjust_type, AdjustType.NoAdjust),
        )

    # ── 资金流向 ──────────────────────────────────

    def get_capital_flow(self, symbol: str) -> list[dict]:
        """获取个股日内资金流向时序。"""
        lines = self.ctx.capital_flow(symbol)
        return [{"inflow": l.inflow, "timestamp": l.timestamp} for l in lines]

    def get_capital_distribution(self, symbol: str) -> dict:
        """获取个股资金分布（大中小单买卖）。"""
        d = self.ctx.capital_distribution(symbol)
        return {
            "capital_in": d.capital_in,
            "capital_out": d.capital_out,
            "timestamp": d.timestamp,
        }


# 全局单例
_fetcher: Optional[DataFetcher] = None


def get_fetcher() -> DataFetcher:
    global _fetcher
    if _fetcher is None:
        _fetcher = DataFetcher()
    return _fetcher
