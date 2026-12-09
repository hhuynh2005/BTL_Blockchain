"""Unit test bổ sung của Kha & Khanh: kiểm tra quy tắc định giá, Treasury, đánh giá sai số và biểu đồ."""

import pandas as pd
import pytest

from charts import generate_charts
from evaluate import compute_error_metrics, evaluate_results
from treasury import parse_liquid_treasury, update_treasury_data
from valuation import valuate


def test_parse_liquid_treasury_excludes_own_tokens():
    payload = {
        "currentChainTvls": {
            "Ethereum": 1_200_000.0,
            "Arbitrum": 300_000.0,
            "Ethereum-OwnTokens": 50_000_000.0,
            "OwnTokens": 50_000_000.0,
            "staking": 5_000_000.0,
        }
    }
    assert parse_liquid_treasury(payload) == pytest.approx(1_500_000.0)
    assert parse_liquid_treasury({"currentChainTvls": {"OwnTokens": 100.0}}) is None


def test_valuation_missing_peers_and_zero_fees():
    # Ngành Cho vay có 3 token nhưng MKR market_cap = 0 -> mỗi token còn lại chỉ có 1 peer (< MIN_PEERS=2)
    df = pd.DataFrame(
        [
            {
                "token": "AAVE", "sector": "Cho vay", "address": "0x1",
                "price_market": 80.0, "market_cap": 1_200_000_000.0, "fdv": 1_300_000_000.0,
                "circ_ratio": 0.92, "volume_24h": 150_000_000.0, "liquidity_usd": 4_000_000.0,
                "tvl": 10_000_000_000.0, "fees_annual": 500_000_000.0, "treasury_usd": 50_000_000.0,
            },
            {
                "token": "COMP", "sector": "Cho vay", "address": "0x2",
                "price_market": 12.0, "market_cap": 120_000_000.0, "fdv": 120_000_000.0,
                "circ_ratio": 1.0, "volume_24h": 20_000_000.0, "liquidity_usd": 5_000_000.0,
                "tvl": 1_000_000_000.0, "fees_annual": 0.0, "treasury_usd": 10_000_000.0,
            },
            {
                "token": "MKR", "sector": "Cho vay", "address": "0x3",
                "price_market": 1000.0, "market_cap": 0.0, "fdv": 80_000_000.0,
                "circ_ratio": None, "volume_24h": 50_000.0, "liquidity_usd": 2_000_000.0,
                "tvl": 3_000_000_000.0, "fees_annual": 300_000_000.0, "treasury_usd": None,
            },
        ]
    )
    res = valuate(df)
    assert (res["verdict"] == "Không đủ dữ liệu").all()
    assert res.loc[res["token"] == "AAVE", "treasury_flag"].iloc[0] == "Treasury thấp"
    assert res.loc[res["token"] == "MKR", "risk_flag"].iloc[0] == "thiếu dữ liệu"


def test_evaluate_and_charts_outputs(tmp_path):
    results_csv = tmp_path / "results.csv"
    eval_csv = tmp_path / "eval_summary.csv"
    fig_dir = tmp_path / "figures"

    pd.DataFrame(
        [
            {
                "token": "UNI", "sector": "DEX", "address": "0x1",
                "price_market": 4.0, "market_cap": 2_400e6, "fdv": 3_400e6,
                "circ_ratio": 0.7, "volume_24h": 300e6, "liquidity_usd": 30e6,
                "tvl": 2_600e6, "fees_annual": 900e6, "treasury_flag": "Treasury thấp",
                "model_comparable": 2.0, "model_pf": 5.0, "price_fair": 3.5,
                "deviation": -0.125, "verdict": "Hợp lý", "risk_flag": "OK",
            },
            {
                "token": "CRV", "sector": "DEX", "address": "0x2",
                "price_market": 0.2, "market_cap": 200e6, "fdv": 300e6,
                "circ_ratio": 0.66, "volume_24h": 30e6, "liquidity_usd": 4e6,
                "tvl": 900e6, "fees_annual": 50e6, "treasury_flag": "Treasury thấp",
                "model_comparable": 0.3, "model_pf": 0.1, "price_fair": 0.2,
                "deviation": 0.0, "verdict": "Hợp lý", "risk_flag": "OK",
            },
        ]
    ).to_csv(results_csv, index=False)

    err = compute_error_metrics(pd.Series([4.0, 0.2]), pd.Series([3.5, 0.2]))
    assert err["MAE"] == pytest.approx(0.25)
    assert err["MAPE_%"] == pytest.approx(6.25)

    summary = evaluate_results(results_path=results_csv, out_path=eval_csv)
    assert eval_csv.exists()
    assert len(summary) >= 3

    figs = generate_charts(results_path=results_csv, fig_dir=fig_dir)
    assert len(figs) == 3
    assert all(p.exists() for p in figs)


def test_update_treasury_mock(tmp_path):
    tokens_csv = tmp_path / "tokens.csv"
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    pd.DataFrame(
        [
            {"symbol": "BAL", "sector": "DEX", "gecko_id": "balancer", "llama_slug": "balancer", "address": "0x1", "treasury_usd": None}
        ]
    ).to_csv(tokens_csv, index=False)
    out = update_treasury_data(tokens_path=tokens_csv, raw_dir=raw_dir, use_mock=True)
    assert out.iloc[0]["treasury_usd"] == pytest.approx(9_347_956.0)


def test_update_treasury_keeps_old_value_when_api_fails(tmp_path, monkeypatch):
    import treasury

    tokens_csv = tmp_path / "tokens.csv"
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    pd.DataFrame(
        [
            {"symbol": "BAL", "sector": "DEX", "gecko_id": "balancer", "llama_slug": "balancer", "address": "0x1", "treasury_usd": 9_347_955.64},
            {"symbol": "MKR", "sector": "Cho vay", "gecko_id": "maker", "llama_slug": "makerdao", "address": "0x2", "treasury_usd": None},
        ]
    ).to_csv(tokens_csv, index=False)
    monkeypatch.setattr(treasury, "fetch_treasury_usd", lambda slug: None)  # giả lập API lỗi

    out = treasury.update_treasury_data(tokens_path=tokens_csv, raw_dir=raw_dir, use_mock=False)
    assert out.loc[out["symbol"] == "BAL", "treasury_usd"].iloc[0] == pytest.approx(9_347_955.64)
    assert pd.isna(out.loc[out["symbol"] == "MKR", "treasury_usd"].iloc[0])
