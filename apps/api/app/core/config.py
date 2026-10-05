from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# 本文件在 workpilot/apps/api/app/core/config.py
# parents[0]=core [1]=app [2]=api [3]=apps [4]=workpilot（仓库根，.env 所在）
ROOT_DIR = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",  # .env 里有 EMBEDDING_/MINIO_ 等暂未使用的键，忽略而不是报错
    )

    app_env: Literal["dev", "test", "prod"] = "dev"  # 对应 APP_ENV（大小写不敏感）
    log_level: str = "INFO"
    app_version: str = "0.0.1"

    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: SecretStr = SecretStr("")  # SecretStr：print / repr 显示为 **********
    llm_model: str = "deepseek-chat"
    llm_timeout_s: float = 30.0
    llm_max_attempts: int = 3


@lru_cache
def get_settings() -> Settings:
    """进程内只解析一次 .env；测试中用 dependency_overrides 替换。"""
    return Settings()
