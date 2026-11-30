"""
Thu thập dữ liệu thị trường từ CoinGecko và DefiLlama (Huỳnh phụ trách).

Chạy:
    python collect.py          # Lấy dữ liệu thật từ API (tự fallback dữ liệu mẫu nếu offline)
    python collect.py --mock   # Dùng dữ liệu mẫu để chạy offline/demo nhanh
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
TOKENS_PATH = ROOT / "data" / "tokens.csv"
OUT_PATH = ROOT / "data" / "market_data.csv"

COINGECKO_MARKETS_URL = "https://api.coingecko.com/api/v3/coins/markets"
DEFILLAMA_TVL_URL = "https://api.llama.fi/tvl/{slug}"

# Dữ liệu mẫu dùng khi không có mạng hoặc API bị giới hạn tốc độ
SAMPLE_SNAPSHOT: Dict[str, Dict[str, float]] = {
    "UNI": {"price_usd": 8.20, "market_cap": 4_920_000_000, "volume_24h": 240_000_000, "circulating_supply": 600_000_000, "tvl": 4_500_000_000},
    "CRV": {"price_usd": 0.55, "market_cap": 687_500_000, "volume_24h": 85_000_000, "circulating_supply": 1_250_000_000, "tvl": 1_900_000_000},
    "SUSHI": {"price_usd": 1.05, "market_cap": 273_000_000, "volume_24h": 42_000_000, "circulating_supply": 260_000_000, "tvl": 350_000_000},
    "AAVE": {"price_usd": 145.00, "market_cap": 2_175_000_000, "volume_24h": 195_000_000, "circulating_supply": 15_000_000, "tvl": 12_500_000_000},
    "COMP": {"price_usd": 52.00, "market_cap": 442_000_000, "volume_24h": 38_000_000, "circulating_supply": 8_500_000, "tvl": 2_400_000_000},
    "MKR": {"price_usd": 1520.00, "market_cap": 1_368_000_000, "volume_24h": 72_000_000, "circulating_supply": 900_000, "tvl": 6_200_000_000},
    "LDO": {"price_usd": 1.85, "market_cap": 1_655_750_000, "volume_24h": 95_000_000, "circulating_supply": 895_000_000, "tvl": 26_000_000_000},
    "SNX": {"price_usd": 2.10, "market_cap": 693_000_000, "volume_24h": 51_000_000, "circulating_supply": 330_000_000, "tvl": 580_000_000},
}


def fetch_coingecko_markets(ids: List[str], timeout: int = 15) -> Dict[str, dict]:
    """Lấy giá, vốn hóa, volume 24h và cung lưu hành từ CoinGecko trong một lần gọi."""
    resp = requests.get(
        COINGECKO_MARKETS_URL,
        params={"vs_currency": "usd", "ids": ",".join(ids), "per_page": len(ids), "page": 1},
        timeout=timeout,
    )
    resp.raise_for_status()
    return {item["id"]: item for item in resp.json()}


def fetch_defillama_tvl(slug: str, timeout: int = 15) -> float:
    """Lấy tổng giá trị khóa (TVL, USD) của giao thức từ DefiLlama."""
    resp = requests.get(DEFILLAMA_TVL_URL.format(slug=slug), timeout=timeout)
    resp.raise_for_status()
    return float(resp.json())


def collect_market_data(
    tokens_path: Path = TOKENS_PATH,
    out_path: Path = OUT_PATH,
    use_mock: bool = False,
) -> pd.DataFrame:
    """Thu thập dữ liệu thị trường cho toàn bộ token trong tokens.csv và lưu ra CSV."""
    tokens_df = pd.read_csv(tokens_path)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    cg_data: Dict[str, dict] = {}
    if not use_mock:
        try:
            cg_data = fetch_coingecko_markets(tokens_df["coingecko_id"].tolist())
        except Exception as exc:
            print(f"[collect] Không gọi được CoinGecko ({exc}), chuyển sang dữ liệu mẫu.")
            use_mock = True

    rows = []
    for _, tok in tokens_df.iterrows():
        sym = tok["symbol"]
        sample = SAMPLE_SNAPSHOT.get(sym, {})

        if not use_mock and tok["coingecko_id"] in cg_data:
            item = cg_data[tok["coingecko_id"]]
            price = float(item.get("current_price") or 0.0)
            mcap = float(item.get("market_cap") or 0.0)
            vol = float(item.get("total_volume") or 0.0)
            supply = float(item.get("circulating_supply") or 0.0)
            source = "live"
            try:
                tvl = fetch_defillama_tvl(tok["defillama_slug"])
            except Exception:
                tvl = float(sample.get("tvl", 0.0))
                source = "partial_live"
        else:
            price = float(sample.get("price_usd", 1.0))
            mcap = float(sample.get("market_cap", 0.0))
            vol = float(sample.get("volume_24h", 0.0))
            supply = float(sample.get("circulating_supply", 1.0))
            tvl = float(sample.get("tvl", 0.0))
            source = "sample"

        rows.append(
            {
                "date": today,
                "symbol": sym,
                "name": tok["name"],
                "sector": tok["sector"],
                "price_usd": price,
                "market_cap": mcap,
                "volume_24h": vol,
                "circulating_supply": supply,
                "tvl": tvl,
                "sepolia_address": tok["sepolia_address"],
                "source": source,
            }
        )

    out_df = pd.DataFrame(rows)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(out_path, index=False)
    print(f"[collect] Đã lưu {len(out_df)} token vào {out_path} (source={out_df['source'].iloc[0]})")
    return out_df


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Thu thập dữ liệu thị trường token")
    parser.add_argument("--mock", action="store_true", help="Dùng dữ liệu mẫu thay vì gọi API")
    args = parser.parse_args()
    collect_market_data(use_mock=args.mock)
