from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Auth
    app_password: str
    secret_key: str
    session_cookie_name: str = "quantlab_session"
    session_max_age_s: int = 30 * 24 * 3600

    # Anthropic
    anthropic_api_key: str
    agent_model: str = "claude-opus-4-8"
    agent_effort: str = "high"
    agent_max_iterations: int = 25
    agent_max_tokens: int = 64000

    # Infra
    database_url: str
    s3_endpoint: str
    s3_access_key: str
    s3_secret_key: str
    s3_bucket: str = "quantlab"

    # Sandbox
    sandbox_image: str = "quantlab-sandbox:latest"
    sandbox_network: str = "quantlab_sandbox_net"
    workspaces_volume: str = "quantlab_workspaces"
    workspaces_root: str = "/workspaces"  # mount point inside the backend container
    sandbox_workspace_root: str = "/workspace-root"  # mount point inside sandboxes
    sandbox_mem_limit: str = "2g"
    sandbox_nano_cpus: int = 2_000_000_000
    sandbox_pids_limit: int = 256
    sandbox_default_timeout_s: int = 300
    max_concurrent_sandboxes: int = 3

    # Internal API (sandbox → backend)
    internal_api_url: str = "http://backend:8000"

    # Data providers (all optional)
    fred_api_key: str = ""
    alpaca_api_key: str = ""
    alpaca_api_secret: str = ""
    databento_api_key: str = ""
    polygon_api_key: str = ""
    edgar_user_agent: str = "quant-lab personal research"

    # Embeddings (Pine example search). Optional: without a key, search falls
    # back to Postgres full-text ranking.
    voyage_api_key: str = ""
    voyage_model: str = "voyage-3.5"
    embedding_dims: int = 1024

    # TradingView MCP bridge (optional). When set, the agent gains live
    # TradingView tools (real Pine compilation, strategy results, quotes).
    # Local dev: http://host.docker.internal:8974/mcp with the bridge running
    # on the host (`make tv-bridge`).
    tradingview_mcp_url: str = ""
    tradingview_mcp_timeout_s: int = 120

    # Data cache staleness policy: TTL for the partition containing "now"
    # (past partitions are immutable). Override per deployment via env.
    cache_ttl_yearly_s: int = 24 * 3600  # daily bars / macro series
    cache_ttl_monthly_s: int = 3600  # intraday bars
    cache_ttl_daily_s: int = 15 * 60  # trades / top-of-book

    # VFS
    reingest_max_file_bytes: int = 50 * 1024 * 1024
    reingest_denylist: tuple[str, ...] = ("__pycache__", ".ipynb_checkpoints", ".git")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
