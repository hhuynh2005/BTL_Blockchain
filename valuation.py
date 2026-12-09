"""
Tính giá trị hợp lý, kết luận định giá và cờ cảnh báo theo thiết kế Mục 4.2 (Huỳnh phụ trách):
  1. So sánh MC/TVL : P(MC/TVL) = P_market * median_peer(MC/TVL) * TVL / MarketCap
  2. Tỷ số P/F      : P(P/F)    = P_market * median_peer(MC/Fees) * Fees / MarketCap
  3. Giá hợp lý     : trung bình cộng các mô hình tính được; lệch > ±20% -> Định giá thấp/cao
  4. Cảnh báo       : treasury_flag (< 0.8) và risk_flag (khối lượng, thanh khoản, cung lưu hành)

Chạy:
  python valuation.py
  python valuation.py data/raw/snapshot_2026-12-08.csv
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
RESULTS_PATH = ROOT / "results.csv"

THRESHOLD = 0.20  # lệch quá 20% so với giá thị trường thì kết luận cao/thấp
MIN_PEERS = 2     # số token tối thiểu còn lại trong ngành để lấy trung vị
COLUMNS = [
    "token", "sector", "address", "price_market", "market_cap", "fdv",
    "circ_ratio", "volume_24h", "liquidity_usd", "tvl", "fees_annual",
    "treasury_flag", "model_comparable", "model_pf", "price_fair",
    "deviation", "verdict", "risk_flag",
]


def peer_median(df: pd.DataFrame, col: str) -> pd.Series:
    """Trung vị của col trong cùng ngành, bỏ chính token đang định giá."""
    out = pd.Series(np.nan, index=df.index, dtype=float)
    for i, row in df.iterrows():
        peers = df[(df["sector"] == row["sector"]) & (df.index != i)][col].dropna()
        if len(peers) >= MIN_PEERS:
            out[i] = float(peers.median())
    return out


def risk_flag(r: pd.Series) -> str:
    """Gắn cờ rủi ro thanh khoản, khối lượng giao dịch và áp lực pha loãng cung."""
    needed = ["volume_24h", "liquidity_usd", "circ_ratio", "market_cap"]
    if r[needed].isna().any() or float(r["market_cap"]) <= 0:
        return "thiếu dữ liệu"
    why = []
    vol = float(r["volume_24h"]) / float(r["market_cap"])
    if vol < 0.005 or vol > 1.0:
        why.append("khối lượng bất thường")
    if float(r["liquidity_usd"]) / float(r["market_cap"]) < 0.01:
        why.append("thanh khoản thấp")
    if float(r["circ_ratio"]) < 0.3:
        why.append("cung lưu hành thấp")
    return "; ".join(why) if why else "OK"


def valuate(df: pd.DataFrame) -> pd.DataFrame:
    """Tính giá hợp lý theo MC/TVL và P/F, kết luận định giá và các cờ cảnh báo."""
    d = df.copy()
    if "treasury_usd" not in d:
        d["treasury_usd"] = np.nan

    numeric_cols = [
        "price_market", "market_cap", "fdv", "circ_ratio",
        "volume_24h", "liquidity_usd", "tvl", "fees_annual", "treasury_usd",
    ]
    for c in numeric_cols:
        if c in d.columns:
            d[c] = pd.to_numeric(d[c], errors="coerce")

    mcap = d["market_cap"].where(d["market_cap"] > 0)
    tvl = d["tvl"].where(d["tvl"] > 0)
    fees = d["fees_annual"].where(d["fees_annual"] > 0)  # phí <= 0: bỏ qua P/F
    price = d["price_market"].where(d["price_market"] > 0)

    d["mc_tvl"] = mcap / tvl
    d["mc_fees"] = mcap / fees

    # giá hợp lý = giá thị trường * (vốn hóa hợp lý / vốn hóa hiện tại)
    d["model_comparable"] = price * peer_median(d, "mc_tvl") * tvl / mcap
    d["model_pf"] = price * peer_median(d, "mc_fees") * fees / mcap
    d["price_fair"] = d[["model_comparable", "model_pf"]].mean(axis=1)  # bỏ qua NaN
    d["deviation"] = d["price_fair"] / price - 1

    d["verdict"] = np.select(
        [d["deviation"].isna(), d["deviation"] > THRESHOLD, d["deviation"] < -THRESHOLD],
        ["Không đủ dữ liệu", "Định giá thấp", "Định giá cao"],
        default="Hợp lý",
    )

    ratio = d["treasury_usd"] / mcap
    d["treasury_flag"] = np.where(
        ratio.isna(),
        "",
        np.where(ratio < 0.8, "Treasury thấp", "OK"),
    )
    d["risk_flag"] = d.apply(risk_flag, axis=1)
    return d[COLUMNS]


def run_valuation(
    snapshot_path: Optional[Path] = None,
    out_path: Path = RESULTS_PATH,
) -> pd.DataFrame:
    """Đọc ảnh chụp mới nhất (hoặc file chỉ định), định giá và xuất results.csv."""
    if snapshot_path is None:
        snapshots = sorted(RAW_DIR.glob("snapshot_*.csv"))
        if not snapshots:
            raise FileNotFoundError(
                f"Chưa có tệp snapshot_*.csv trong {RAW_DIR}. Hãy chạy 'python collect.py' trước."
            )
        snapshot_path = snapshots[-1]

    result = valuate(pd.read_csv(snapshot_path))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(out_path, index=False)

    valid = result.dropna(subset=["price_market", "price_fair"])
    if not valid.empty:
        mae = float(np.mean(np.abs(valid["price_fair"] - valid["price_market"])))
        mape = float(
            np.mean(np.abs((valid["price_market"] - valid["price_fair"]) / valid["price_market"])) * 100
        )
    else:
        mae, mape = float("nan"), float("nan")

    print(result[["token", "price_market", "price_fair", "deviation", "verdict", "risk_flag"]].to_string(index=False))
    print(f"\n[valuation] MAE = ${mae:,.4f} | MAPE = {mape:.2f}% | Đã lưu -> {out_path}")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Định giá token từ ảnh chụp dữ liệu thị trường")
    parser.add_argument("snapshot", nargs="?", type=Path, default=None, help="Đường dẫn file snapshot_*.csv")
    parser.add_argument("--out", type=Path, default=RESULTS_PATH, help="Đường dẫn file kết quả results.csv")
    args = parser.parse_args()
    run_valuation(snapshot_path=args.snapshot, out_path=args.out)
