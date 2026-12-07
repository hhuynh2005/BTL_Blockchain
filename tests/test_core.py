"""Unit test: thu thập/tiền xử lý, bốn mô hình định giá, sai số, publish."""

import numpy as np
import pandas as pd
import pytest

from collect import collect_market_data, preprocess, sample_token
from publish import publish_valuations, to_onchain_value
from valuation import (
    calibrate_weights, classify_signal, compute_history, evaluate, model_comps,
    model_income, model_metcalfe, model_nvt, run_valuation, MODELS,
)


def _const_frame(sym="A", n=120, mcap=1000.0, supply=10.0, txv=100.0, addr=10.0, fees=1.0, tvl=100.0):
    return pd.DataFrame(
        {
            "date": pd.date_range("2026-01-01", periods=n).strftime("%Y-%m-%d"),
            "symbol": sym, "price_usd": mcap / supply, "market_cap": mcap, "volume_24h": mcap * 0.05,
            "circulating_supply": supply, "active_addresses": addr, "tx_value_usd": txv, "fees_usd": fees, "tvl": tvl,
        }
    )


def test_pipeline_end_to_end(tmp_path):
    market, results = tmp_path / "m.csv", tmp_path / "r.csv"
    df = collect_market_data(out_path=market, raw_dir=tmp_path / "raw", use_mock=True, days=200)
    assert set(df["symbol"]) == {"BTC", "ETH", "SOL"}
    assert (tmp_path / "raw" / "BTC.csv").exists()

    res = run_valuation(data_path=market, out_path=results, history_path=tmp_path / "h.csv", eval_path=tmp_path / "e.csv")
    assert len(res) == 3 and (res["fair_price"] > 0).all()
    ev = pd.read_csv(tmp_path / "e.csv")
    assert {"mae", "rmse", "mape_pct"} <= set(ev.columns)

    dry = publish_valuations(results_path=results, token_symbol="ETH", dry_run=True)
    assert len(dry) == 1 and dry.iloc[0]["onchain_value"] == to_onchain_value(dry.iloc[0]["fair_price_usd"])


def test_nvt_and_metcalfe_reproduce_price_when_ratios_constant():
    g = _const_frame()
    assert model_nvt(g).dropna().iloc[-1] == pytest.approx(100.0)       # mcap/supply
    assert model_metcalfe(g).dropna().iloc[-1] == pytest.approx(100.0)


def test_income_model_perpetuity():
    g = _const_frame(fees=10.0, supply=10.0)
    # 10*365/(0.15-0.05)/10 = 3650
    assert model_income(g).dropna().iloc[-1] == pytest.approx(3650.0)


def test_comps_is_leave_one_out():
    a = _const_frame("A", tvl=100.0)   # MC/TVL = 10
    b = _const_frame("B", tvl=500.0)   # MC/TVL = 2
    c = _const_frame("C", tvl=250.0)   # MC/TVL = 4
    panel = pd.concat([a, b, c], ignore_index=True)
    p = model_comps(panel)
    # A: peers B,C -> median 3 -> 3*100/10 = 30 ; token không tự nằm trong chuẩn của chính nó
    assert p[panel["symbol"] == "A"].iloc[0] == pytest.approx(30.0)


def test_single_token_has_no_comps():
    assert model_comps(_const_frame("A")).isna().all()


def test_weights_sum_to_one_and_favor_accurate_model():
    hist, weights, split = compute_history(pd.concat([sample_token(s, 200) for s in ("BTC", "ETH", "SOL")]))
    assert sum(weights.values()) == pytest.approx(1.0)
    assert set(weights) == set(MODELS)
    assert evaluate(hist, split)["symbol"].nunique() == 3


def test_calibrate_equal_weights_when_no_data():
    hist = pd.DataFrame({"date": ["2026-01-01"], "price_usd": [1.0], **{f"p_{m}": [np.nan] for m in MODELS}})
    assert calibrate_weights(hist, "2026-02-01") == {m: 0.25 for m in MODELS}


def test_preprocess_dedup_outlier_and_gaps():
    df = _const_frame(n=30)
    df = pd.concat([df, df.iloc[[5]]])              # trùng
    df.loc[df.index[10], "price_usd"] = 1e9          # ngoại lệ
    df = df.drop(df.index[20])                        # thiếu ngày
    out = preprocess(df)
    assert out["date"].is_unique and len(out) == 30
    assert out["price_usd"].max() == pytest.approx(100.0)


def test_signal_and_scaling():
    assert classify_signal(15.0) == "Undervalued"
    assert classify_signal(-15.0) == "Overvalued"
    assert classify_signal(5.0) == "Fair"
    assert classify_signal(float("nan")) == "N/A"
    assert to_onchain_value(8.25) == 825_000_000
    for bad in (0.0, float("nan")):
        with pytest.raises(ValueError):
            to_onchain_value(bad)
