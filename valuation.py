"""
Định giá token bằng 4 mô hình rồi kết hợp có trọng số (Huỳnh phụ trách) - Chương 4-5 báo cáo.

  1. NVT       : P = (NVT chuẩn * Giá trị giao dịch on-chain) / Cung lưu hành
  2. Metcalfe  : P = (k chuẩn * Địa chỉ hoạt động^2) / Cung lưu hành, k = Vốn hóa / n^2
  3. Dòng thu nhập (DCF dạng vĩnh viễn): P = (Phí 365 ngày / (r - g)) / Cung lưu hành
  4. So sánh đối thủ: P = (trung vị MC/TVL của các token CÒN LẠI * TVL) / Cung lưu hành
  P = w1*P_nvt + w2*P_metcalfe + w3*P_income + w4*P_comp, tổng w = 1

NVT và Metcalfe dùng hệ số chuẩn là trung vị của CHÍNH token đó trong LOOKBACK ngày trước đó
(không nhìn trước tương lai). Mô hình so sánh dùng leave-one-out nên token không tự nằm trong chuẩn.
Trọng số ban đầu chia đều (0.25), sau đó điều chỉnh theo 1/MAPE trên nửa đầu dữ liệu (hiệu chỉnh);
sai số báo cáo tính trên nửa sau (kiểm tra).

Chạy:
    python valuation.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "market_data.csv"
RESULTS_PATH = ROOT / "data" / "results.csv"
HISTORY_PATH = ROOT / "data" / "history.csv"
EVAL_PATH = ROOT / "data" / "evaluation.csv"

MODELS = ["nvt", "metcalfe", "income", "comps"]
MODEL_LABELS = {"nvt": "NVT", "metcalfe": "Metcalfe", "income": "Dòng thu nhập", "comps": "So sánh đối thủ"}
SIGNAL_THRESHOLD_PCT = 10.0
LOOKBACK = 90
MIN_PERIODS = 30
DISCOUNT_RATE = 0.15   # r trong mô hình dòng thu nhập (giả định)
GROWTH_RATE = 0.05     # g trong mô hình dòng thu nhập (giả định)
CALIBRATION_FRACTION = 0.5
# Mức tin cậy theo thanh khoản (mục 2.7): volume 24h / vốn hóa
CONF_HIGH, CONF_MED = 0.02, 0.005


def _pos(df: pd.DataFrame, col: str) -> pd.Series:
    return pd.to_numeric(df[col], errors="coerce").where(lambda s: s > 0)


def _benchmark(ratio: pd.Series) -> pd.Series:
    """Trung vị trượt của LOOKBACK ngày trước đó (shift 1 để tránh nhìn trước tương lai)."""
    return ratio.shift(1).rolling(LOOKBACK, min_periods=MIN_PERIODS).median()


def model_nvt(g: pd.DataFrame) -> pd.Series:
    mcap, txv, supply = _pos(g, "market_cap"), _pos(g, "tx_value_usd"), _pos(g, "circulating_supply")
    return _benchmark(mcap / txv) * txv / supply


def model_metcalfe(g: pd.DataFrame) -> pd.Series:
    mcap, n, supply = _pos(g, "market_cap"), _pos(g, "active_addresses"), _pos(g, "circulating_supply")
    return _benchmark(mcap / n**2) * n**2 / supply


def model_income(g: pd.DataFrame, r: float = DISCOUNT_RATE, growth: float = GROWTH_RATE) -> pd.Series:
    fees, supply = _pos(g, "fees_usd"), _pos(g, "circulating_supply")
    annual = fees.rolling(30, min_periods=7).mean() * 365
    return annual / (r - growth) / supply


def model_comps(panel: pd.DataFrame) -> pd.Series:
    """panel: nhiều token, nhiều ngày. Chuẩn = trung vị MC/TVL của các token khác cùng ngày (leave-one-out)."""
    mcap, tvl, supply = _pos(panel, "market_cap"), _pos(panel, "tvl"), _pos(panel, "circulating_supply")
    ratio = (mcap / tvl).groupby([panel["date"]])
    out = pd.Series(np.nan, index=panel.index)
    for sym in panel["symbol"].unique():
        mask = panel["symbol"] == sym
        peers = (mcap / tvl)[~mask].groupby(panel.loc[~mask, "date"]).median()
        bench = panel.loc[mask, "date"].map(peers)
        out[mask] = bench.values * tvl[mask] / supply[mask]
    return out


def classify_signal(diff_pct: float, threshold: float = SIGNAL_THRESHOLD_PCT) -> str:
    """Phân loại dựa trên % chênh lệch giữa giá hợp lý và giá thị trường."""
    if pd.isna(diff_pct):
        return "N/A"
    if diff_pct > threshold:
        return "Undervalued"
    if diff_pct < -threshold:
        return "Overvalued"
    return "Fair"


def liquidity_confidence(turnover: float) -> str:
    if pd.isna(turnover):
        return "N/A"
    if turnover >= CONF_HIGH:
        return "Cao"
    if turnover >= CONF_MED:
        return "Trung bình"
    return "Thấp"


def calibrate_weights(hist: pd.DataFrame, split_date: str) -> Dict[str, float]:
    """Trọng số ∝ 1/MAPE trên giai đoạn hiệu chỉnh; mô hình không có dữ liệu có trọng số 0.
    Nếu không mô hình nào đánh giá được thì chia đều."""
    cal = hist[hist["date"] < split_date]
    inv = {}
    for m in MODELS:
        err = ((cal[f"p_{m}"] / cal["price_usd"]) - 1).abs().dropna()
        inv[m] = 1.0 / err.mean() if len(err) else 0.0
    total = sum(inv.values())
    if total <= 0:
        return {m: 1.0 / len(MODELS) for m in MODELS}
    return {m: v / total for m, v in inv.items()}


def blend(hist: pd.DataFrame, weights: Dict[str, float]) -> pd.Series:
    """Trung bình có trọng số; chuẩn hóa lại trọng số nếu một mô hình thiếu dữ liệu ngày đó."""
    num = pd.Series(0.0, index=hist.index)
    den = pd.Series(0.0, index=hist.index)
    for m in MODELS:
        p = hist[f"p_{m}"]
        num += p.fillna(0.0) * weights[m]
        den += p.notna() * weights[m]
    return num / den.where(den > 0)


def compute_history(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, float], str]:
    df = df.copy().sort_values(["symbol", "date"]).reset_index(drop=True)
    parts = []
    for sym, g in df.groupby("symbol", sort=False):
        g = g.copy()
        g["p_nvt"] = model_nvt(g)
        g["p_metcalfe"] = model_metcalfe(g)
        g["p_income"] = model_income(g)
        parts.append(g)
    hist = pd.concat(parts)
    hist["p_comps"] = model_comps(hist)
    hist["price_usd"] = _pos(hist, "price_usd")

    dates = sorted(hist["date"].unique())
    split_date = dates[int(len(dates) * CALIBRATION_FRACTION)]
    weights = calibrate_weights(hist, split_date)
    hist["fair_price"] = blend(hist, weights).where(hist[[f"p_{m}" for m in MODELS]].notna().sum(axis=1) >= 2)  # cần >= 2 mô hình
    hist["diff_pct"] = (hist["fair_price"] - hist["price_usd"]) / hist["price_usd"] * 100.0
    hist["signal"] = hist["diff_pct"].map(classify_signal)
    hist["confidence"] = (_pos(hist, "volume_24h") / _pos(hist, "market_cap")).map(liquidity_confidence)
    return hist.reset_index(drop=True), weights, split_date


def evaluate(hist: pd.DataFrame, split_date: str) -> pd.DataFrame:
    """MAE, RMSE (USD) và MAPE (%) trên giai đoạn kiểm tra, cho từng token và từng mô hình.
    'MA30' là đường chuẩn đơn giản (trung bình giá 30 ngày trước) thay cho công cụ có sẵn."""
    h = hist.copy()
    h["p_ma30"] = h.groupby("symbol")["price_usd"].transform(lambda s: s.shift(1).rolling(30, min_periods=10).mean())
    test = h[h["date"] >= split_date]
    rows = []
    for sym, g in test.groupby("symbol", sort=False):
        for name, col in [(MODEL_LABELS[m], f"p_{m}") for m in MODELS] + [("Tổng hợp", "fair_price"), ("Chuẩn MA30", "p_ma30")]:
            v = g[[col, "price_usd"]].dropna()
            if v.empty:
                rows.append({"symbol": sym, "predictor": name, "n_days": 0, "mae": np.nan, "rmse": np.nan, "mape_pct": np.nan})
                continue
            e = v[col] - v["price_usd"]
            rows.append(
                {
                    "symbol": sym, "predictor": name, "n_days": len(v),
                    "mae": float(e.abs().mean()), "rmse": float(np.sqrt((e**2).mean())),
                    "mape_pct": float((e.abs() / v["price_usd"]).mean() * 100),
                }
            )
    return pd.DataFrame(rows)


def run_valuation(
    data_path: Path = DATA_PATH,
    out_path: Path = RESULTS_PATH,
    history_path: Path = HISTORY_PATH,
    eval_path: Path = EVAL_PATH,
) -> pd.DataFrame:
    """Đọc dữ liệu ngày, tính giá hợp lý theo từng ngày; lưu lịch sử, kết quả ngày mới nhất và bảng sai số."""
    if not data_path.exists():
        raise FileNotFoundError(f"Chưa có {data_path}. Hãy chạy 'python collect.py' trước.")
    df = pd.read_csv(data_path)
    if "source" not in df:
        df["source"] = "sample"

    hist, weights, split_date = compute_history(df)
    ev = evaluate(hist, split_date)

    keep = ["date", "symbol", "price_usd", "market_cap", "volume_24h", "circulating_supply"] + \
        [f"p_{m}" for m in MODELS] + ["fair_price", "diff_pct", "signal", "confidence", "source"]
    hist_out = hist[keep].round(8)
    latest = hist_out.sort_values("date").groupby("symbol", sort=False).tail(1).reset_index(drop=True)
    tok_path = ROOT / "data" / "tokens.csv"
    if tok_path.exists():
        tok = pd.read_csv(tok_path)[["symbol", "name", "reference_address"]]
        latest = latest.merge(tok, on="symbol", how="left")

    for p in (out_path, history_path, eval_path):
        p.parent.mkdir(parents=True, exist_ok=True)
    latest.to_csv(out_path, index=False)
    hist_out.to_csv(history_path, index=False)
    ev.to_csv(eval_path, index=False)

    print("Trọng số mô hình (hiệu chỉnh trước " + split_date + "): " + ", ".join(f"{MODEL_LABELS[m]}={w:.2f}" for m, w in weights.items()))
    print(latest[["symbol", "price_usd", "fair_price", "diff_pct", "signal", "confidence"]].to_string(index=False))
    print(f"\nSai số trên giai đoạn kiểm tra (từ {split_date}):")
    print(ev.round(4).to_string(index=False))
    print(f"\n[valuation] Đã lưu -> {out_path}, {history_path}, {eval_path}")
    return latest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tính giá trị hợp lý cho các token")
    parser.add_argument("--data", type=Path, default=DATA_PATH)
    parser.add_argument("--out", type=Path, default=RESULTS_PATH)
    args = parser.parse_args()
    run_valuation(data_path=args.data, out_path=args.out)
