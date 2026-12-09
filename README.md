# Công cụ Định giá Token Dựa trên Dữ liệu Thị trường (Đề tài R)

**Môn học:** Chuỗi khối và công nghệ sổ cái phân tán (65KTPM)  
**Nhóm thực hiện:** Nguyễn Văn Huỳnh, Ngô Đức Nam Khánh, Nguyễn Đình Kha, Lê Tuấn Khanh

---

## 1. Phân công công việc nhóm

### 1.1. Phân công Code & Sản phẩm kỹ thuật

| Thành viên | Vai trò chính | File phụ trách | Luồng dữ liệu / Chức năng |
|---|---|---|---|
| **Nguyễn Văn Huỳnh** | Code lõi (dữ liệu & mô hình) + Quản lý repo | `data/tokens.csv`, `collect.py`, `valuation.py`, `README.md` | Thu thập API (CoinGecko, DefiLlama, GeckoTerminal), tính `MC/TVL`, `P/F`, cờ rủi ro, xuất `results.csv` |
| **Ngô Đức Nam Khánh** | Code smart contract & giao diện | `contract/TokenValuation.sol`, `publish.py`, `app.py` | Smart contract trên Sepolia, ghi/đọc `setValuation`/`getValuation`, giao diện Streamlit |
| **Nguyễn Đình Kha** | Phân tích + Bổ trợ đầu vào & kiểm thử | `treasury.py`, `tests/test_valuation_rules.py` | Lấy giá trị Treasury thanh khoản (loại trừ `OwnTokens`), kiểm thử các luật định giá & edge cases |
| **Lê Tuấn Khanh** | Phân tích + Đánh giá sai số & biểu đồ | `evaluate.py`, `charts.py` | Tính `MAE`, `RMSE`, `MAPE`, `MdAPE` theo mô hình/ngành (`reports/eval_summary.csv`) và xuất biểu đồ EDA/Chương 5 |

### 1.2. Phân công Báo cáo & Bàn giao dữ liệu

| Thành viên | Mục báo cáo phụ trách | Dữ liệu bàn giao |
|---|---|---|
| **Nguyễn Đình Kha** | Mục 1.1–1.3 (Mở đầu), Mục 2.1–2.4 (Blockchain, Token, So sánh, P/F, Treasury), Mục 4.2 (Thiết kế mô hình) | Gửi danh sách token, ngành, công thức cho Huỳnh |
| **Lê Tuấn Khanh** | Mục 2.5–2.7 (Thanh khoản, Thao túng giá, Oracle), Mục 5.2–5.4 (So sánh, Sai số, Hạn chế), Gộp Tài liệu tham khảo | Nhận `results.csv` từ Huỳnh để phân tích Chương 5 |
| **Nguyễn Văn Huỳnh** | Mục 3.1–3.4 (Dữ liệu, code thu thập, tiền xử lý), Mục 4.1 (Yêu cầu & Kiến trúc), Chương 6 (Kết luận), Phụ lục A.1 | Bàn giao `results.csv` cho Nam Khánh & Khanh |
| **Ngô Đức Nam Khánh** | Mục 3.5 (EDA), Mục 4.3–4.4 (Cài đặt & Giao diện), Mục 5.1 (Thiết lập thử nghiệm), Phụ lục A.2 & B | Bàn giao địa chỉ contract, hash giao dịch Sepolia, ảnh dashboard |

---

## 2. Cấu trúc dự án

```text
├── data/
│   ├── tokens.csv                  # Danh sách 7 token (DEX, Cho vay), địa chỉ ERC-20, treasury_usd
│   ├── raw/
│   │   ├── YYYY-MM-DD/coingecko.json   # Cache phản hồi CoinGecko theo ngày
│   │   └── snapshot_YYYY-MM-DD.csv     # Ảnh chụp dữ liệu thô theo ngày
│   └── tx_log.csv                  # Lịch sử giao dịch ghi lên Sepolia (sinh bởi publish.py)
├── results.csv                     # Kết quả định giá, kết luận và cờ cảnh báo (18 cột)
├── reports/
│   ├── eval_summary.csv            # Bảng tổng hợp MAE, RMSE, MAPE, MdAPE (sinh bởi evaluate.py)
│   └── figures/                    # Biểu đồ EDA & Chương 5 (sinh bởi charts.py)
├── contract/
│   └── TokenValuation.sol          # Smart contract lưu giá trị hợp lý trên Ethereum Sepolia
├── collect.py                      # Thu thập CoinGecko, DefiLlama & GeckoTerminal (Huỳnh)
├── treasury.py                     # Thu thập Treasury thanh khoản từ DefiLlama (Kha)
├── valuation.py                    # Định giá MC/TVL, P/F, Treasury & risk_flag (Huỳnh)
├── evaluate.py                     # Tính bảng sai số MAE, RMSE, MAPE, MdAPE (Khanh)
├── charts.py                       # Vẽ biểu đồ phân tích EDA & Chương 5 (Khanh)
├── publish.py                      # Ghi kết quả định giá lên Sepolia Testnet (Nam Khánh)
├── app.py                          # Giao diện Streamlit hiển thị & kiểm tra chuỗi (Nam Khánh)
├── tests/
│   ├── test_core.py                # Kiểm thử pipeline chính & ví dụ TKX (Huỳnh)
│   └── test_valuation_rules.py     # Kiểm thử luật định giá, Treasury & đánh giá (Kha)
├── requirements.txt
└── .env.example
```

---

## 3. Cài đặt

```bash
pip install -r requirements.txt
cp .env.example .env   # Điền RPC_URL, PRIVATE_KEY, SEPOLIA_CONTRACT_ADDRESS nếu ghi lên Sepolia
```

---

## 4. Hướng dẫn chạy toàn bộ luồng

```bash
# Bước 1: Thu thập dữ liệu thị trường (thêm --mock nếu chạy offline)
python collect.py

# Bước 2: Cập nhật giá trị Treasury thanh khoản từ DefiLlama (tùy chọn --mock)
python treasury.py

# Bước 3: Tính giá trị hợp lý, kết luận và cờ cảnh báo -> xuất results.csv
python valuation.py

# Bước 4: Tính bảng sai số chi tiết (reports/eval_summary.csv) và vẽ biểu đồ (reports/figures/)
python evaluate.py
python charts.py

# Bước 5: Kiểm tra thử hoặc ghi kết quả lên Sepolia Testnet
python publish.py --dry-run
python publish.py --token UNI

# Bước 6: Mở giao diện dashboard
streamlit run app.py
```

---

## 5. Kiểm thử

```bash
python -m pytest -v
```
