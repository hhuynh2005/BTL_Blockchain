"""
Giao diện Dashboard Định giá Token Dựa trên Dữ liệu Thị trường & On-Chain (Nam Khánh phụ trách).

Tính năng:
  - Tổng quan định giá từng token (MC/TVL, P/F, Giá hợp lý, Kết luận ±20%, Cờ Treasury & Rủi ro)
  - Phân tích đối thủ cùng ngành (Peer Median) & Bảng tổng hợp toàn thị trường
  - Đánh giá sai số chi tiết (MAE, RMSE, MAPE, MdAPE) và Biểu đồ rủi ro thanh khoản
  - Khám phá dữ liệu EDA từ ảnh chụp snapshot theo ngày
  - Kiểm chứng Smart Contract TokenValuation.sol trên Ethereum Sepolia & mô phỏng publish
  - Tóm tắt phương pháp, kiến trúc & phân công nhóm phục vụ thuyết trình/vấn đáp

Chạy:
    streamlit run app.py

Lưu ý cách Streamlit chạy: mỗi lần người dùng bấm nút / đổi lựa chọn, TOÀN BỘ file này chạy lại từ đầu
đến cuối. Vì vậy hàm tải dữ liệu được cache (@st.cache_data) để không phải đọc/tính lại mỗi cú click.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from collect import collect_snapshot
from evaluate import compute_error_metrics, evaluate_results
from publish import ABI, SCALE, publish_valuations
from treasury import update_treasury_data
from valuation import MIN_PEERS, THRESHOLD, run_valuation

load_dotenv()

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
RESULTS_PATH = ROOT / "results.csv"
EVAL_PATH = ROOT / "reports" / "eval_summary.csv"
TX_LOG_PATH = ROOT / "data" / "tx_log.csv"
RPC_URL = os.getenv("RPC_URL", "")
CONTRACT_ADDRESS = os.getenv("SEPOLIA_CONTRACT_ADDRESS", "")

st.set_page_config(
    page_title="Định giá Token | Đề tài R - Chuỗi khối",
    page_icon="🪙",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS chuẩn dashboard production ---------------------------------------
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2rem;
    }
    .hero-card {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
        color: #f8fafc;
        padding: 1.35rem 1.6rem;
        border-radius: 14px;
        border: 1px solid #334155;
        margin-bottom: 1.1rem;
    }
    .hero-title {
        font-size: 1.65rem;
        font-weight: 700;
        margin: 0 0 0.35rem 0;
        letter-spacing: -0.01em;
    }
    .hero-sub {
        font-size: 0.92rem;
        color: #cbd5e1;
        margin: 0;
    }
    .pill {
        display: inline-block;
        padding: 0.2rem 0.65rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-right: 0.45rem;
        margin-top: 0.55rem;
        background: rgba(56, 189, 248, 0.16);
        color: #7dd3fc;
        border: 1px solid rgba(56, 189, 248, 0.35);
    }
    div[data-testid="stMetric"] {
        background-color: rgba(148, 163, 184, 0.08);
        border: 1px solid rgba(148, 163, 184, 0.22);
        padding: 0.85rem 1rem;
        border-radius: 12px;
    }
    .section-note {
        font-size: 0.88rem;
        color: #64748b;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# Helper functions -------------------------------------------------------------
@st.cache_data(show_spinner="Đang tải dữ liệu định giá...")
def load_all_data() -> Tuple[pd.DataFrame, Optional[pd.DataFrame], Optional[str]]:
    """Tải kết quả định giá và snapshot dữ liệu mới nhất cho dashboard (có cache).

    Cách hoạt động:
      1. Nếu chưa có results.csv (lần chạy đầu trên máy mới): sinh dữ liệu mẫu (mock) khi chưa có
         snapshot nào, rồi chạy định giá -> app vẫn mở được khi offline.
      2. Đọc results.csv.
      3. Lấy snapshot mới nhất trong data/raw: tên file chứa ngày YYYY-MM-DD nên sắp theo tên
         cũng là sắp theo ngày, phần tử cuối là mới nhất.
      4. Nếu chưa có bảng sai số eval_summary.csv thì tính luôn.

    Nhờ @st.cache_data, kết quả được giữ lại giữa các lần Streamlit chạy lại; chỉ tính lại khi
    cache bị xóa (xem refresh_pipeline).
    Trả về (bảng results, bảng snapshot hoặc None, tên file snapshot hoặc None).
    """
    if not RESULTS_PATH.exists():
        if not list(RAW_DIR.glob("snapshot_*.csv")):
            collect_snapshot(use_mock=True)
            update_treasury_data(use_mock=True)
        run_valuation(out_path=RESULTS_PATH)

    results_df = pd.read_csv(RESULTS_PATH)
    snapshots = sorted(RAW_DIR.glob("snapshot_*.csv"))
    snap_df = pd.read_csv(snapshots[-1]) if snapshots else None
    snap_name = snapshots[-1].name if snapshots else None

    if not EVAL_PATH.exists():
        evaluate_results(results_path=RESULTS_PATH, out_path=EVAL_PATH)

    return results_df, snap_df, snap_name


def refresh_pipeline(use_mock: bool) -> None:
    """Chạy lại toàn bộ pipeline dữ liệu khi người dùng bấm nút "API thật" / "Dữ liệu mẫu".

    Cách hoạt động:
      1. Xóa cache trước, nếu không load_all_data sẽ tiếp tục trả dữ liệu cũ.
      2. Thu thập snapshot mới (API thật hoặc mock) và dữ liệu Treasury.
      3. Định giá lại -> ghi đè results.csv, rồi tính lại bảng sai số.
    Sau khi hàm chạy xong, nơi gọi dùng st.rerun() để app vẽ lại với dữ liệu mới.
    """
    st.cache_data.clear()
    collect_snapshot(use_mock=use_mock)
    update_treasury_data(use_mock=use_mock)
    run_valuation(out_path=RESULTS_PATH)
    evaluate_results(results_path=RESULTS_PATH, out_path=EVAL_PATH)


def read_onchain_valuation(token_address: str) -> Tuple[Optional[float], Optional[int], str]:
    """Đọc lại giá đã lưu trên TokenValuation.sol (Sepolia) cho một token.

    Cách hoạt động:
      1. Thiếu RPC_URL hoặc địa chỉ contract trong .env -> trả thông báo, không gọi mạng.
      2. Kết nối RPC (timeout 8 giây) và gọi getValuation(token) bằng .call(): đây là hàm view,
         chỉ đọc nên miễn phí, không cần ký giao dịch.
      3. Giá trên chuỗi lưu dạng số nguyên x 1e8 -> chia SCALE để về USD.
      4. Bắt mọi lỗi (mất mạng, token chưa từng được ghi giá -> contract revert...) và trả thông báo
         để app không bị sập.

    Trả về (giá USD hoặc None, thời điểm cập nhật Unix hoặc None, thông báo trạng thái).
    """
    if not RPC_URL or not CONTRACT_ADDRESS:
        return None, None, "Chưa cấu hình RPC_URL hoặc SEPOLIA_CONTRACT_ADDRESS trong tệp .env"
    try:
        from web3 import Web3

        w3 = Web3(Web3.HTTPProvider(RPC_URL, request_kwargs={"timeout": 8}))
        if not w3.is_connected():
            return None, None, "Không kết nối được tới RPC Sepolia"
        contract = w3.eth.contract(address=Web3.to_checksum_address(CONTRACT_ADDRESS), abi=ABI)
        raw_val, updated_at = contract.functions.getValuation(Web3.to_checksum_address(token_address)).call()
        return float(raw_val) / SCALE, int(updated_at), "OK"
    except Exception as exc:
        return None, None, f"Chưa đọc được dữ liệu on-chain ({exc})"


def style_verdict(val: object) -> str:
    """Trả chuỗi CSS tô màu ô "verdict" trong bảng kết quả: xanh lá = định giá thấp (rẻ),
    đỏ = định giá cao (đắt), xanh dương = hợp lý, xám = không đủ dữ liệu.
    Dùng với Styler.map của pandas, được gọi lần lượt cho từng ô.
    """
    s = str(val)
    if s == "Định giá thấp":
        return "background-color: rgba(34, 197, 94, 0.18); color: #16a34a; font-weight: 600;"
    if s == "Định giá cao":
        return "background-color: rgba(239, 68, 68, 0.18); color: #dc2626; font-weight: 600;"
    if s == "Hợp lý":
        return "background-color: rgba(59, 130, 246, 0.16); color: #2563eb; font-weight: 600;"
    return "color: #64748b;"


def style_flag(val: object) -> str:
    """Trả chuỗi CSS cho ô cờ cảnh báo (treasury_flag, risk_flag): "OK" màu xanh,
    ô trống/NaN màu xám nhạt, mọi nội dung cảnh báo khác màu cam đậm.
    """
    s = str(val) if pd.notna(val) else ""
    if s == "OK":
        return "color: #16a34a; font-weight: 600;"
    if s in ("", "nan"):
        return "color: #94a3b8;"
    return "color: #d97706; font-weight: 600;"


def format_usd_compact(val: object) -> str:
    """Định dạng số USD dạng rút gọn cho dễ đọc: >= 1 tỷ -> "$1.23B", >= 1 triệu -> "$4.56M",
    >= 1 nghìn -> "$7.8K", còn lại giữ 2 chữ số thập phân. Giá trị thiếu (NaN) -> "N/A".
    """
    if pd.isna(val):
        return "N/A"
    num = float(val)
    if abs(num) >= 1e9:
        return f"${num / 1e9:,.2f}B"
    if abs(num) >= 1e6:
        return f"${num / 1e6:,.2f}M"
    if abs(num) >= 1e3:
        return f"${num / 1e3:,.1f}K"
    return f"${num:,.2f}"


# Load data --------------------------------------------------------------------
results, snapshot_df, snapshot_name = load_all_data()
eval_df = pd.read_csv(EVAL_PATH) if EVAL_PATH.exists() else evaluate_results(results_path=RESULTS_PATH, out_path=EVAL_PATH)

snap_date = str(snapshot_df["date"].iloc[0]) if snapshot_df is not None and "date" in snapshot_df.columns else "N/A"
valid_count = int(results["price_fair"].notna().sum())
data_origin_label = "Dữ liệu thật (API)" if (RAW_DIR / snap_date / "coingecko.json").exists() else "Dữ liệu mẫu (Mock)"

# Hero Header ------------------------------------------------------------------
st.markdown(
    f"""
    <div class="hero-card" translate="no">
        <div class="hero-title">Công cụ Định giá Token Dựa trên Dữ liệu Thị trường &amp; On-Chain</div>
        <p class="hero-sub">
            Môn: <b>Chuỗi khối và công nghệ sổ cái phân tán (65KTPM)</b> &nbsp;|&nbsp;
            Đề tài R &nbsp;|&nbsp; Nhóm: <b>Nguyễn Văn Huỳnh, Ngô Đức Nam Khánh, Nguyễn Đình Kha, Lê Tuấn Khanh</b>
        </p>
        <div>
            <span class="pill">Dữ liệu ngày: {snap_date} ({snapshot_name or 'results.csv'})</span>
            <span class="pill">Nguồn: {data_origin_label}</span>
            <span class="pill">Mô hình: MC/TVL &amp; P/F (±{int(THRESHOLD * 100)}%)</span>
            <span class="pill">Đủ dữ liệu: {valid_count}/{len(results)} token</span>
            <span class="pill">Mạng đích: Ethereum Sepolia</span>
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Sidebar ----------------------------------------------------------------------
with st.sidebar:
    st.header("Điều khiển & Bộ lọc")
    sector_options = ["Tất cả"] + sorted(results["sector"].dropna().unique().tolist())
    selected_sector = st.selectbox("Lọc theo ngành:", sector_options, index=0)

    filtered_results = results if selected_sector == "Tất cả" else results[results["sector"] == selected_sector]
    token_list = filtered_results["token"].tolist()
    symbol = st.selectbox("Token mục tiêu:", token_list, index=0)
    row = results[results["token"] == symbol].iloc[0]

    snap_row = None
    if snapshot_df is not None and "token" in snapshot_df.columns:
        matched = snapshot_df[snapshot_df["token"] == symbol]
        if not matched.empty:
            snap_row = matched.iloc[0]

    st.divider()
    st.subheader(f"Hồ sơ {symbol}")
    st.markdown(f"- **Ngành:** `{row['sector']}`")
    st.markdown(f"- **Vốn hóa:** {format_usd_compact(row['market_cap'])}")
    st.markdown(f"- **TVL:** {format_usd_compact(row['tvl'])}")
    st.markdown(f"- **Phí năm (12T):** {format_usd_compact(row['fees_annual'])}")
    st.markdown(f"- **Thanh khoản Pool:** {format_usd_compact(row['liquidity_usd'])}")
    if snap_row is not None:
        st.markdown(f"- **Treasury thanh khoản:** {format_usd_compact(snap_row.get('treasury_usd'))}")
    st.caption("Địa chỉ ERC-20:")
    st.code(str(row["address"]), language="text")

    st.divider()
    st.subheader("Cập nhật dữ liệu")
    col_b1, col_b2 = st.columns(2)
    with col_b1:
        if st.button("API thật", width="stretch"):
            with st.spinner("Đang gọi CoinGecko, DefiLlama, GeckoTerminal..."):
                refresh_pipeline(use_mock=False)
            st.rerun()
    with col_b2:
        if st.button("Dữ liệu mẫu", width="stretch"):
            with st.spinner("Đang tạo dữ liệu mẫu..."):
                refresh_pipeline(use_mock=True)
            st.rerun()

    st.divider()
    st.caption(
        "**Quy ước mô hình:**\n"
        f"- Ngưỡng định giá: `±{int(THRESHOLD * 100)}%`\n"
        f"- Đối thủ tối thiểu: `MIN_PEERS = {MIN_PEERS}`\n"
        "- Cờ Treasury: `< 0.8` vốn hóa\n"
        "- Rủi ro: `liq < 1%`, `vol ∉ [0.5%, 100%]`, `circ < 30%`\n"
        "- *Chỉ phục vụ tham khảo, không phải khuyến nghị đầu tư.*"
    )

# Tabs -------------------------------------------------------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs(
    [
        "Tổng quan Định giá",
        "Sai số & Rủi ro (Ch.5)",
        "Khám phá Dữ liệu (EDA)",
        "Smart Contract Sepolia",
        "Kiến trúc & Thuyết trình",
    ]
)

# ==============================================================================
# TAB 1: TỔNG QUAN ĐỊNH GIÁ
# Hiển thị kết quả định giá của token đang chọn ở sidebar (biến "row"):
#   - 4 thẻ chỉ số: giá thị trường, giá hợp lý (+ % chênh lệch), kết luận ±20%, cờ rủi ro/Treasury.
#     fair_val tính ở đây cũng được dùng lại ở Tab 4.
#   - Biểu đồ trái: so sánh giá thị trường với giá từng mô hình.
#   - Biểu đồ phải: bội số MC/TVL và P/F của token so với trung vị các đối thủ cùng ngành
#     (trừ chính token). Giá trị <= 0 bị đổi thành NaN để loại bội số vô nghĩa (vd MKR có
#     market_cap = 0); chỉ tính trung vị khi có ít nhất MIN_PEERS đối thủ hợp lệ. Bảng được dựng
#     dạng "dài" (mỗi chỉ số 2 dòng: token vs trung vị ngành) để Plotly vẽ cột nhóm.
#   - Bảng results.csv có tô màu kết luận và nút tải về.
# ==============================================================================
with tab1:
    verdict_badge = {
        "Định giá thấp": "Định giá thấp",
        "Định giá cao": "Định giá cao",
        "Hợp lý": "Hợp lý",
        "Không đủ dữ liệu": "Không đủ dữ liệu",
    }.get(str(row["verdict"]), str(row["verdict"]))

    dev_pct = float(row["deviation"]) * 100.0 if pd.notna(row["deviation"]) else None
    fair_val = float(row["price_fair"]) if pd.notna(row["price_fair"]) else None
    treasury_txt = str(row["treasury_flag"]) if pd.notna(row["treasury_flag"]) and str(row["treasury_flag"]) else "Chưa có dữ liệu"

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Giá thị trường", f"${row['price_market']:,.4f}" if pd.notna(row["price_market"]) else "N/A")
    k2.metric(
        "Giá hợp lý (MC/TVL & P/F)",
        f"${fair_val:,.4f}" if fair_val is not None else "N/A",
        f"{dev_pct:+.2f}% so với thị giá" if dev_pct is not None else None,
    )
    k3.metric("Kết luận định giá", verdict_badge, help=f"Ngưỡng phân loại ±{int(THRESHOLD * 100)}%")
    k4.metric(
        "Cảnh báo Rủi ro",
        str(row["risk_flag"]),
        f"Treasury: {treasury_txt}",
        delta_color="off",
        delta_arrow="off",
    )

    st.markdown("---")
    c_left, c_right = st.columns(2)

    with c_left:
        st.subheader(f"So sánh các mức giá cho {symbol}")
        model_df = pd.DataFrame(
            {
                "Phương pháp": ["Giá thị trường", "Comparable (MC/TVL)", "Tỷ số P/F", "Giá hợp lý (Kết hợp)"],
                "Giá (USD)": [
                    row["price_market"],
                    row["model_comparable"],
                    row["model_pf"],
                    row["price_fair"],
                ],
            }
        ).dropna()
        if not model_df.empty:
            fig_m = px.bar(
                model_df,
                x="Phương pháp",
                y="Giá (USD)",
                color="Phương pháp",
                text=model_df["Giá (USD)"].map(lambda v: f"${v:,.4f}"),
                color_discrete_sequence=["#334155", "#f59e0b", "#10b981", "#2563eb"],
            )
            fig_m.update_traces(textposition="outside")
            fig_m.update_layout(
                showlegend=False,
                height=370,
                margin=dict(l=10, r=10, t=25, b=10),
                yaxis_title="USD",
                xaxis_title="",
            )
            st.plotly_chart(fig_m, width="stretch")
        else:
            st.info(f"{symbol} chưa đủ dữ liệu định giá.")

    with c_right:
        st.subheader(f"Bội số {symbol} so với đối thủ ngành {row['sector']}")
        valid_peers = results[(results["sector"] == row["sector"]) & (results["token"] != symbol)].copy()
        valid_peers["mc_tvl"] = pd.to_numeric(valid_peers["market_cap"], errors="coerce").where(lambda s: s > 0) / pd.to_numeric(valid_peers["tvl"], errors="coerce").where(lambda s: s > 0)
        valid_peers["mc_fees"] = pd.to_numeric(valid_peers["market_cap"], errors="coerce").where(lambda s: s > 0) / pd.to_numeric(valid_peers["fees_annual"], errors="coerce").where(lambda s: s > 0)

        tok_mcap = float(row["market_cap"]) if pd.notna(row["market_cap"]) and float(row["market_cap"]) > 0 else np.nan
        tok_tvl = float(row["tvl"]) if pd.notna(row["tvl"]) and float(row["tvl"]) > 0 else np.nan
        tok_fees = float(row["fees_annual"]) if pd.notna(row["fees_annual"]) and float(row["fees_annual"]) > 0 else np.nan

        tok_mctvl = tok_mcap / tok_tvl if pd.notna(tok_mcap) and pd.notna(tok_tvl) else np.nan
        tok_pf = tok_mcap / tok_fees if pd.notna(tok_mcap) and pd.notna(tok_fees) else np.nan
        peer_med_mctvl = valid_peers["mc_tvl"].dropna().median() if valid_peers["mc_tvl"].dropna().shape[0] >= MIN_PEERS else np.nan
        peer_med_pf = valid_peers["mc_fees"].dropna().median() if valid_peers["mc_fees"].dropna().shape[0] >= MIN_PEERS else np.nan

        comp_mult = pd.DataFrame(
            {
                "Chỉ số": ["MC/TVL", "MC/TVL", "P/F (MC/Fees)", "P/F (MC/Fees)"],
                "Đối tượng": [symbol, f"Trung vị ngành {row['sector']}", symbol, f"Trung vị ngành {row['sector']}"],
                "Giá trị": [tok_mctvl, peer_med_mctvl, tok_pf, peer_med_pf],
            }
        ).dropna()

        if not comp_mult.empty:
            fig_p = px.bar(
                comp_mult,
                x="Chỉ số",
                y="Giá trị",
                color="Đối tượng",
                barmode="group",
                text=comp_mult["Giá trị"].map(lambda v: f"{v:.2f}x"),
                color_discrete_sequence=["#2563eb", "#94a3b8"],
            )
            fig_p.update_traces(textposition="outside")
            fig_p.update_layout(
                height=370,
                margin=dict(l=10, r=10, t=25, b=10),
                legend_title="",
                yaxis_title="Bội số (x)",
                xaxis_title="",
            )
            st.plotly_chart(fig_p, width="stretch")
        else:
            st.warning(
                f"Ngành **{row['sector']}** hiện không đủ tối thiểu `{MIN_PEERS}` đối thủ hợp lệ "
                f"để tính trung vị chuẩn (ví dụ MKR có `market_cap = 0`)."
            )

    st.subheader("Bảng tổng hợp kết quả định giá (`results.csv`)")
    display_cols = [
        "token", "sector", "price_market", "model_comparable", "model_pf",
        "price_fair", "deviation", "verdict", "treasury_flag", "risk_flag",
    ]
    styled_df = (
        filtered_results[display_cols]
        .set_index("token")
        .style.format(
            {
                "price_market": "${:,.4f}",
                "model_comparable": "${:,.4f}",
                "model_pf": "${:,.4f}",
                "price_fair": "${:,.4f}",
                "deviation": "{:+.2%}",
            },
            na_rep="–",
        )
        .map(style_verdict, subset=["verdict"])
        .map(style_flag, subset=["treasury_flag", "risk_flag"])
    )
    st.dataframe(styled_df, width="stretch")
    st.download_button(
        "Tải kết quả định giá (results.csv)",
        results.to_csv(index=False).encode("utf-8"),
        file_name="results.csv",
        mime="text/csv",
    )

# ==============================================================================
# TAB 2: SAI SỐ & RỦI RO (CHƯƠNG 5)
# Phần trên: sai số tổng thể của giá kết hợp (compute_error_metrics trong evaluate.py) và bảng
# eval_summary.csv theo mô hình/ngành. Khi định dạng các cột, lambda dùng "f=fmt" để chốt giá trị
# fmt của vòng lặp hiện tại; thiếu nó, mọi lambda sẽ dùng fmt của vòng cuối.
# Phần dưới: 2 biểu đồ rủi ro theo % vốn hóa: thanh khoản (ngưỡng 1%) và khối lượng 24h (ngưỡng 0,5%).
# ==============================================================================
with tab2:
    st.subheader("Đánh giá sai số định lượng (Chương 5)")
    overall_err = compute_error_metrics(results["price_market"], results["price_fair"])
    e1, e2, e3, e4, e5 = st.columns(5)
    e1.metric("Token đánh giá", f"{overall_err['n']} / {len(results)}")
    e2.metric("MAE (Kết hợp)", f"${overall_err['MAE']:,.4f}" if pd.notna(overall_err["MAE"]) else "–")
    e3.metric("RMSE (Kết hợp)", f"${overall_err['RMSE']:,.4f}" if pd.notna(overall_err["RMSE"]) else "–")
    e4.metric("MAPE (%)", f"{overall_err['MAPE_%']:.2f}%" if pd.notna(overall_err["MAPE_%"]) else "–")
    e5.metric("MdAPE (%)", f"{overall_err['MdAPE_%']:.2f}%" if pd.notna(overall_err["MdAPE_%"]) else "–")

    st.markdown("**Bảng tổng hợp sai số theo từng mô hình và ngành (`reports/eval_summary.csv`)**")
    eval_display = eval_df.copy()
    for col, fmt in [("MAE", "${:,.4f}"), ("RMSE", "${:,.4f}"), ("MAPE_%", "{:.2f}%"), ("MdAPE_%", "{:.2f}%")]:
        if col in eval_display.columns:
            eval_display[col] = eval_display[col].map(lambda v, f=fmt: f.format(v) if pd.notna(v) else "–")
    eval_display = eval_display.rename(columns={"MAPE_%": "MAPE (%)", "MdAPE_%": "MdAPE (%)"})
    st.dataframe(eval_display, width="stretch", hide_index=True)

    r_left, r_right = st.columns(2)
    with r_left:
        st.markdown("**Độ sâu thanh khoản (`Liquidity / Market Cap`, ngưỡng 1%)**")
        risk_df = results.copy()
        mcap_pos = pd.to_numeric(risk_df["market_cap"], errors="coerce").where(lambda s: s > 0)
        risk_df["liq_pct"] = (pd.to_numeric(risk_df["liquidity_usd"], errors="coerce") / mcap_pos) * 100.0
        risk_df["vol_pct"] = (pd.to_numeric(risk_df["volume_24h"], errors="coerce") / mcap_pos) * 100.0

        fig_liq = px.bar(
            risk_df.dropna(subset=["liq_pct"]),
            x="token",
            y="liq_pct",
            color="sector",
            text=risk_df.dropna(subset=["liq_pct"])["liq_pct"].map(lambda v: f"{v:.2f}%"),
        )
        fig_liq.add_hline(y=1.0, line_dash="dash", line_color="red", annotation_text="Ngưỡng tối thiểu 1%")
        fig_liq.update_traces(textposition="outside")
        fig_liq.update_layout(height=360, margin=dict(l=10, r=10, t=25, b=10), yaxis_title="Tỷ lệ (%)", xaxis_title="")
        st.plotly_chart(fig_liq, width="stretch")

    with r_right:
        st.markdown("**Tỷ lệ quay vòng 24h (`Volume 24h / Market Cap`, ngưỡng 0,5%–100%)**")
        fig_vol = px.bar(
            risk_df.dropna(subset=["vol_pct"]),
            x="token",
            y="vol_pct",
            color="sector",
            text=risk_df.dropna(subset=["vol_pct"])["vol_pct"].map(lambda v: f"{v:.2f}%"),
        )
        fig_vol.add_hline(y=0.5, line_dash="dash", line_color="red", annotation_text="Ngưỡng dưới 0,5%")
        fig_vol.update_traces(textposition="outside")
        fig_vol.update_layout(height=360, margin=dict(l=10, r=10, t=25, b=10), yaxis_title="Tỷ lệ (%)", xaxis_title="")
        st.plotly_chart(fig_vol, width="stretch")

# ==============================================================================
# TAB 3: KHÁM PHÁ DỮ LIỆU (EDA)
# Dùng melt chuyển bảng "rộng" (mỗi chỉ số 1 cột) sang "dài" (mỗi dòng = token + tên chỉ số + giá trị),
# dạng Plotly cần để vẽ nhiều chỉ số thành cột nhóm khác màu. Bỏ giá trị <= 0 vì thang log không biểu
# diễn được 0 hoặc số âm. Bên dưới hiển thị dữ liệu thô của snapshot mới nhất kèm nút tải về.
# ==============================================================================
with tab3:
    st.subheader("Phân tích Khám phá Dữ liệu (Mục 3.5)")
    eda_df = results.copy()
    eda_long = eda_df.melt(
        id_vars=["token", "sector"],
        value_vars=["market_cap", "tvl", "fees_annual", "liquidity_usd"],
        var_name="Chỉ số",
        value_name="USD",
    ).dropna()
    eda_long["USD"] = pd.to_numeric(eda_long["USD"], errors="coerce")
    eda_long = eda_long[eda_long["USD"] > 0]
    label_map = {
        "market_cap": "Vốn hóa (Market Cap)",
        "tvl": "TVL",
        "fees_annual": "Phí năm (12T)",
        "liquidity_usd": "Thanh khoản Pool",
    }
    eda_long["Chỉ số"] = eda_long["Chỉ số"].map(label_map)

    fig_eda = px.bar(
        eda_long,
        x="token",
        y="USD",
        color="Chỉ số",
        barmode="group",
        log_y=True,
        title="So sánh quy mô Vốn hóa, TVL, Phí năm và Thanh khoản Pool (Thang Log)",
    )
    fig_eda.update_layout(height=410, margin=dict(l=10, r=10, t=40, b=10), xaxis_title="")
    st.plotly_chart(fig_eda, width="stretch")

    if snapshot_df is not None:
        st.markdown(f"**Dữ liệu thô từ ảnh chụp `{snapshot_name}`**")
        st.dataframe(snapshot_df, width="stretch")
        st.download_button(
            f"Tải {snapshot_name}",
            snapshot_df.to_csv(index=False).encode("utf-8"),
            file_name=snapshot_name,
            mime="text/csv",
        )

# ==============================================================================
# TAB 4: SMART CONTRACT SEPOLIA
# Bên trái: thông tin contract và giá trị sẽ ghi lên chuỗi cho token đang chọn. Solidity không có số
# thực nên giá được lưu dạng USD x 1e8 (số nguyên). Nút "Đọc giá on-chain" gọi read_onchain_valuation.
# Bên phải: dry-run publish_valuations, chỉ tính giá trị uint256 sẽ gửi, không gửi giao dịch thật.
# Cuối tab: lịch sử giao dịch đã ghi thật (data/tx_log.csv) nếu có.
# ==============================================================================
with tab4:
    st.subheader("Tích hợp Smart Contract trên Ethereum Sepolia")
    sc_left, sc_right = st.columns([1.2, 1])

    onchain_val = int(round(fair_val * 1e8)) if fair_val is not None else 0
    with sc_left:
        st.code(
            "\n".join(
                [
                    f"Contract Address : {CONTRACT_ADDRESS or '(chưa deploy / chưa cấu hình SEPOLIA_CONTRACT_ADDRESS)'}",
                    "Network          : Ethereum Sepolia (chainId 11155111)",
                    f"Target Token     : {symbol} ({row['address']})",
                    f"Fair Value (USD) : {fair_val:.4f}" if fair_val is not None else "Fair Value (USD) : N/A",
                    f"On-chain uint256 : {onchain_val}  (scale 1e8)",
                    "Write Function   : setValuation(address token, uint256 value)",
                    "Read Function    : getValuation(address token) -> (value, updatedAt)",
                ]
            ),
            language="text",
        )
        if CONTRACT_ADDRESS:
            st.markdown(f"[Xem hợp đồng trên Sepolia Etherscan](https://sepolia.etherscan.io/address/{CONTRACT_ADDRESS})")
        else:
            st.info("Chưa cấu hình `SEPOLIA_CONTRACT_ADDRESS` trong `.env` (contract chưa được deploy lên testnet).")

        if st.button(f"Đọc giá on-chain cho {symbol} (getValuation)"):
            chain_usd, updated_ts, status_msg = read_onchain_valuation(str(row["address"]))
            if chain_usd is not None:
                st.success(f"Giá on-chain của {symbol}: **${chain_usd:,.4f} USD** (updatedAt={updated_ts})")
            else:
                st.info(status_msg)

    with sc_right:
        st.markdown("**Mô phỏng chuẩn hóa dữ liệu đẩy lên chuỗi (`publish.py --dry-run`)**")
        if st.button("Chạy mô phỏng Dry-Run toàn bộ token hợp lệ"):
            dry_df = publish_valuations(results_path=RESULTS_PATH, dry_run=True)
            st.dataframe(dry_df, width="stretch")

    if TX_LOG_PATH.exists():
        st.markdown("**Lịch sử giao dịch đã xác nhận trên Sepolia (`data/tx_log.csv`)**")
        st.dataframe(pd.read_csv(TX_LOG_PATH), width="stretch")

# ==============================================================================
# TAB 5: KIẾN TRÚC & THUYẾT TRÌNH
# ==============================================================================
with tab5:
    st.subheader("Kiến trúc Hệ thống & Phân công Nhóm (Phục vụ Thuyết trình)")
    st.markdown(
        """
        **1. Luồng xử lý dữ liệu & Kiến trúc hệ thống:**
        ```text
        [CoinGecko + DefiLlama + GeckoTerminal]
                        │
                        ▼
           collect.py + treasury.py   ──▶  data/raw/snapshot_YYYY-MM-DD.csv
                        │
                        ▼
                  valuation.py        ──▶  results.csv (18 cột chuẩn)
                   ├── evaluate.py    ──▶  reports/eval_summary.csv (MAE, RMSE, MAPE, MdAPE)
                   ├── charts.py      ──▶  reports/figures/ (Hình 3.1, 5.1, 5.2)
                   └── publish.py     ──▶  TokenValuation.sol (Sepolia) ──▶ app.py (Dashboard)
        ```
        """
    )

    c_f1, c_f2 = st.columns(2)
    with c_f1:
        st.markdown("**2. Công thức định giá cốt lõi (Mục 4.2)**")
        st.latex(r"V_i = m_i \times \mathrm{TVL}_i, \qquad P_i(\mathrm{MC/TVL}) = P_i \times \frac{V_i}{\mathrm{MC}_i}")
        st.latex(r"V_i = f_i \times F_i, \qquad P_i(\mathrm{P/F}) = P_i \times \frac{V_i}{\mathrm{MC}_i}")
        st.latex(r"P_i(\mathrm{fair}) = \frac{1}{|M_i|} \sum_{m \in M_i} P_i(m), \qquad D_i = \frac{P_i(\mathrm{fair})}{P_i} - 1")
    with c_f2:
        st.markdown("**3. Phân công thành viên trong nhóm**")
        team_df = pd.DataFrame(
            [
                {"Thành viên": "Nguyễn Văn Huỳnh", "Vai trò": "Code lõi & Quản lý repo", "File phụ trách": "tokens.csv, collect.py, valuation.py, README.md", "Báo cáo": "Mục 3.1–3.4, 4.1, Chương 6, Phụ lục A.1"},
                {"Thành viên": "Ngô Đức Nam Khánh", "Vai trò": "Smart Contract & Giao diện", "File phụ trách": "TokenValuation.sol, publish.py, app.py", "Báo cáo": "Mục 3.5, 4.3, 4.4, 5.1, Phụ lục A.2 & B"},
                {"Thành viên": "Nguyễn Đình Kha", "Vai trò": "Phân tích & Kiểm thử", "File phụ trách": "treasury.py, test_valuation_rules.py", "Báo cáo": "Chương 1, Mục 2.1–2.4, Mục 4.2"},
                {"Thành viên": "Lê Tuấn Khanh", "Vai trò": "Phân tích & Đánh giá", "File phụ trách": "evaluate.py, charts.py", "Báo cáo": "Mục 2.5–2.7, Mục 5.2–5.4, Gộp TLTK"},
            ]
        )
        st.dataframe(team_df, width="stretch", hide_index=True)
