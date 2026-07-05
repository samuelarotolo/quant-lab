"""Provider registry: importing this package registers all concrete providers."""

from app.data.providers.alpaca_provider import AlpacaProvider
from app.data.providers.base import (
    PROVIDERS,
    MarketDataProvider,
    ProviderUnavailable,
    register,
)
from app.data.providers.databento_provider import DatabentoProvider
from app.data.providers.edgar_provider import EdgarProvider
from app.data.providers.fred_provider import FredProvider
from app.data.providers.polygon_provider import PolygonProvider
from app.data.providers.yfinance_provider import YFinanceProvider

register(YFinanceProvider())
register(AlpacaProvider())
register(FredProvider())
register(EdgarProvider())
register(DatabentoProvider())
register(PolygonProvider())

__all__ = [
    "PROVIDERS",
    "MarketDataProvider",
    "ProviderUnavailable",
    "register",
]
