"""
Tính giá trị hợp lý của token bằng hai mô hình đơn giản (Huỳnh phụ trách):
  1. So sánh ngành MC/TVL  : P_mctvl = (trung vị MC/TVL ngành * TVL) / Circulating Supply
  2. Tỷ số NVT theo ngành  : P_nvt   = (trung vị NVT ngành * Volume 24h) / Circulating Supply
  3. Tổng hợp có trọng số : P_fair  = 0.6 * P_mctvl + 0.4 * P_nvt

Chạy:
    python valuation.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "market_data.csv"
RESULTS_PATH = ROOT / "data" / "results.csv"

SIGNAL_THRESHOLD_PCT = 10.0
W_MCTVL = 0.6
W_NVT = 0.4


def _sector_benchmark(series: pd.Series, sectors: pd.Series) -> pd.Series:
    """Tính trung vị theo ngành; nếu ngành chỉ có 1 token hoặc thiếu dữ liệu thì dùng trung vị toàn cục."""
    valid = series.replace([np.inf, -np.inf], np.nan)
    global_med = float(valid.dropna().median()) if valid.dropna().any() else 1.0

    sector_meds = {}
    for sec, idx in sectors.groupby(sectors).groups.items():
        vals = valid.loc[idx].dropna()
        sector_meds[sec] = float(vals.median()) if len(vals) >= 2 else global_med

    return sectors.map(sector_meds).fillna(global_med)


def classify_signal(diff_pct: float, threshold: float = SIGNAL_THRESHOLD_PCT) -> str:
    """Phân loại định giá dựa trên % chênh lệch giữa giá hợp lý và giá thị trường."""
    if pd.isna(diff_pct):
        return "N/A"
    if diff_pct > threshold:
        return "Undervalued"
    if diff_pct < -threshold:
        return "Overvalued"
    return "Fair"


def run_valuation(
    data_path: Path = DATA_PATH,
    out_path: Path = RESULTS_PATH,
    w_mctvl: float = W_MCTVL,
    w_nvt: float = W_NVT,
) -> pd.DataFrame:
    """Đọc dữ liệu thị trường, tính giá hợp lý cho từng token và lưu ra results.csv."""
    if not data_path.exists():
        raise FileNotFoundError(f"Chưa có {data_path}. Hãy chạy 'python collect.py' trước.")

    df = pd.read_csv(data_path)
    supply = pd.to_numeric(df["circulating_supply"], errors="coerce").where(lambda s: s > 0)
    mcap = pd.to_numeric(df["market_cap"], errors="coerce").where(lambda s: s > 0)
    tvl = pd.to_numeric(df["tvl"], errors="coerce").where(lambda s: s > 0)
    vol = pd.to_numeric(df["volume_24h"], errors="coerce").where(lambda s: s > 0)
    price = pd.to_numeric(df["price_usd"], errors="coerce").where(lambda s: s > 0)

    # 1. Mô hình so sánh MC/TVL
    mc_tvl = mcap / tvl
    bench_mctvl = _sector_benchmark(mc_tvl, df["sector"])
    fair_mctvl = (bench_mctvl * tvl) / supply

    # 2. Mô hình NVT (Market Cap / Volume 24h)
    nvt = mcap / vol
    bench_nvt = _sector_benchmark(nvt, df["sector"])
    fair_nvt = (bench_nvt * vol) / supply

    # 3. Kết hợp có trọng số cố định (chuẩn hóa nếu một mô hình bị NaN)
    w1 = np.where(fair_mctvl.notna(), w_mctvl, 0.0)
    w2 = np.where(fair_nvt.notna(), w_nvt, 0.0)
    w_sum = w1 + w2
    fair_price = (fair_mctvl.fillna(0.0) * w1 + fair_nvt.fillna(0.0) * w2) / np.where(w_sum > 0, w_sum, np.nan)

    diff_pct = (fair_price - price) / price * 100.0

    out = pd.DataFrame(
        {
            "date": df["date"],
            "symbol": df["symbol"],
            "name": df["name"],
            "sector": df["sector"],
            "price_usd": price.round(4),
            "mc_tvl": mc_tvl.round(4),
            "benchmark_mc_tvl": bench_mctvl.round(4),
            "fair_price_mctvl": fair_mctvl.round(4),
            "nvt": nvt.round(4),
            "benchmark_nvt": bench_nvt.round(4),
            "fair_price_nvt": fair_nvt.round(4),
            "fair_price": fair_price.round(4),
            "diff_pct": diff_pct.round(2),
            "signal": [classify_signal(x) for x in diff_pct],
            "sepolia_address": df["sepolia_address"],
            "source": df.get("source", "sample"),
        }
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(out_path, index=False)

    valid = out.dropna(subset=["price_usd", "fair_price"])
    mae = float(np.mean(np.abs(valid["fair_price"] - valid["price_usd"]))) if not valid.empty else float("nan")
    mape = float(np.mean(np.abs((valid["price_usd"] - valid["fair_price"]) / valid["price_usd"])) * 100) if not valid.empty else float("nan")

    print(out[["symbol", "sector", "price_usd", "fair_price", "diff_pct", "signal"]].to_string(index=False))
    print(f"\n[valuation] MAE = ${mae:,.4f} | MAPE = {mape:.2f}% | Đã lưu -> {out_path}")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tính giá trị hợp lý cho các token")
    parser.add_argument("--data", type=Path, default=DATA_PATH)
    parser.add_argument("--out", type=Path, default=RESULTS_PATH)
    args = parser.parse_args()
    run_valuation(data_path=args.data, out_path=args.out)
