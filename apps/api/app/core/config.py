from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.llm_providers import PROVIDERS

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

    # ===== LLM（供应商预设见 app/core/llm_providers.py）=====
    # 切换供应商只改 LLM_PROVIDER 一行；两个 key 分开存，切回来不用重填
    llm_provider: Literal["deepseek", "doubao", "ollama"] = "deepseek"
    deepseek_api_key: SecretStr = SecretStr("")
    doubao_api_key: SecretStr = SecretStr("")
    llm_model: str = ""  # 留空 = 用预设模型；填了则覆盖（如火山方舟的 ep-xxxxxxxx）
    llm_timeout_s: float = 30.0
    llm_max_attempts: int = 3

    # 版本化 prompt 目录（仓库根/prompts/*.vN.md）
    prompts_dir: Path = ROOT_DIR / "prompts"

    # ===== 成本计量（价格每百万 tokens，未配置则 cost=None，不猜）=====
    price_currency: str = "CNY"
    price_input_hit_per_m: float | None = None     # 每百万 tokens，缓存命中输入
    price_input_miss_per_m: float | None = None    # 每百万 tokens，缓存未命中输入
    price_output_per_m: float | None = None        # 每百万 tokens，输出
    llm_log_path: Path = ROOT_DIR / "data" / "logs" / "llm_calls.jsonl"

    # ===== 对象存储 MinIO（S3 兼容，ingest --upload-raw 用）=====
    minio_endpoint: str = "http://localhost:9000"
    minio_access_key: str = ""
    minio_secret_key: SecretStr = SecretStr("")

    @property
    def llm_base_url(self) -> str:
        return PROVIDERS[self.llm_provider].base_url

    @property
    def llm_model_name(self) -> str:
        return self.llm_model or PROVIDERS[self.llm_provider].model

    @property
    def llm_api_key(self) -> SecretStr:
        own = getattr(self, f"{self.llm_provider}_api_key", None)
        if isinstance(own, SecretStr) and own.get_secret_value():
            return own
        return SecretStr(PROVIDERS[self.llm_provider].api_key)

    @property
    def llm_extra_body(self) -> dict:
        """供应商要求的额外请求体字段，如豆包关思考：{"thinking": {"type": "disabled"}}。"""
        return PROVIDERS[self.llm_provider].extra_body


@lru_cache
def get_settings() -> Settings:
    """进程内只解析一次 .env；测试中用 dependency_overrides 替换。"""
    return Settings()
