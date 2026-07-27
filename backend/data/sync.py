"""数据同步模块。定时拉取数据并缓存到 JSON 文件。"""
import json
import time
from pathlib import Path
from datetime import datetime
from loguru import logger

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
DATA_DIR.mkdir(exist_ok=True)


def _save(path: Path, data: dict):
    path.write_text(json.dumps(data, ensure_ascii=False, default=str))


def _load(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def _age_minutes(path: Path) -> float:
    """缓存文件的年龄（分钟）。"""
    if not path.exists():
        return float("inf")
    ago = time.time() - path.stat().st_mtime
    return ago / 60


# ── 股票快照（市值前 500）──────────────────────

def sync_stock_snapshot(top_n: int = 500):
    """拉取全市场市值前 N 的股票数据，缓存到 JSON。"""
    from backend.data.fetcher import get_fetcher

    logger.info(f"同步股票快照 (top {top_n})...")
    fetcher = get_fetcher()

    # 1. 全市场列表
    stocks = fetcher.get_all_cn_stocks()
    name_map = {s["symbol"]: s["name_cn"] for s in stocks}

    # 2. 分批拉 calc_indexes
    all_data = []
    symbols = [s["symbol"] for s in stocks]
    batch_size = 150
    for i in range(0, min(len(symbols), 3000), batch_size):
        batch = symbols[i:i + batch_size]
        try:
            results = fetcher.get_calc_indexes(batch)
            all_data.extend(results)
        except Exception as e:
            logger.warning(f"batch {i} 失败: {e}")
            continue
        time.sleep(0.3)  # 避免触发限流

    # 3. 按市值排序取 top N
    valid = [d for d in all_data if d.get("total_market_value")]
    valid.sort(key=lambda x: x.get("total_market_value", 0), reverse=True)

    stock_list = []
    for d in valid[:top_n]:
        sym = d["symbol"]
        stock_list.append({
            "symbol": sym,
            "name": name_map.get(sym, sym),
            "change_rate": d.get("change_rate"),
            "ytd_change_rate": d.get("ytd_change_rate"),
            "pe_ttm": d.get("pe_ttm_ratio"),
            "pb": d.get("pb_ratio"),
            "market_cap": d.get("total_market_value"),
            "turnover": d.get("turnover"),
            "turnover_rate": d.get("turnover_rate"),
            "capital_flow": d.get("capital_flow"),
            "dividend_ratio": d.get("dividend_ratio_ttm"),
            "amplitude": d.get("amplitude"),
        })

    data = {
        "updated_at": datetime.now().isoformat(),
        "count": len(stock_list),
        "stocks": stock_list,
    }
    _save(DATA_DIR / "stock_snapshot.json", data)
    logger.info(f"股票快照已保存: {len(stock_list)} 只")
    return data


def get_stock_snapshot(max_age_min: int = 60) -> dict | None:
    """读取缓存的股票快照。超过 max_age_min 分钟返回 None。"""
    path = DATA_DIR / "stock_snapshot.json"
    if _age_minutes(path) > max_age_min:
        return None
    return _load(path)


# ── 板块快照 ────────────────────────────────────

def sync_sector_snapshot():
    """拉取板块排名数据并缓存。"""
    from backend.models.sector import get_sector_ranking

    logger.info("同步板块快照...")
    data = get_sector_ranking()
    data["updated_at"] = datetime.now().isoformat()
    _save(DATA_DIR / "sector_snapshot.json", data)
    logger.info(f"板块快照已保存: {len(data.get('sectors', []))} 个板块")
    return data


def get_sector_snapshot(max_age_min: int = 60) -> dict | None:
    path = DATA_DIR / "sector_snapshot.json"
    if _age_minutes(path) > max_age_min:
        return None
    return _load(path)


# ── 龙虎榜快照 ──────────────────────────────────

def sync_lhb_snapshot(days: int = 5):
    """拉取最近 N 天龙虎榜数据并缓存。"""
    from backend.data.lhb import get_daily_lhb, filter_institutional

    logger.info(f"同步龙虎榜 (最近 {days} 天)...")
    end = datetime.now()
    start = end - __import__('datetime').timedelta(days=days)
    df = get_daily_lhb(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"))

    records = df.to_dict(orient="records") if len(df) > 0 else []
    data = {
        "updated_at": datetime.now().isoformat(),
        "total": len(records),
        "records": records,
    }
    _save(DATA_DIR / "lhb_snapshot.json", data)
    logger.info(f"龙虎榜已保存: {len(records)} 条")
    return data


def get_lhb_snapshot(max_age_min: int = 120) -> dict | None:
    path = DATA_DIR / "lhb_snapshot.json"
    if _age_minutes(path) > max_age_min:
        return None
    return _load(path)


# ── 全量同步 ────────────────────────────────────

def sync_all():
    """执行一次全量同步。"""
    logger.info("=" * 40)
    logger.info("开始全量数据同步")
    t0 = time.time()

    try:
        sync_sector_snapshot()
    except Exception as e:
        logger.error(f"板块同步失败: {e}")

    try:
        sync_stock_snapshot(top_n=500)
    except Exception as e:
        logger.error(f"股票同步失败: {e}")

    try:
        sync_lhb_snapshot(days=5)
    except Exception as e:
        logger.error(f"龙虎榜同步失败: {e}")

    elapsed = time.time() - t0
    logger.info(f"全量同步完成, 耗时 {elapsed:.0f}s")
    logger.info("=" * 40)


# ── 定时循环 ────────────────────────────────────

def run_scheduler(interval_minutes: int = 30):
    """启动定时同步循环（阻塞）。"""
    logger.info(f"定时同步已启动, 间隔 {interval_minutes} 分钟")

    # 首次立即执行
    sync_all()

    while True:
        logger.info(f"下次同步: {interval_minutes} 分钟后")
        time.sleep(interval_minutes * 60)
        try:
            sync_all()
        except Exception as e:
            logger.error(f"定时同步异常: {e}")


if __name__ == "__main__":
    import sys
    interval = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    run_scheduler(interval)
