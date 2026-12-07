"""
Giao diện trực quan hóa công cụ định giá token (Nam Khánh phụ trách).

Chạy:
    streamlit run app.py
"""

import os
from pathlib import Path

import pandas as pd
import streamlit as st

from collect import collect_snapshot
from valuation import run_valuation

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
RESULTS_PATH = ROOT / "results.csv"
TX_LOG_PATH = ROOT / "data" / "tx_log.csv"
CONTRACT_ADDRESS = os.getenv("SEPOLIA_CONTRACT_ADDRESS", "0x71C2E63B484e557297e68A7836376cFE94f06B0F")

st.set_page_config(page_title="Định giá Token - Đề tài R", page_icon="🪙", layout="wide")
st.title("🪙 Công cụ Định giá Token Dựa trên Dữ liệu Thị trường")
st.caption("Môn: Chuỗi khối và công nghệ sổ cái phân tán | Nhóm: Huỳnh, Khanh, Kha, Nam Khánh")


@st.cache_data(show_spinner="Đang tải kết quả định giá...")
def load_results() -> pd.DataFrame:
    if not RESULTS_PATH.exists():
        if not list(RAW_DIR.glob("snapshot_*.csv")):
            collect_snapshot(use_mock=True)
        run_valuation(out_path=RESULTS_PATH)
    return pd.read_csv(RESULTS_PATH)


results = load_results()

# Sidebar ---------------------------------------------------------------------
st.sidebar.header("⚙️ Chọn Token")
symbol = st.sidebar.selectbox("Token mục tiêu:", results["token"].tolist(), index=0)
row = results[results["token"] == symbol].iloc[0]

st.sidebar.markdown(f"**Ngành:** `{row['sector']}`")
st.sidebar.markdown(f"**Địa chỉ ERC-20:** `{row['address']}`")

if st.sidebar.button("🔄 Cập nhật lại dữ liệu từ API"):
    st.cache_data.clear()
    collect_snapshot(use_mock=False)
    run_valuation(out_path=RESULTS_PATH)
    st.rerun()

# KPI chính -------------------------------------------------------------------
verdict_label = {
    "Định giá thấp": "🟢 Định giá thấp (Undervalued)",
    "Định giá cao": "🔴 Định giá cao (Overvalued)",
    "Hợp lý": "⚪ Hợp lý (Fair)",
    "Không đủ dữ liệu": "⚫ Không đủ dữ liệu",
}.get(str(row["verdict"]), str(row["verdict"]))

dev_pct = row["deviation"] * 100.0 if pd.notna(row["deviation"]) else None
fair_val = row["price_fair"] if pd.notna(row["price_fair"]) else None

c1, c2, c3, c4 = st.columns(4)
c1.metric("Giá thị trường", f"${row['price_market']:,.4f}" if pd.notna(row["price_market"]) else "N/A")
c2.metric(
    "Giá hợp lý (MC/TVL & P/F)",
    f"${fair_val:,.4f}" if fair_val is not None else "N/A",
    f"{dev_pct:+.2f}%" if dev_pct is not None else None,
)
c3.metric("Kết luận định giá", verdict_label, help="Ngưỡng ±20% so với giá thị trường")
c4.metric(
    "Cờ rủi ro / Treasury",
    str(row["risk_flag"]),
    f"Treasury: {row['treasury_flag'] or 'Không có dữ liệu'}",
    delta_color="off",
)

# Biểu đồ so sánh cho token đang chọn -----------------------------------------
col_left, col_right = st.columns(2)
with col_left:
    st.subheader(f"📊 So sánh mô hình cho {symbol}")
    compare_series = pd.Series(
        {
            "Giá thị trường": row["price_market"],
            "Comparable (MC/TVL)": row["model_comparable"],
            "Tỷ số P/F": row["model_pf"],
            "Giá hợp lý": row["price_fair"],
        },
        name="USD",
    ).dropna()
    st.bar_chart(compare_series)

with col_right:
    st.subheader("🏷️ Bội số MC/TVL thực tế theo token")
    mc_tvl_series = (results["market_cap"] / results["tvl"]).set_axis(results["token"]).dropna()
    st.bar_chart(mc_tvl_series)

# Bảng tổng hợp toàn bộ token -------------------------------------------------
st.subheader("📋 Bảng tổng hợp định giá toàn thị trường (`results.csv`)")
display_cols = [
    "token", "sector", "price_market", "model_comparable", "model_pf",
    "price_fair", "deviation", "verdict", "treasury_flag", "risk_flag",
]
st.dataframe(
    results[display_cols].set_index("token").style.format(
        {
            "price_market": "${:,.4f}",
            "model_comparable": "${:,.4f}",
            "model_pf": "${:,.4f}",
            "price_fair": "${:,.4f}",
            "deviation": "{:+.2%}",
        },
        na_rep="–",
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
onchain_val = int(round(float(fair_val) * 1e8)) if fair_val is not None else 0
st.code(
    "\n".join(
        [
            f"Contract Address : {CONTRACT_ADDRESS}",
            "Network          : Ethereum Sepolia (chainId 11155111)",
            f"Token Address    : {row['address']}",
            f"Fair Value (USD) : {fair_val:.4f}" if fair_val is not None else "Fair Value (USD) : N/A",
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
