"""
Thu thập và tiền xử lý dữ liệu thị trường theo ngày (Huỳnh phụ trách) - Chương 3 báo cáo.

Nguồn (mục 3.1-3.2):
  - CoinGecko  : giá, vốn hóa, volume 24h theo ngày
  - Coin Metrics Community API : địa chỉ hoạt động, giá trị giao dịch on-chain, phí giao dịch
  - DefiLlama  : TVL theo chuỗi

Chạy:
    python collect.py          # Dữ liệu thật (token nào lỗi API sẽ dùng dữ liệu mẫu, cột source = sample)
    python collect.py --mock   # Dữ liệu mẫu tổng hợp để chạy offline/demo
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent
TOKENS_PATH = ROOT / "data" / "tokens.csv"
OUT_PATH = ROOT / "data" / "market_data.csv"
RAW_DIR = ROOT / "data" / "raw"

COINGECKO_CHART_URL = "https://api.coingecko.com/api/v3/coins/{id}/market_chart"
COINMETRICS_URL = "https://community-api.coinmetrics.io/v4/timeseries/asset-metrics"
DEFILLAMA_CHAIN_TVL_URL = "https://api.llama.fi/v2/historicalChainTvl/{chain}"

COLUMNS = [
    "date", "symbol", "price_usd", "market_cap", "volume_24h", "circulating_supply",
    "active_addresses", "tx_value_usd", "fees_usd", "tvl",
]
NUMERIC = COLUMNS[2:]
RATE_LIMIT_SLEEP = 2.0  # giây chờ giữa các lần gọi API (mục 3.3)

# Tham số để sinh dữ liệu mẫu tổng hợp (KHÔNG phải dữ liệu thị trường thật)
SAMPLE_PARAMS = {
    "BTC": dict(price=90_000, supply=19.8e6, nvt=60, mc_per_addr2=1.5e-3, fee_ratio=3e-4, mc_tvl=250, vol=0.02, turnover=0.025),
    "ETH": dict(price=3_200, supply=120.7e6, nvt=45, mc_per_addr2=3.0e-4, fee_ratio=1.5e-3, mc_tvl=12, vol=0.03, turnover=0.04),
    "SOL": dict(price=150, supply=480e6, nvt=30, mc_per_addr2=6.0e-6, fee_ratio=8e-4, mc_tvl=18, vol=0.045, turnover=0.06),
}


# --------------------------------------------------------------------------- tải dữ liệu thật
def _get_json(url: str, params: Optional[dict] = None, retries: int = 3, timeout: int = 20):
    """GET kèm chờ và thử lại khi bị giới hạn tần suất (HTTP 429)."""
    for attempt in range(retries):
        resp = requests.get(url, params=params, timeout=timeout)
        if resp.status_code == 429:
            time.sleep(RATE_LIMIT_SLEEP * (attempt + 2))
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError(f"Bị giới hạn tần suất khi gọi {url}")


def _to_day(ms: float) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")


def fetch_coingecko_history(cg_id: str, days: int) -> pd.DataFrame:
    js = _get_json(COINGECKO_CHART_URL.format(id=cg_id), {"vs_currency": "usd", "days": days, "interval": "daily"})
    parts = {}
    for key, col in (("prices", "price_usd"), ("market_caps", "market_cap"), ("total_volumes", "volume_24h")):
        parts[col] = pd.Series({_to_day(t): v for t, v in js[key]})
    df = pd.DataFrame(parts)
    df.index.name = "date"
    return df.reset_index()


def fetch_coinmetrics_history(asset: str, days: int) -> pd.DataFrame:
    start = (datetime.now(timezone.utc) - timedelta(days=days + 5)).strftime("%Y-%m-%d")
    js = _get_json(
        COINMETRICS_URL,
        {"assets": asset, "metrics": "AdrActCnt,TxTnsfrValAdjUSD,FeeTotUSD", "frequency": "1d",
         "start_time": start, "page_size": 10000},
    )
    rows = [
        {
            "date": item["time"][:10],
            "active_addresses": item.get("AdrActCnt"),
            "tx_value_usd": item.get("TxTnsfrValAdjUSD"),
            "fees_usd": item.get("FeeTotUSD"),
        }
        for item in js.get("data", [])
    ]
    return pd.DataFrame(rows, columns=["date", "active_addresses", "tx_value_usd", "fees_usd"])


def fetch_defillama_tvl_history(chain: str) -> pd.DataFrame:
    js = _get_json(DEFILLAMA_CHAIN_TVL_URL.format(chain=chain))
    return pd.DataFrame({"date": [_to_day(i["date"] * 1000) for i in js], "tvl": [i["tvl"] for i in js]})


def fetch_live_token(tok: pd.Series, days: int) -> pd.DataFrame:
    cg = fetch_coingecko_history(tok["coingecko_id"], days)
    time.sleep(RATE_LIMIT_SLEEP)
    cm = fetch_coinmetrics_history(tok["coinmetrics_asset"], days)
    time.sleep(RATE_LIMIT_SLEEP)
    tvl = fetch_defillama_tvl_history(tok["defillama_chain"])
    df = cg.merge(cm, on="date", how="left").merge(tvl, on="date", how="left")
    df["symbol"] = tok["symbol"]
    df["circulating_supply"] = df["market_cap"] / df["price_usd"]
    return df[COLUMNS]


# --------------------------------------------------------------------------- dữ liệu mẫu
def sample_token(symbol: str, days: int, end: Optional[datetime] = None) -> pd.DataFrame:
    """Sinh chuỗi ngày tổng hợp (seed cố định) để demo offline. Không phải dữ liệu thật."""
    p = SAMPLE_PARAMS[symbol]
    rng = np.random.default_rng(sum(map(ord, symbol)))
    end = end or datetime.now(timezone.utc)
    dates = pd.date_range(end=pd.Timestamp(end).normalize().tz_localize(None), periods=days, freq="D")
    price = p["price"] * np.exp(np.cumsum(rng.normal(0, p["vol"], days)))
    price = price * p["price"] / price[-1]
    mcap = price * p["supply"]
    noise = lambda s: np.exp(rng.normal(0, s, days))
    # Địa chỉ hoạt động ~ sqrt(vốn hóa / hệ số Metcalfe), cộng nhiễu
    addr = np.sqrt(mcap / p["mc_per_addr2"]) * noise(0.15)
    return pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "symbol": symbol,
            "price_usd": price,
            "market_cap": mcap,
            "volume_24h": mcap * p["turnover"] * noise(0.3),
            "circulating_supply": p["supply"],
            "active_addresses": addr,
            "tx_value_usd": mcap / p["nvt"] * noise(0.25),
            "fees_usd": mcap * p["fee_ratio"] * noise(0.4),
            "tvl": mcap / p["mc_tvl"] * noise(0.2),
        }
    )


# --------------------------------------------------------------------------- tiền xử lý (mục 3.4)
def preprocess(df: pd.DataFrame, window: int = 15, max_ratio: float = 5.0, max_gap: int = 3) -> pd.DataFrame:
    """Làm sạch theo từng token: bỏ bản ghi trùng, đồng bộ mốc ngày UTC, loại ngoại lệ, điền giá trị thiếu."""
    out = []
    for sym, g in df.groupby("symbol", sort=False):
        g = g.copy()
        g["date"] = pd.to_datetime(g["date"], utc=True).dt.tz_localize(None).dt.normalize()
        g = g.drop_duplicates(subset="date", keep="last").sort_values("date").set_index("date")
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="D"))
        g.index.name = "date"
        g["symbol"] = sym
        for col in NUMERIC:
            s = pd.to_numeric(g[col], errors="coerce").replace([np.inf, -np.inf], np.nan)
            s = s.where(s > 0)
            med = s.rolling(window, center=True, min_periods=3).median()
            ratio = s / med
            s = s.where(~((ratio > max_ratio) | (ratio < 1 / max_ratio)))  # ngoại lệ bất thường
            g[col] = s.interpolate(limit=max_gap, limit_area="inside")
        g = g.dropna(subset=["price_usd", "market_cap"])
        out.append(g.reset_index())
    res = pd.concat(out, ignore_index=True)
    res["date"] = res["date"].dt.strftime("%Y-%m-%d")
    return res


# --------------------------------------------------------------------------- điều phối
def collect_market_data(
    tokens_path: Path = TOKENS_PATH,
    out_path: Path = OUT_PATH,
    raw_dir: Optional[Path] = RAW_DIR,
    use_mock: bool = False,
    days: int = 365,
) -> pd.DataFrame:
    """Thu thập dữ liệu ngày cho từng token, lưu CSV theo token (raw_dir) và CSV gộp đã làm sạch (out_path)."""
    tokens_df = pd.read_csv(tokens_path)
    frames = []
    for i, (_, tok) in enumerate(tokens_df.iterrows()):
        sym = tok["symbol"]
        source = "sample"
        df = None
        if not use_mock:
            try:
                df = fetch_live_token(tok, days)
                source = "live"
            except Exception as exc:
                print(f"[collect] {sym}: không lấy được dữ liệu thật ({exc}); dùng dữ liệu mẫu.")
            if i < len(tokens_df) - 1:
                time.sleep(RATE_LIMIT_SLEEP)
        if df is None:
            df = sample_token(sym, days)
        df["source"] = source
        if raw_dir is not None:
            Path(raw_dir).mkdir(parents=True, exist_ok=True)
            df.to_csv(Path(raw_dir) / f"{sym}.csv", index=False)
        frames.append(df)

    clean = preprocess(pd.concat(frames, ignore_index=True).drop(columns="source"))
    sources = {t: f["source"].iloc[0] for t, f in zip(tokens_df["symbol"], frames)}
    clean["source"] = clean["symbol"].map(sources)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clean.to_csv(out_path, index=False)
    print(f"[collect] Đã lưu {len(clean)} dòng ({clean['symbol'].nunique()} token) -> {out_path}; nguồn: {sources}")
    return clean


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Thu thập dữ liệu thị trường token")
    parser.add_argument("--mock", action="store_true", help="Dùng dữ liệu mẫu thay vì gọi API")
    parser.add_argument("--days", type=int, default=365)
    args = parser.parse_args()
    collect_market_data(use_mock=args.mock, days=args.days)
