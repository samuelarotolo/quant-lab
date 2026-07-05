"""Unit tests for Phase 3 data-layer pieces: partitioning + provider normalizers."""

from datetime import UTC, datetime

from app.data import partitions
from app.data.providers.databento_provider import (
    book_l1_to_table,
    normalize_symbol,
    ohlcv_to_table,
    trades_to_table,
)
from app.data.providers.polygon_provider import aggs_to_table
from app.data.schemas import DataSchema, Granularity


class TestPartitioning:
    def test_kinds(self):
        assert partitions.partition_kind(DataSchema.OHLCV, Granularity.ONE_DAY) == "yearly"
        assert partitions.partition_kind(DataSchema.MACRO_SERIES, None) == "yearly"
        assert partitions.partition_kind(DataSchema.OHLCV, Granularity.ONE_MINUTE) == "monthly"
        assert partitions.partition_kind(DataSchema.TRADES, None) == "daily"
        assert partitions.partition_kind(DataSchema.BOOK_L1, None) == "daily"

    def test_daily_keys_span_range_inclusive(self):
        keys = partitions.partition_keys(
            "daily",
            datetime(2026, 6, 29, 14, 30, tzinfo=UTC),
            datetime(2026, 7, 2, 9, 0, tzinfo=UTC),
        )
        assert keys == ["2026-06-29", "2026-06-30", "2026-07-01", "2026-07-02"]

    def test_daily_span_is_one_day(self):
        start, end = partitions.partition_span("daily", "2026-07-01")
        assert start == datetime(2026, 7, 1, tzinfo=UTC)
        assert end == datetime(2026, 7, 2, tzinfo=UTC)

    def test_monthly_keys_cross_year(self):
        keys = partitions.partition_keys(
            "monthly", datetime(2025, 11, 15, tzinfo=UTC), datetime(2026, 2, 1, tzinfo=UTC)
        )
        assert keys == ["2025-11", "2025-12", "2026-01", "2026-02"]


class TestDatabentoNormalizers:
    def test_symbol_mapping(self):
        assert normalize_symbol("ES") == ("ES.c.0", "continuous")
        assert normalize_symbol("ES.C.0") == ("ES.c.0", "continuous")
        assert normalize_symbol("ESM6") == ("ESM6", "raw_symbol")

    def test_ohlcv_fixed_point_and_ns_timestamps(self):
        records = [
            {
                "hd": {"ts_event": "1751328000000000000"},  # 2025-07-01T00:00:00Z in ns
                "open": "5500250000000",
                "high": 5510000000000,
                "low": "5495750000000",
                "close": "5505500000000",
                "volume": 123456,
            }
        ]
        table = ohlcv_to_table(records)
        row = table.to_pylist()[0]
        assert row["open"] == 5500.25
        assert row["high"] == 5510.0
        assert row["close"] == 5505.5
        assert row["volume"] == 123456.0
        assert row["ts"].year == 2025 and row["ts"].tzinfo is not None

    def test_trades_side_mapping(self):
        records = [
            {
                "hd": {"ts_event": 1751328000000000000},
                "price": "5500000000000",
                "size": 2,
                "side": "B",
            },
            {
                "hd": {"ts_event": 1751328001000000000},
                "price": "5500250000000",
                "size": 1,
                "side": "A",
            },
            {
                "hd": {"ts_event": 1751328002000000000},
                "price": "5500250000000",
                "size": 3,
                "side": "N",
            },
        ]
        table = trades_to_table(records)
        assert table.column("side").to_pylist() == ["buy", "sell", ""]
        assert table.column("price").to_pylist()[0] == 5500.0

    def test_book_l1_levels(self):
        records = [
            {
                "hd": {"ts_event": 1751328000000000000},
                "levels": [
                    {
                        "bid_px": "5499750000000",
                        "ask_px": "5500000000000",
                        "bid_sz": 10,
                        "ask_sz": 7,
                    }
                ],
            }
        ]
        row = book_l1_to_table(records).to_pylist()[0]
        assert row["bid_px"] == 5499.75
        assert row["ask_px"] == 5500.0
        assert row["bid_sz"] == 10.0 and row["ask_sz"] == 7.0

    def test_null_price_sentinel(self):
        records = [
            {
                "hd": {"ts_event": 1751328000000000000},
                "levels": [
                    {
                        "bid_px": 9223372036854775807,
                        "ask_px": "5500000000000",
                        "bid_sz": 0,
                        "ask_sz": 5,
                    }
                ],
            }
        ]
        row = book_l1_to_table(records).to_pylist()[0]
        assert row["bid_px"] is None
        assert row["ask_px"] == 5500.0


class TestPolygonNormalizer:
    def test_aggs_ms_epoch_and_floats(self):
        results = [
            {"t": 1751328000000, "o": 213.5, "h": 215.0, "l": 212.75, "c": 214.25, "v": 1000000},
            {"t": 1751414400000, "o": 214.3, "h": 216.1, "l": 214.0, "c": 215.9},  # no volume
        ]
        table = aggs_to_table(results)
        rows = table.to_pylist()
        assert rows[0]["ts"] == datetime(2025, 7, 1, 0, 0, tzinfo=UTC)
        assert rows[0]["close"] == 214.25
        assert rows[1]["volume"] == 0.0
