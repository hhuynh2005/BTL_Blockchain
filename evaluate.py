"""
Đánh giá sai số chi tiết theo từng mô hình và từng ngành cho Chương 5 (Khanh phụ trách).

Tính các chỉ số MAE, RMSE, MAPE (%) và MdAPE (%) giữa giá ước tính của:
  - model_comparable (MC/TVL)
  - model_pf         (P/F)
  - price_fair       (Trung bình cộng hai mô hình)
so với giá thị trường thực tế (price_market), lưu bảng tổng hợp ra reports/eval_summary.csv.

Chạy:
  python evaluate.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
RESULTS_PATH = ROOT / "results.csv"
OUT_PATH = ROOT / "reports" / "eval_summary.csv"

MODEL_COLS = {
    "model_comparable": "So sánh MC/TVL",
    "model_pf": "Tỷ số P/F",
    "price_fair": "Kết hợp (MC/TVL + P/F)",
}


def compute_error_metrics(y_true: pd.Series, y_pred: pd.Series) -> dict:
    """Tính MAE, RMSE, MAPE (%) và MdAPE (%) giữa giá thật (y_true) và giá mô hình (y_pred).

    Cách hoạt động:
      1. Lọc mẫu hợp lệ: chỉ giữ token có đủ cả hai giá và cả hai > 0
         (giá = 0 sẽ gây chia cho 0 khi tính sai số phần trăm). Không còn mẫu nào -> trả NaN, n = 0.
      2. Tính sai số tuyệt đối |dự đoán - thật| và sai số phần trăm = sai số tuyệt đối / giá thật x 100.
      3. Từ đó suy ra 4 chỉ số:
         - MAE   : trung bình sai số tuyệt đối, đơn vị USD.
         - RMSE  : bình phương sai số trước khi lấy trung bình rồi khai căn -> sai số lớn bị phạt
                   nặng hơn, nên luôn RMSE >= MAE.
         - MAPE  : trung bình sai số phần trăm, không phụ thuộc mệnh giá -> so sánh được token
                   giá 0.5$ với token giá 300$.
         - MdAPE : trung vị sai số phần trăm -> ít bị kéo lệch bởi 1–2 token sai lệch cực lớn.

    Trả về dict {n, MAE, RMSE, MAPE_%, MdAPE_%}, n là số mẫu hợp lệ đã dùng.
    """
    mask = y_true.notna() & y_pred.notna() & (y_true > 0) & (y_pred > 0)
    yt = y_true[mask].to_numpy(dtype=float)
    yp = y_pred[mask].to_numpy(dtype=float)
    n = len(yt)
    if n == 0:
        return {"n": 0, "MAE": np.nan, "RMSE": np.nan, "MAPE_%": np.nan, "MdAPE_%": np.nan}

    abs_err = np.abs(yp - yt)
    pct_err = (abs_err / yt) * 100.0
    return {
        "n": int(n),
        "MAE": round(float(np.mean(abs_err)), 4),
        "RMSE": round(float(np.sqrt(np.mean((yp - yt) ** 2))), 4),
        "MAPE_%": round(float(np.mean(pct_err)), 2),
        "MdAPE_%": round(float(np.median(pct_err)), 2),
    }


def evaluate_results(results_path: Path = RESULTS_PATH, out_path: Path = OUT_PATH) -> pd.DataFrame:
    """Tính bảng tổng hợp sai số theo toàn bộ token và theo từng ngành, lưu ra CSV.

    Cách hoạt động:
      1. Đọc results.csv (đầu ra của valuation.py); chưa có file thì báo lỗi hướng dẫn chạy trước.
      2. Tạo danh sách "phạm vi" đánh giá, mỗi phạm vi = (tên, bảng con):
         toàn bộ token trước, sau đó từng ngành (DEX, Cho vay...) nhờ groupby("sector").
      3. Với mỗi phạm vi x mỗi mô hình trong MODEL_COLS (MC/TVL, P/F, Kết hợp), gọi
         compute_error_metrics so giá mô hình với price_market -> được 1 dòng kết quả.
      4. Gộp các dòng thành bảng, lưu ra out_path (mặc định reports/eval_summary.csv), in ra màn hình.

    Trả về DataFrame bảng tổng hợp (cột: Phạm vi, Mô hình, n, MAE, RMSE, MAPE_%, MdAPE_%).
    """
    if not results_path.exists():
        raise FileNotFoundError(f"Chưa có {results_path}. Hãy chạy 'python valuation.py' trước.")

    df = pd.read_csv(results_path)
    rows: List[dict] = []

    scopes = [("Toàn bộ hợp lệ", df)]
    for sector, grp in df.groupby("sector", sort=False):
        scopes.append((f"Ngành {sector}", grp))

    for scope_name, sub_df in scopes:
        for col, label in MODEL_COLS.items():
            if col not in sub_df.columns:
                continue
            metrics = compute_error_metrics(sub_df["price_market"], sub_df[col])
            rows.append({"Phạm vi": scope_name, "Mô hình": label, **metrics})

    summary = pd.DataFrame(rows)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out_path, index=False)

    print("=== BẢNG ĐÁNH GIÁ SAI SỐ THEO MÔ HÌNH ===")
    print(summary.to_string(index=False))
    print(f"\n[evaluate] Đã lưu -> {out_path}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Đánh giá sai số MAE, RMSE, MAPE, MdAPE")
    parser.add_argument("--results", type=Path, default=RESULTS_PATH)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    args = parser.parse_args()
    evaluate_results(results_path=args.results, out_path=args.out)
