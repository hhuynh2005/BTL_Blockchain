"""
Thu thập dữ liệu thị trường và on-chain theo thiết kế Chương 3 (Huỳnh phụ trách).

Nguồn dữ liệu:
  - CoinGecko     : giá, vốn hóa, FDV, khối lượng 24 giờ (/api/v3/coins/markets)
  - DefiLlama     : TVL (/tvl/{slug}), phí giao thức năm (/summary/fees/{slug})
  - GeckoTerminal : thanh khoản pool lớn nhất trên Ethereum (/networks/eth/tokens/{address}/pools)

Chạy:
  python collect.py          # Thu thập từ API thật, lưu data/raw/snapshot_YYYY-MM-DD.csv
  python collect.py --mock   # Sinh ảnh chụp dữ liệu mẫu phục vụ demo/kiểm thử offline
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import requests

COINGECKO = "https://api.coingecko.com/api/v3"
LLAMA = "https://api.llama.fi"
GECKOTERMINAL = "https://api.geckoterminal.com/api/v2"
ROOT = Path(__file__).resolve().parent
TOKENS_PATH = ROOT / "data" / "tokens.csv"
RAW = ROOT / "data" / "raw"
PAUSE = 2.5  # giây giữa hai lần gọi, tránh rate limit của API miễn phí

# Dữ liệu mẫu tương ứng 7 token trong data/tokens.csv khi chạy offline (--mock)
MOCK_SNAPSHOT: Dict[str, Dict[str, Optional[float]]] = {
    "UNI": {
        "price_market": 8.20, "market_cap": 4_920_000_000.0, "fdv": 8_200_000_000.0,
        "volume_24h": 240_000_000.0, "liquidity_usd": 115_000_000.0,
        "tvl": 4_500_000_000.0, "fees_annual": 780_000_000.0, "treasury_usd": None,
    },
    "CRV": {
        "price_market": 0.55, "market_cap": 687_500_000.0, "fdv": 1_210_000_000.0,
        "volume_24h": 85_000_000.0, "liquidity_usd": 42_000_000.0,
        "tvl": 1_900_000_000.0, "fees_annual": 45_000_000.0, "treasury_usd": None,
    },
    "SUSHI": {
        "price_market": 1.05, "market_cap": 273_000_000.0, "fdv": 290_000_000.0,
        "volume_24h": 42_000_000.0, "liquidity_usd": 18_500_000.0,
        "tvl": 350_000_000.0, "fees_annual": 24_000_000.0, "treasury_usd": None,
    },
    "BAL": {
        "price_market": 2.40, "market_cap": 144_000_000.0, "fdv": 230_000_000.0,
        "volume_24h": 14_000_000.0, "liquidity_usd": 22_000_000.0,
        "tvl": 820_000_000.0, "fees_annual": 18_000_000.0, "treasury_usd": None,
    },
    "AAVE": {
        "price_market": 145.00, "market_cap": 2_175_000_000.0, "fdv": 2_320_000_000.0,
        "volume_24h": 195_000_000.0, "liquidity_usd": 58_000_000.0,
        "tvl": 12_500_000_000.0, "fees_annual": 340_000_000.0, "treasury_usd": None,
    },
    "COMP": {
        "price_market": 52.00, "market_cap": 442_000_000.0, "fdv": 520_000_000.0,
        "volume_24h": 38_000_000.0, "liquidity_usd": 12_000_000.0,
        "tvl": 2_400_000_000.0, "fees_annual": 42_000_000.0, "treasury_usd": None,
    },
    "MKR": {
        "price_market": 1520.00, "market_cap": 1_368_000_000.0, "fdv": 1_490_000_000.0,
        "volume_24h": 72_000_000.0, "liquidity_usd": 35_000_000.0,
        "tvl": 6_200_000_000.0, "fees_annual": 210_000_000.0, "treasury_usd": None,
    },
}


_last_call = 0.0  # thời điểm (monotonic) của lần gọi API gần nhất


def _throttle() -> None:
    """Bảo đảm hai lần gọi API liên tiếp cách nhau ít nhất PAUSE giây."""
    global _last_call
    wait = PAUSE - (time.monotonic() - _last_call)
    if wait > 0:
        time.sleep(wait)
    _last_call = time.monotonic()


def get_json(url: str, params: Optional[dict] = None, retries: int = 3):
    """Gọi HTTP GET trả về JSON; nghỉ PAUSE giây giữa hai lần gọi, thử lại tối đa `retries` lần khi lỗi."""
    for i in range(retries):
        _throttle()
        try:
            r = requests.get(
                url,
                params=params,
                headers={"User-Agent": "token-valuation-tool/1.0"},
                timeout=30,
            )
            if r.status_code == 200:
                return r.json()
        except (requests.RequestException, ValueError):
            pass
        time.sleep(PAUSE * i)  # lùi thêm khi lỗi liên tiếp (vd. HTTP 429)
    return None


def fetch_markets(ids: List[str]) -> Dict[str, dict]:
    """Giá, vốn hóa, FDV, khối lượng 24h từ CoinGecko."""
    data = get_json(
        f"{COINGECKO}/coins/markets",
        {"vs_currency": "usd", "ids": ",".join(ids)},
    ) or []
    return {m["id"]: m for m in data}


def fetch_tvl(slug: str) -> Optional[float]:
    """Tổng giá trị khóa (TVL, USD) từ DefiLlama."""
    v = get_json(f"{LLAMA}/tvl/{slug}")
    return float(v) if isinstance(v, (int, float)) else None


def fetch_fees_year(slug: str) -> Optional[float]:
    """Phí giao thức trong 12 tháng (DefiLlama); thiếu thì lấy 30 ngày * 12."""
    d = get_json(f"{LLAMA}/summary/fees/{slug}") or {}
    if d.get("total1y"):
        return float(d["total1y"])
    if d.get("total30d"):
        return float(d["total30d"]) * 12
    return None


def fetch_liquidity(address: str) -> Optional[float]:
    """Thanh khoản (USD) của pool lớn nhất chứa token, từ GeckoTerminal."""
    d = get_json(f"{GECKOTERMINAL}/networks/eth/tokens/{address}/pools")
    try:
        return max(float(p["attributes"]["reserve_in_usd"]) for p in d["data"])
    except (TypeError, KeyError, ValueError):
        return None


def collect_snapshot(
    tokens_path: Path = TOKENS_PATH,
    raw_dir: Path = RAW,
    use_mock: bool = False,
) -> Path:
    """Thu thập ảnh chụp dữ liệu theo ngày và lưu vào data/raw/snapshot_YYYY-MM-DD.csv."""
    tokens = pd.read_csv(tokens_path)
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    out_dir = raw_dir / today
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    if use_mock:
        for _, t in tokens.iterrows():
            sym = t["symbol"]
            s = MOCK_SNAPSHOT.get(sym, {})
            cap, fdv = s.get("market_cap"), s.get("fdv")
            treasury = t["treasury_usd"] if pd.notna(t.get("treasury_usd")) else s.get("treasury_usd")
            rows.append(
                {
                    "date": today,
                    "token": sym,
                    "sector": t["sector"],
                    "address": t["address"],
                    "price_market": s.get("price_market"),
                    "market_cap": cap,
                    "fdv": fdv,
                    "circ_ratio": cap / fdv if cap and fdv else None,
                    "volume_24h": s.get("volume_24h"),
                    "liquidity_usd": s.get("liquidity_usd"),
                    "tvl": s.get("tvl"),
                    "fees_annual": s.get("fees_annual"),
                    "treasury_usd": treasury,
                }
            )
    else:
        cache = out_dir / "coingecko.json"  # cache: chạy lại không gọi lại API
        markets = {}
        if cache.exists():
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if cached:
                markets = cached
        if not markets:
            markets = fetch_markets(tokens["gecko_id"].tolist())
            if markets:
                cache.write_text(json.dumps(markets), encoding="utf-8")

        for _, t in tokens.iterrows():
            m = markets.get(t["gecko_id"], {})
            cap, fdv = m.get("market_cap"), m.get("fully_diluted_valuation")
            treasury = t["treasury_usd"] if pd.notna(t.get("treasury_usd")) else None
            rows.append(
                {
                    "date": today,
                    "token": t["symbol"],
                    "sector": t["sector"],
                    "address": t["address"],
                    "price_market": m.get("current_price"),
                    "market_cap": cap,
                    "fdv": fdv,
                    "circ_ratio": cap / fdv if cap and fdv else None,
                    "volume_24h": m.get("total_volume"),
                    "liquidity_usd": fetch_liquidity(t["address"]),
                    "tvl": fetch_tvl(t["llama_slug"]),
                    "fees_annual": fetch_fees_year(t["llama_slug"]),
                    "treasury_usd": treasury,
                }
            )

    df = pd.DataFrame(rows)
    path = raw_dir / f"snapshot_{today}.csv"
    df.to_csv(path, index=False)
    print("Đã lưu", path)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Thu thập dữ liệu thị trường token theo ngày")
    parser.add_argument("--mock", action="store_true", help="Dùng dữ liệu mẫu thay vì gọi API")
    args = parser.parse_args()
    collect_snapshot(use_mock=args.mock)


if __name__ == "__main__":
    main()
