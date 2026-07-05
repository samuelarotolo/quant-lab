"""quantlab — in-sandbox data access for quant-lab projects.

    import quantlab as ql
    spy = ql.ohlcv("SPY", granularity="1d", start="2020-01-01")
    rates = ql.fred("DGS10")
    filings = ql.edgar_filings("AAPL", form="10-K")
"""

from quantlab.client import book_l1, edgar_filings, fred, ohlcv, providers, query, trades
from quantlab.errors import AuthError, ProviderUnavailableError, QuantlabError

__all__ = [
    "ohlcv",
    "trades",
    "book_l1",
    "fred",
    "edgar_filings",
    "providers",
    "query",
    "QuantlabError",
    "ProviderUnavailableError",
    "AuthError",
]
