"""Unit test kiểm thử toàn bộ flow theo báo cáo: collect -> valuation -> publish."""

import pandas as pd
import pytest

from collect import collect_snapshot
from publish import publish_valuations, to_onchain_value
from valuation import COLUMNS, risk_flag, valuate


def test_collect_valuation_publish_pipeline(tmp_path):
    raw_dir = tmp_path / "raw"
    results_csv = tmp_path / "results.csv"

    snap_path = collect_snapshot(raw_dir=raw_dir, use_mock=True)
    assert snap_path.exists()

    snap_df = pd.read_csv(snap_path)
    assert len(snap_df) == 7
    assert {
        "date", "token", "sector", "address", "price_market", "market_cap",
        "fdv", "circ_ratio", "volume_24h", "liquidity_usd", "tvl",
        "fees_annual", "treasury_usd",
    } <= set(snap_df.columns)

    res = valuate(snap_df)
    assert list(res.columns) == COLUMNS
    assert len(res) == 7
    assert (res["price_fair"] > 0).all()
    assert set(res["verdict"]) <= {"Định giá thấp", "Hợp lý", "Định giá cao", "Không đủ dữ liệu"}
    res.to_csv(results_csv, index=False)

    dry = publish_valuations(results_path=results_csv, token_symbol="UNI", dry_run=True)
    assert len(dry) == 1
    assert dry.iloc[0]["token"] == "UNI"
    assert dry.iloc[0]["onchain_value"] == to_onchain_value(dry.iloc[0]["price_fair"])


def test_tkx_example_from_report_section_4_2_5():
    """Kiểm chứng đúng ví dụ số token TKX trong Bảng 4.4 của báo cáo."""
    # 3 token so sánh cùng ngành DEX:
    # MC/TVL = 0.9, 1.2, 1.6 -> trung vị = 1.2
    # P/F    = 18, 22, 30    -> trung vị = 22
    df = pd.DataFrame(
        [
            {
                "token": "P1", "sector": "DEX", "address": "0x1",
                "price_market": 1.0, "market_cap": 90_000_000.0, "fdv": 100_000_000.0,
                "circ_ratio": 0.9, "volume_24h": 5_000_000.0, "liquidity_usd": 5_000_000.0,
                "tvl": 100_000_000.0, "fees_annual": 5_000_000.0, "treasury_usd": None,
            },
            {
                "token": "P2", "sector": "DEX", "address": "0x2",
                "price_market": 1.0, "market_cap": 120_000_000.0, "fdv": 150_000_000.0,
                "circ_ratio": 0.8, "volume_24h": 6_000_000.0, "liquidity_usd": 6_000_000.0,
                "tvl": 100_000_000.0, "fees_annual": 120_000_000.0 / 22.0, "treasury_usd": None,
            },
            {
                "token": "P3", "sector": "DEX", "address": "0x3",
                "price_market": 1.0, "market_cap": 160_000_000.0, "fdv": 200_000_000.0,
                "circ_ratio": 0.8, "volume_24h": 8_000_000.0, "liquidity_usd": 8_000_000.0,
                "tvl": 100_000_000.0, "fees_annual": 160_000_000.0 / 30.0, "treasury_usd": None,
            },
            {
                "token": "TKX", "sector": "DEX", "address": "0x4",
                "price_market": 0.50, "market_cap": 50_000_000.0, "fdv": 50_000_000.0 / 0.45,
                "circ_ratio": 0.45, "volume_24h": 4_000_000.0, "liquidity_usd": 6_000_000.0,
                "tvl": 45_000_000.0, "fees_annual": 3_200_000.0, "treasury_usd": 30_000_000.0,
            },
        ]
    )

    res = valuate(df)
    tkx = res[res["token"] == "TKX"].iloc[0]

    assert tkx["model_comparable"] == pytest.approx(0.540, abs=1e-4)
    assert tkx["model_pf"] == pytest.approx(0.704, abs=1e-4)
    assert tkx["price_fair"] == pytest.approx(0.622, abs=1e-4)
    assert tkx["deviation"] == pytest.approx(0.244, abs=1e-4)
    assert tkx["verdict"] == "Định giá thấp"
    assert tkx["treasury_flag"] == "Treasury thấp"
    assert tkx["risk_flag"] == "OK"


def test_risk_flags_and_missing_fees():
    # Trường hợp thiếu dữ liệu và phí <= 0 -> bỏ qua P/F, dùng MC/TVL
    r_missing = pd.Series({"volume_24h": None, "liquidity_usd": 100.0, "circ_ratio": 0.5, "market_cap": 1000.0})
    assert risk_flag(r_missing) == "thiếu dữ liệu"

    r_risky = pd.Series({"volume_24h": 1.0, "liquidity_usd": 5.0, "circ_ratio": 0.2, "market_cap": 1000.0})
    assert risk_flag(r_risky) == "khối lượng bất thường; thanh khoản thấp; cung lưu hành thấp"

    assert to_onchain_value(0.622) == 62_200_000
    with pytest.raises(ValueError):
        to_onchain_value(0.0)


def test_get_json_spacing_and_retries(monkeypatch):
    """Mục 3.3: nghỉ 2,5 giây giữa hai lần gọi API và thử lại tối đa ba lần khi lỗi."""
    import collect

    clock = {"t": 1000.0}
    calls = []
    monkeypatch.setattr(collect.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(collect.time, "sleep", lambda s: clock.__setitem__("t", clock["t"] + s))
    monkeypatch.setattr(collect, "_last_call", 0.0)

    class Resp:
        def __init__(self, code):
            self.status_code = code

        def json(self):
            return {"ok": True}

    def fake_get(url, **kwargs):
        calls.append(clock["t"])
        return Resp(429 if url.endswith("fail") else 200)

    monkeypatch.setattr(collect.requests, "get", fake_get)

    assert collect.get_json("https://x/ok") == {"ok": True}
    assert collect.get_json("https://x/ok") == {"ok": True}
    assert collect.get_json("https://x/fail") is None
    assert len(calls) == 2 + 3  # 2 lần thành công + 3 lần thử khi lỗi
    gaps = [b - a for a, b in zip(calls, calls[1:])]
    assert min(gaps) >= collect.PAUSE
