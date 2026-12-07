"""
Giao diện công cụ định giá token (Nam Khánh phụ trách) - mục 4.4 báo cáo.
Người dùng chọn token và khoảng thời gian, xem giá thị trường cạnh giá ước tính và độ lệch.

Chạy:
    streamlit run app.py
"""

import os
from pathlib import Path

import pandas as pd
import streamlit as st

from collect import collect_market_data
from valuation import MODEL_LABELS, MODELS, run_valuation

ROOT = Path(__file__).resolve().parent
HISTORY_PATH = ROOT / "data" / "history.csv"
EVAL_PATH = ROOT / "data" / "evaluation.csv"
TX_LOG_PATH = ROOT / "data" / "tx_log.csv"
CONTRACT_ADDRESS = os.getenv("SEPOLIA_CONTRACT_ADDRESS", "")

SIGNAL_LABEL = {"Undervalued": "🟢 Rẻ", "Overvalued": "🔴 Đắt", "Fair": "⚪ Hợp lý", "N/A": "N/A"}

st.set_page_config(page_title="Định giá Token - Đề tài R", page_icon="🪙", layout="wide")
st.title("🪙 Công cụ Định giá Token Dựa trên Dữ liệu Thị trường")
st.caption("Môn: Chuỗi khối và công nghệ sổ cái phân tán | Nhóm: Huỳnh, Khanh, Kha, Nam Khánh | Chỉ để tham khảo, không phải khuyến nghị đầu tư")


@st.cache_data(show_spinner="Đang tải kết quả định giá...")
def load_data():
    if not HISTORY_PATH.exists():
        collect_market_data(use_mock=False)
        run_valuation()
    hist = pd.read_csv(HISTORY_PATH, parse_dates=["date"])
    ev = pd.read_csv(EVAL_PATH) if EVAL_PATH.exists() else pd.DataFrame()
    return hist, ev


hist, evaluation = load_data()

if (hist["source"] == "sample").any():
    st.warning("Đang hiển thị **dữ liệu mẫu tổng hợp** (offline), không phải thị trường thật. Chạy `python collect.py && python valuation.py` để lấy dữ liệu thật.")

# Sidebar ---------------------------------------------------------------------
st.sidebar.header("⚙️ Tùy chọn")
symbols = sorted(hist["symbol"].unique())
symbol = st.sidebar.selectbox("Token:", symbols)
dmin, dmax = hist["date"].min().date(), hist["date"].max().date()
date_range = st.sidebar.date_input("Khoảng thời gian:", (dmin, dmax), min_value=dmin, max_value=dmax)
if len(date_range) != 2:
    st.info("Hãy chọn đủ ngày bắt đầu và kết thúc.")
    st.stop()
start, end = pd.Timestamp(date_range[0]), pd.Timestamp(date_range[1])

if st.sidebar.button("🔄 Cập nhật lại dữ liệu"):
    st.cache_data.clear()
    collect_market_data(use_mock=False)
    run_valuation()
    st.rerun()

view = hist[(hist["symbol"] == symbol) & (hist["date"] >= start) & (hist["date"] <= end)].sort_values("date")
if view.empty:
    st.error("Không có dữ liệu trong khoảng thời gian đã chọn.")
    st.stop()
row = view.iloc[-1]

# KPI -------------------------------------------------------------------------
c1, c2, c3, c4 = st.columns(4)
c1.metric("Giá thị trường", f"${row['price_usd']:,.4f}")
if pd.notna(row["fair_price"]):
    c2.metric("Giá ước tính (tổng hợp)", f"${row['fair_price']:,.4f}", f"{row['diff_pct']:+.2f}%")
else:
    c2.metric("Giá ước tính (tổng hợp)", "N/A")
c3.metric("Kết luận", SIGNAL_LABEL.get(row["signal"], row["signal"]), help="Ngưỡng ±10% so với giá thị trường")
c4.metric("Độ tin cậy (thanh khoản)", row["confidence"], help="Dựa trên volume 24h / vốn hóa")
st.caption(f"Số liệu ngày {row['date']:%Y-%m-%d}")

# Biểu đồ theo thời gian -----------------------------------------------------
left, right = st.columns(2)
with left:
    st.subheader(f"📈 Giá thị trường và giá ước tính - {symbol}")
    st.line_chart(view.set_index("date")[["price_usd", "fair_price"]].rename(columns={"price_usd": "Giá thị trường", "fair_price": "Giá ước tính"}))
with right:
    st.subheader("📉 Độ lệch (%)")
    st.line_chart(view.set_index("date")[["diff_pct"]].rename(columns={"diff_pct": "Độ lệch %"}))

st.subheader("🧮 Giá theo từng mô hình (ngày mới nhất)")
st.bar_chart(pd.Series({"Thị trường": row["price_usd"], **{MODEL_LABELS[m]: row[f"p_{m}"] for m in MODELS}, "Tổng hợp": row["fair_price"]}, name="USD"))

# Bảng so sánh (mục 5.2) ----------------------------------------------------
st.subheader("📋 So sánh giá công cụ với giá thị trường (ngày cuối khoảng đã chọn)")
latest = hist[(hist["date"] <= end)].sort_values("date").groupby("symbol").tail(1).set_index("symbol")
table = latest.rename_axis("Token")[["price_usd", "fair_price", "diff_pct", "signal", "confidence"]].rename(
    columns={"price_usd": "Giá thị trường", "fair_price": "Giá công cụ", "diff_pct": "Độ lệch (%)", "signal": "Kết luận", "confidence": "Độ tin cậy"}
)
st.dataframe(table.style.format({"Giá thị trường": "${:,.4f}", "Giá công cụ": "${:,.4f}", "Độ lệch (%)": "{:+.2f}%"}, na_rep="N/A"), use_container_width=True)
st.download_button("⬇️ Tải lịch sử định giá (CSV)", view.to_csv(index=False).encode("utf-8"), file_name=f"{symbol}_valuation.csv", mime="text/csv")

# Sai số (mục 5.3) ---------------------------------------------------------
if not evaluation.empty:
    st.subheader("🎯 Sai số trên giai đoạn kiểm tra")
    ev = evaluation[evaluation["symbol"] == symbol].drop(columns="symbol").rename(
        columns={"predictor": "Mô hình", "n_days": "Số ngày", "mae": "MAE (USD)", "rmse": "RMSE (USD)", "mape_pct": "MAPE (%)"}
    )
    st.dataframe(ev.set_index("Mô hình").style.format({"MAE (USD)": "{:,.4f}", "RMSE (USD)": "{:,.4f}", "MAPE (%)": "{:.2f}"}, na_rep="N/A"), use_container_width=True)
    st.caption("“Chuẩn MA30” là đường cơ sở đơn giản (trung bình giá 30 ngày trước), không phải công cụ thương mại.")

# Smart contract ----------------------------------------------------------------
st.subheader("⛓️ Smart Contract trên Ethereum Sepolia")
tok = pd.read_csv(ROOT / "data" / "tokens.csv").set_index("symbol")
onchain = int(round(float(row["fair_price"]) * 1e8)) if pd.notna(row["fair_price"]) else None
lines = [
    f"Contract Address : {CONTRACT_ADDRESS or '(chưa cấu hình SEPOLIA_CONTRACT_ADDRESS)'}",
    "Network          : Ethereum Sepolia (chainId 11155111)",
    f"Token key        : {tok.loc[symbol, 'reference_address']}  (địa chỉ tham chiếu mainnet dùng làm khóa)",
    f"On-chain uint256 : {onchain if onchain is not None else 'N/A'}  (x 1e8)",
    "Function         : setValuation(address token, uint256 value)",
]
st.code("\n".join(lines), language="text")
if CONTRACT_ADDRESS:
    st.markdown(f"[Xem contract trên Sepolia Etherscan](https://sepolia.etherscan.io/address/{CONTRACT_ADDRESS})")
if TX_LOG_PATH.exists():
    st.markdown("**Lịch sử giao dịch đã ghi lên chuỗi (`data/tx_log.csv`)**")
    st.dataframe(pd.read_csv(TX_LOG_PATH), use_container_width=True)
