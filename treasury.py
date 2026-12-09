"""
Thu thập giá trị Treasury của từng giao thức từ DefiLlama (Kha phụ trách).

Quy ước xác định Treasury:
  Chỉ tính tài sản thanh khoản nắm giữ (stablecoin, ETH, tài sản lớn khác),
  LOẠI TRỪ token của chính dự án (OwnTokens), staking và pool2 để tránh
  tự định giá vòng lặp và phản ánh đúng nguồn lực dự phòng thực tế.

Chạy:
  python treasury.py          # Lấy từ API DefiLlama (/treasury/{slug}) và cập nhật tokens.csv + snapshot mới nhất
  python treasury.py --mock   # Dùng dữ liệu mẫu phục vụ kiểm thử/demo offline
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, Optional

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
TOKENS_PATH = ROOT / "data" / "tokens.csv"
RAW_DIR = ROOT / "data" / "raw"
LLAMA_TREASURY_URL = "https://api.llama.fi/treasury/{slug}"

MOCK_TREASURY_USD: Dict[str, Optional[float]] = {
    "UNI": 1_483.0,
    "CRV": 1_447_030.0,
    "SUSHI": 14_567.0,
    "BAL": 9_347_956.0,
    "AAVE": 53_541_775.0,
    "COMP": 12_372_139.0,
    "MKR": None,
}


def parse_liquid_treasury(payload: dict) -> Optional[float]:
    """
    Tính tổng giá trị Treasury thanh khoản (USD) từ JSON phản hồi của DefiLlama,
    loại trừ các mục OwnTokens, staking, pool2 và khóa tổng hợp có dấu '-'.
    """
    chain_tvls = payload.get("currentChainTvls")
    if not isinstance(chain_tvls, dict) or not chain_tvls:
        return None
    total = 0.0
    found = False
    for key, val in chain_tvls.items():
        if key in ("OwnTokens", "staking", "pool2") or "-" in key:
            continue
        if isinstance(val, (int, float)) and val >= 0:
            total += float(val)
            found = True
    return total if found else None


def fetch_treasury_usd(slug: str, timeout: int = 20) -> Optional[float]:
    """Gọi API /treasury/{slug} của DefiLlama và trả về Treasury thanh khoản (USD)."""
    try:
        resp = requests.get(
            LLAMA_TREASURY_URL.format(slug=slug),
            headers={"User-Agent": "token-valuation-tool/1.0"},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        return parse_liquid_treasury(resp.json())
    except requests.RequestException:
        return None


def update_treasury_data(
    tokens_path: Path = TOKENS_PATH,
    raw_dir: Path = RAW_DIR,
    use_mock: bool = False,
) -> pd.DataFrame:
    """Cập nhật cột treasury_usd vào data/tokens.csv và file snapshot mới nhất (nếu có)."""
    tokens_df = pd.read_csv(tokens_path)
    if "treasury_usd" not in tokens_df:
        tokens_df["treasury_usd"] = None
    treasury_map: Dict[str, Optional[float]] = {}

    for _, row in tokens_df.iterrows():
        sym = row["symbol"]
        if use_mock:
            val = MOCK_TREASURY_USD.get(sym)
        else:
            val = fetch_treasury_usd(str(row["llama_slug"]))
        if val is None and not use_mock:
            # API lỗi hoặc không có dữ liệu: giữ giá trị cũ thay vì xóa trắng
            old = row["treasury_usd"]
            val = float(old) if pd.notna(old) else None
            print(f"[treasury] {sym}: không lấy được từ API, giữ giá trị cũ ({val})")
        treasury_map[sym] = round(val, 2) if val is not None else None

    tokens_df["treasury_usd"] = tokens_df["symbol"].map(treasury_map)
    tokens_df.to_csv(tokens_path, index=False)
    print(f"[treasury] Đã cập nhật treasury_usd vào {tokens_path}")

    snapshots = sorted(raw_dir.glob("snapshot_*.csv"))
    if snapshots:
        latest_snap = snapshots[-1]
        snap_df = pd.read_csv(latest_snap)
        snap_df["treasury_usd"] = snap_df["token"].map(treasury_map)
        snap_df.to_csv(latest_snap, index=False)
        print(f"[treasury] Đã đồng bộ treasury_usd vào {latest_snap}")

    print(tokens_df[["symbol", "sector", "treasury_usd"]].to_string(index=False))
    return tokens_df


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Thu thập Treasury thanh khoản từ DefiLlama")
    parser.add_argument("--mock", action="store_true", help="Dùng số liệu mẫu thay vì gọi API")
    args = parser.parse_args()
    update_treasury_data(use_mock=args.mock)
