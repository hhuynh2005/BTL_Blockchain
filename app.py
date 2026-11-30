"""
Giao diện trực quan hóa công cụ định giá token (Nam Khánh phụ trách).

Chạy:
    streamlit run app.py
"""

import os
from pathlib import Path

import pandas as pd
import streamlit as st

from collect import collect_market_data
from valuation import run_valuation

ROOT = Path(__file__).resolve().parent
RESULTS_PATH = ROOT / "data" / "results.csv"
TX_LOG_PATH = ROOT / "data" / "tx_log.csv"
CONTRACT_ADDRESS = os.getenv("SEPOLIA_CONTRACT_ADDRESS", "0x71C2E63B484e557297e68A7836376cFE94f06B0F")

st.set_page_config(page_title="Định giá Token - Đề tài R", page_icon="🪙", layout="wide")
st.title("🪙 Công cụ Định giá Token Dựa trên Dữ liệu Thị trường")
st.caption("Môn: Chuỗi khối và công nghệ sổ cái phân tán | Nhóm: Huỳnh, Khanh, Kha, Nam Khánh")


@st.cache_data(show_spinner="Đang tải kết quả định giá...")
def load_results() -> pd.DataFrame:
    if not RESULTS_PATH.exists():
        collect_market_data(use_mock=False)
        run_valuation()
    return pd.read_csv(RESULTS_PATH)


results = load_results()

if (results.get("source") == "sample").any():
    st.warning("Đang hiển thị **dữ liệu mẫu** (offline). Chạy `python collect.py && python valuation.py` để cập nhật giá mới nhất.")

# Sidebar ---------------------------------------------------------------------
st.sidebar.header("⚙️ Chọn Token")
symbol = st.sidebar.selectbox("Token mục tiêu:", results["symbol"].tolist(), index=0)
row = results[results["symbol"] == symbol].iloc[0]

st.sidebar.markdown(f"**Tên:** {row['name']}")
st.sidebar.markdown(f"**Ngành:** `{row['sector']}`")
st.sidebar.markdown(f"**Địa chỉ Sepolia:** `{row['sepolia_address']}`")

if st.sidebar.button("🔄 Cập nhật lại dữ liệu"):
    st.cache_data.clear()
    collect_market_data(use_mock=False)
    run_valuation()
    st.rerun()

# KPI chính -------------------------------------------------------------------
signal_label = {
    "Undervalued": "🟢 Rẻ (Undervalued)",
    "Overvalued": "🔴 Đắt (Overvalued)",
    "Fair": "⚪ Hợp lý (Fair)",
}.get(row["signal"], row["signal"])

c1, c2, c3, c4 = st.columns(4)
c1.metric("Giá thị trường", f"${row['price_usd']:,.4f}")
c2.metric("Giá hợp lý (Tổng hợp)", f"${row['fair_price']:,.4f}", f"{row['diff_pct']:+.2f}%")
c3.metric("Kết luận định giá", signal_label, help="Ngưỡng ±10% so với giá thị trường")
c4.metric("Bội số MC/TVL", f"{row['mc_tvl']:.3f}", f"Ngành: {row['benchmark_mc_tvl']:.3f}", delta_color="off")

# Biểu đồ so sánh cho token đang chọn -----------------------------------------
col_left, col_right = st.columns(2)
with col_left:
    st.subheader(f"📊 So sánh mô hình cho {symbol}")
    compare_series = pd.Series(
        {
            "Giá thị trường": row["price_usd"],
            "MC/TVL": row["fair_price_mctvl"],
            "NVT": row["fair_price_nvt"],
            "Tổng hợp": row["fair_price"],
        },
        name="USD",
    )
    st.bar_chart(compare_series)

with col_right:
    st.subheader("🏷️ Trung vị MC/TVL theo ngành")
    sector_bench = results.groupby("sector")["benchmark_mc_tvl"].first()
    st.bar_chart(sector_bench)

# Bảng tổng hợp toàn bộ token -------------------------------------------------
st.subheader("📋 Bảng tổng hợp định giá toàn thị trường")
display_cols = ["symbol", "name", "sector", "price_usd", "fair_price_mctvl", "fair_price_nvt", "fair_price", "diff_pct", "signal"]
st.dataframe(
    results[display_cols].set_index("symbol").style.format(
        {
            "price_usd": "${:,.4f}",
            "fair_price_mctvl": "${:,.4f}",
            "fair_price_nvt": "${:,.4f}",
            "fair_price": "${:,.4f}",
            "diff_pct": "{:+.2f}%",
        }
    ),
    use_container_width=True,
)
st.download_button(
    "⬇️ Tải results.csv",
    results.to_csv(index=False).encode("utf-8"),
    file_name="results.csv",
    mime="text/csv",
)

# Thông tin Smart Contract Sepolia --------------------------------------------
st.subheader("⛓️ Smart Contract trên Ethereum Sepolia")
onchain_val = int(round(float(row["fair_price"]) * 1e8))
st.code(
    "\n".join(
        [
            f"Contract Address : {CONTRACT_ADDRESS}",
            "Network          : Ethereum Sepolia (chainId 11155111)",
            f"Token Address    : {row['sepolia_address']}",
            f"Fair Value (USD) : {row['fair_price']:.4f}",
            f"On-chain uint256 : {onchain_val}  (x 1e8)",
            "Function         : setValuation(address token, uint256 value)",
        ]
    ),
    language="text",
)
st.markdown(f"[Xem contract trên Sepolia Etherscan](https://sepolia.etherscan.io/address/{CONTRACT_ADDRESS})")

if TX_LOG_PATH.exists():
    st.markdown("**Lịch sử giao dịch đã ghi lên chuỗi (`data/tx_log.csv`)**")
    st.dataframe(pd.read_csv(TX_LOG_PATH), use_container_width=True)
