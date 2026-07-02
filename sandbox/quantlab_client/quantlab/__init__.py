"""quantlab — in-sandbox data access for quant-lab projects.

    import quantlab as ql
    spy = ql.ohlcv("SPY", granularity="1d", start="2020-01-01")
    rates = ql.fred("DGS10")
    filings = ql.edgar_filings("AAPL", form="10-K")
"""

from quantlab.client import edgar_filings, fred, ohlcv, providers, query
from quantlab.errors import AuthError, ProviderUnavailableError, QuantlabError

__all__ = [
    "ohlcv",
    "fred",
    "edgar_filings",
    "providers",
    "query",
    "QuantlabError",
    "ProviderUnavailableError",
    "AuthError",
]
