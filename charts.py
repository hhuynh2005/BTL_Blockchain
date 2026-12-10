"""
Sinh các biểu đồ phân tích EDA (Mục 3.5) và kết quả định giá (Chương 5) (Khanh phụ trách).

Đầu ra (lưu trong reports/figures/):
  - fig_3_1_eda.png       : Vốn hóa, TVL, Phí năm và bội số MC/TVL của các token khảo sát
  - fig_5_1_valuation.png : So sánh giá thị trường và giá ước tính theo MC/TVL, P/F, Kết hợp
  - fig_5_2_risk.png      : Tỷ lệ thanh khoản/vốn hóa và khối lượng/vốn hóa kèm ngưỡng cảnh báo

Chạy:
  python charts.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
RESULTS_PATH = ROOT / "results.csv"
FIG_DIR = ROOT / "reports" / "figures"


def generate_charts(results_path: Path = RESULTS_PATH, fig_dir: Path = FIG_DIR) -> List[Path]:
    """Vẽ và lưu 3 biểu đồ PNG phục vụ Mục 3.5 và Chương 5 từ results.csv.

    Lưu ý chung: matplotlib dùng backend "Agg" (đặt ở đầu file, trước khi import pyplot) để chỉ vẽ
    ra file ảnh, không mở cửa sổ -> chạy được trên server/CI không có màn hình. Tắt axes.unicode_minus
    để số âm dùng dấu "-" ASCII, tránh ô vuông với font thiếu ký tự trừ unicode.

    Cách hoạt động:
      1. Hình 3.1 (fig_3_1_eda.png), 2 ô:
         - Trái: mỗi token 3 cột Vốn hóa / TVL / Phí năm (triệu USD), đặt lệch x - w, x, x + w với
           w = 0.27 (3 x 0.27 ≈ 0.8, chừa khoảng trống giữa các token). Dùng thang log vì vốn hóa có
           thể gấp hàng nghìn lần phí năm, thang thường sẽ làm cột nhỏ gần như biến mất.
         - Phải: bội số MC/TVL từng token, tô màu theo ngành (xanh DEX, cam Cho vay).
           TVL = 0 được đổi thành NaN để phép chia không ra vô cực.
      2. Hình 5.1 (fig_5_1_valuation.png): mỗi token 4 cột (giá thị trường, MC/TVL, P/F, Kết hợp),
         lệch -1.5, -0.5, +0.5, +1.5 lần bw để cả nhóm căn giữa quanh vị trí token.
         Nếu giá đắt nhất gấp > 5 lần giá rẻ nhất thì tách 2 ô (giá >= 1$ và < 1$), vì vẽ chung thì cột
         của token giá rẻ gần như vô hình. Không có token nào đủ dữ liệu -> in dòng thông báo lên hình.
      3. Hình 5.2 (fig_5_2_risk.png), chỉ số rủi ro so với vốn hóa:
         - Thanh khoản / Vốn hóa, ngưỡng 0,01: dưới 1% thì bán một lượng nhỏ cũng làm giá trượt mạnh,
           dễ bị thao túng.
         - Khối lượng 24h / Vốn hóa, ngưỡng dưới 0,005 (giao dịch quá ít, giá kém tin cậy) và ngưỡng
           trên 1,0 (khối lượng 1 ngày vượt cả vốn hóa -> nghi giao dịch ảo, wash trading).

    Trả về danh sách đường dẫn các file ảnh đã lưu trong fig_dir.
    """
    if not results_path.exists():
        raise FileNotFoundError(f"Chưa có {results_path}. Hãy chạy 'python valuation.py' trước.")

    df = pd.read_csv(results_path)
    fig_dir.mkdir(parents=True, exist_ok=True)
    saved: List[Path] = []

    plt.rcParams["axes.unicode_minus"] = False

    # 1. Hình 3.1: EDA - Vốn hóa, TVL, Phí năm & MC/TVL
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    tokens = df["token"].tolist()
    x = np.arange(len(tokens))
    w = 0.27

    mcap_m = pd.to_numeric(df["market_cap"], errors="coerce").fillna(0) / 1e6
    tvl_m = pd.to_numeric(df["tvl"], errors="coerce").fillna(0) / 1e6
    fees_m = pd.to_numeric(df["fees_annual"], errors="coerce").fillna(0) / 1e6

    axes[0].bar(x - w, mcap_m, width=w, label="Vốn hóa (Market Cap)")
    axes[0].bar(x, tvl_m, width=w, label="TVL")
    axes[0].bar(x + w, fees_m, width=w, label="Phí năm (Fees)")
    axes[0].set_yscale("log")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(tokens)
    axes[0].set_ylabel("Triệu USD (thang log)")
    axes[0].set_title("Quy mô Vốn hóa, TVL và Phí năm theo Token")
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", linestyle="--", alpha=0.4)

    mc_tvl = pd.to_numeric(df["market_cap"], errors="coerce") / pd.to_numeric(df["tvl"], errors="coerce").replace(0, np.nan)
    colors = ["#2b7bba" if s == "DEX" else "#e07b39" for s in df["sector"]]
    axes[1].bar(tokens, mc_tvl.fillna(0), color=colors)
    axes[1].set_ylabel("Tỷ số MC/TVL")
    axes[1].set_title("Tỷ số MC/TVL theo ngành (Xanh: DEX | Cam: Cho vay)")
    axes[1].grid(axis="y", linestyle="--", alpha=0.4)

    fig.tight_layout()
    p1 = fig_dir / "fig_3_1_eda.png"
    fig.savefig(p1, dpi=180)
    plt.close(fig)
    saved.append(p1)

    # 2. Hình 5.1: So sánh giá thị trường và giá hợp lý (trên các token tính được)
    valid = df.dropna(subset=["price_fair", "price_market"]).copy()
    if not valid.empty and len(valid) > 1 and valid["price_market"].max() / max(valid["price_market"].min(), 1e-9) > 5:
        fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.6))
        high = valid[valid["price_market"] >= 1.0]
        low = valid[valid["price_market"] < 1.0]
        for ax, sub, title in [
            (axes[0], high, "Token mệnh giá cao (USD)"),
            (axes[1], low, "Token mệnh giá thấp (USD)"),
        ]:
            if sub.empty:
                ax.axis("off")
                continue
            vx = np.arange(len(sub))
            bw = 0.2
            ax.bar(vx - 1.5 * bw, sub["price_market"], width=bw, label="Giá thị trường")
            ax.bar(vx - 0.5 * bw, sub["model_comparable"].fillna(0), width=bw, label="Mô hình MC/TVL")
            ax.bar(vx + 0.5 * bw, sub["model_pf"].fillna(0), width=bw, label="Mô hình P/F")
            ax.bar(vx + 1.5 * bw, sub["price_fair"], width=bw, label="Giá hợp lý (Kết hợp)")
            ax.set_xticks(vx)
            ax.set_xticklabels(sub["token"])
            ax.set_ylabel("USD")
            ax.set_title(title)
            ax.legend(fontsize=8)
            ax.grid(axis="y", linestyle="--", alpha=0.4)
        fig.suptitle("So sánh Giá thị trường và Giá hợp lý các mô hình", fontsize=12)
    else:
        fig, ax = plt.subplots(figsize=(9.5, 4.8))
        if not valid.empty:
            vx = np.arange(len(valid))
            bw = 0.2
            ax.bar(vx - 1.5 * bw, valid["price_market"], width=bw, label="Giá thị trường")
            ax.bar(vx - 0.5 * bw, valid["model_comparable"].fillna(0), width=bw, label="Mô hình MC/TVL")
            ax.bar(vx + 0.5 * bw, valid["model_pf"].fillna(0), width=bw, label="Mô hình P/F")
            ax.bar(vx + 1.5 * bw, valid["price_fair"], width=bw, label="Giá hợp lý (Kết hợp)")
            ax.set_xticks(vx)
            ax.set_xticklabels(valid["token"])
            ax.set_ylabel("USD")
            ax.set_title("So sánh Giá thị trường và Giá hợp lý các mô hình")
            ax.legend(fontsize=8)
            ax.grid(axis="y", linestyle="--", alpha=0.4)
        else:
            ax.text(0.5, 0.5, "Chưa có token đủ dữ liệu định giá", ha="center", va="center")
    fig.tight_layout()
    p2 = fig_dir / "fig_5_1_valuation.png"
    fig.savefig(p2, dpi=180)
    plt.close(fig)
    saved.append(p2)

    # 3. Hình 5.2: Chỉ số rủi ro thanh khoản và khối lượng giao dịch
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    mcap_pos = pd.to_numeric(df["market_cap"], errors="coerce").replace(0, np.nan)
    liq_ratio = pd.to_numeric(df["liquidity_usd"], errors="coerce") / mcap_pos
    vol_ratio = pd.to_numeric(df["volume_24h"], errors="coerce") / mcap_pos

    axes[0].bar(tokens, liq_ratio.fillna(0), color="#3b8ea5")
    axes[0].axhline(0.01, color="red", linestyle="--", linewidth=1.2, label="Ngưỡng cảnh báo (0,01)")
    axes[0].set_ylabel("Liquidity / Market Cap")
    axes[0].set_title("Độ sâu thanh khoản so với Vốn hóa")
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", linestyle="--", alpha=0.4)

    axes[1].bar(tokens, vol_ratio.fillna(0), color="#5c946e")
    axes[1].axhline(0.005, color="red", linestyle="--", linewidth=1.2, label="Ngưỡng dưới (0,005)")
    axes[1].axhline(1.0, color="orange", linestyle="--", linewidth=1.2, label="Ngưỡng trên (1,0)")
    axes[1].set_ylabel("Volume 24h / Market Cap")
    axes[1].set_title("Tỷ lệ quay vòng khối lượng 24h")
    axes[1].legend(fontsize=8)
    axes[1].grid(axis="y", linestyle="--", alpha=0.4)

    fig.tight_layout()
    p3 = fig_dir / "fig_5_2_risk.png"
    fig.savefig(p3, dpi=180)
    plt.close(fig)
    saved.append(p3)

    for p in saved:
        print(f"[charts] Đã xuất biểu đồ -> {p}")
    return saved


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Xuất biểu đồ phân tích EDA và đánh giá")
    parser.add_argument("--results", type=Path, default=RESULTS_PATH)
    parser.add_argument("--out-dir", type=Path, default=FIG_DIR)
    args = parser.parse_args()
    generate_charts(results_path=args.results, fig_dir=args.out_dir)
