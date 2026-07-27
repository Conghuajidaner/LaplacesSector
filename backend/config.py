"""配置加载。从环境变量和 .env 文件读取。"""
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


class Config:
    # LongPort 凭证
    LONGPORT_APP_KEY: str = os.getenv("LONGPORT_APP_KEY", "")
    LONGPORT_APP_SECRET: str = os.getenv("LONGPORT_APP_SECRET", "")
    LONGPORT_ACCESS_TOKEN: str = os.getenv("LONGPORT_ACCESS_TOKEN", "")

    # 数据目录
    DATA_DIR: Path = PROJECT_ROOT / "data"

    # 关注的市场指数（用于每日速览）
    CN_INDEX_WATCH: list[str] = [
        s.strip()
        for s in os.getenv("CN_INDEX_WATCH", "000001.SH,399001.SZ,399006.SZ,000688.SH").split(",")
        if s.strip()
    ]

    # 缓存文件路径
    @property
    def sector_indices_path(self) -> Path:
        return PROJECT_ROOT / "config" / "sector_indices.json"

    @property
    def stock_list_cache_path(self) -> Path:
        return self.DATA_DIR / "cn_stock_list.json"

    @property
    def market_snapshot_db_path(self) -> Path:
        return self.DATA_DIR / "market_snapshot.db"


config = Config()

# 确保数据目录存在
config.DATA_DIR.mkdir(parents=True, exist_ok=True)
