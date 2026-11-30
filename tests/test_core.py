"""Unit test cho phiên bản thu gọn: collect, valuation, publish."""

import pandas as pd
import pytest

from collect import collect_market_data
from publish import publish_valuations, to_onchain_value
from valuation import classify_signal, run_valuation


def test_collect_and_valuation_pipeline(tmp_path):
    market_csv = tmp_path / "market_data.csv"
    results_csv = tmp_path / "results.csv"

    df = collect_market_data(out_path=market_csv, use_mock=True)
    assert len(df) == 8
    assert {"symbol", "sector", "price_usd", "market_cap", "volume_24h", "tvl", "sepolia_address"} <= set(df.columns)

    res = run_valuation(data_path=market_csv, out_path=results_csv)
    assert len(res) == 8
    assert (res["fair_price"] > 0).all()
    assert set(res["signal"]) <= {"Undervalued", "Fair", "Overvalued"}

    dry = publish_valuations(results_path=results_csv, token_symbol="UNI", dry_run=True)
    assert len(dry) == 1
    assert dry.iloc[0]["symbol"] == "UNI"
    assert dry.iloc[0]["onchain_value"] == to_onchain_value(dry.iloc[0]["fair_price_usd"])


def test_valuation_sector_median_formula(tmp_path):
    market_csv = tmp_path / "market_data.csv"
    results_csv = tmp_path / "results.csv"

    pd.DataFrame(
        {
            "date": ["2026-11-30"] * 3,
            "symbol": ["A", "B", "C"],
            "name": ["Token A", "Token B", "Token C"],
            "sector": ["DEX", "DEX", "DEX"],
            "price_usd": [10.0, 20.0, 30.0],
            "market_cap": [100.0, 200.0, 300.0],
            "volume_24h": [50.0, 100.0, 150.0],
            "circulating_supply": [10.0, 10.0, 10.0],
            "tvl": [100.0, 100.0, 100.0],  # MC/TVL = 1, 2, 3 -> median = 2; NVT = 2, 2, 2 -> median = 2
            "sepolia_address": ["0x1f9840a85d5aF5bf1D1762F925BDADdC4201F984"] * 3,
        }
    ).to_csv(market_csv, index=False)

    res = run_valuation(data_path=market_csv, out_path=results_csv)
    assert res["fair_price_mctvl"].tolist() == pytest.approx([20.0, 20.0, 20.0])
    assert res["fair_price_nvt"].tolist() == pytest.approx([10.0, 20.0, 30.0])


def test_classify_signal_and_scaling():
    assert classify_signal(15.0) == "Undervalued"
    assert classify_signal(-15.0) == "Overvalued"
    assert classify_signal(5.0) == "Fair"
    assert to_onchain_value(8.25) == 825_000_000
    with pytest.raises(ValueError):
        to_onchain_value(0.0)
