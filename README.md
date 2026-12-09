# Công cụ Định giá Token Dựa trên Dữ liệu Thị trường (Đề tài R)

**Môn học:** Chuỗi khối và công nghệ sổ cái phân tán (65KTPM)  
**Nhóm thực hiện:** Nguyễn Văn Huỳnh, Ngô Đức Nam Khánh, Nguyễn Đình Kha, Lê Tuấn Khanh

---

## 1. Phân công công việc nhóm

### 1.1. Phân công xây dựng mã nguồn và kiểm thử

| Thành viên | Nhiệm vụ kỹ thuật | Tệp phụ trách | Chức năng chính |
|---|---|---|---|
| **Nguyễn Văn Huỳnh** | Thu thập dữ liệu, mô hình định giá & quản lý repo | `data/tokens.csv`, `collect.py`, `valuation.py`, `tests/test_core.py`, `README.md` | Thu thập API (CoinGecko, DefiLlama, GeckoTerminal), tính giá hợp lý theo `MC/TVL`, `P/F`, gắn cờ rủi ro và xuất `results.csv` |
| **Ngô Đức Nam Khánh** | Smart contract, triển khai chuỗi & giao diện | `contract/TokenValuation.sol`, `contract/TokenValuation.json`, `deploy.py`, `publish.py`, `app.py` | Biên dịch và deploy hợp đồng lên Sepolia, ghi/đọc `setValuation`/`getValuation`, xây dựng giao diện Streamlit 5 tab |
| **Nguyễn Đình Kha** | Dữ liệu Treasury, kiểm thử & tự động hóa lịch | `treasury.py`, `tests/test_valuation_rules.py`, `tests/test_contract.py`, `.github/workflows/daily-collect.yml` | Thu thập Treasury thanh khoản từ DefiLlama (loại trừ `OwnTokens`), kiểm thử quy tắc định giá, kiểm thử hợp đồng trên EVM cục bộ và cấu hình lịch thu thập `00:00 UTC` |
| **Lê Tuấn Khanh** | Đánh giá sai số & trực quan hóa biểu đồ | `evaluate.py`, `charts.py` | Tính `MAE`, `RMSE`, `MAPE`, `MdAPE` theo mô hình và ngành (`reports/eval_summary.csv`), xuất biểu đồ phân tích EDA và Chương 5 |

### 1.2. Phân công viết báo cáo và bàn giao dữ liệu

| Thành viên | Nội dung báo cáo phụ trách | Dữ liệu bàn giao |
|---|---|---|
| **Nguyễn Đình Kha** | Mục 1.1–1.3 (Mở đầu), Mục 2.1–2.4 (Blockchain, Token, So sánh, P/F, Treasury), Mục 4.2 (Thiết kế mô hình), Phụ lục A.3 | Bàn giao danh sách token, ngành và công thức định giá cho Huỳnh |
| **Lê Tuấn Khanh** | Mục 2.5–2.7 (Thanh khoản, Thao túng giá, Oracle), Mục 5.2–5.4 (So sánh, Sai số, Hạn chế), Gộp Tài liệu tham khảo, Phụ lục A.3 | Nhận `results.csv` từ Huỳnh để tổng hợp bảng sai số và phân tích Chương 5 |
| **Nguyễn Văn Huỳnh** | Mục 3.1–3.4 (Dữ liệu, code thu thập, tiền xử lý), Mục 4.1 (Yêu cầu & Kiến trúc), Chương 6 (Kết luận), Phụ lục A.1 | Bàn giao `results.csv` cho Nam Khánh và Khanh |
| **Ngô Đức Nam Khánh** | Mục 3.5 (EDA), Mục 4.3–4.4 (Cài đặt & Giao diện), Mục 5.1 (Thiết lập thử nghiệm), Phụ lục A.2 & B | Bàn giao địa chỉ contract, hash giao dịch Sepolia và ảnh giao diện |

---

## 2. Mô tả chi tiết mã nguồn dự án

### 2.1. Luồng xử lý dữ liệu
```text
data/tokens.csv
   │
   ▼
collect.py ──▶ data/raw/snapshot_YYYY-MM-DD.csv   (CoinGecko, DefiLlama TVL/Fees, GeckoTerminal)
   │
   ▼
treasury.py ──▶ cập nhật cột treasury_usd         (DefiLlama /treasury/{slug}, bỏ OwnTokens)
   │
   ▼
valuation.py ──▶ results.csv (18 cột chuẩn)       (MC/TVL, P/F, giá hợp lý, verdict, risk_flag)
   ├──▶ evaluate.py ──▶ reports/eval_summary.csv  (MAE, RMSE, MAPE, MdAPE theo mô hình & ngành)
   ├──▶ charts.py   ──▶ reports/figures/          (fig_3_1_eda.png, fig_5_1_valuation.png, fig_5_2_risk.png)
   ├──▶ publish.py  ──▶ TokenValuation.sol        (Sepolia setValuation/getValuation -> data/tx_log.csv)
   └──▶ app.py      ──▶ Dashboard Streamlit 5 tab (trực quan hóa, phân tích đối thủ & tra cứu chuỗi)
```

### 2.2. Giải thích từng tệp trong kho mã nguồn

- **`data/tokens.csv`**: Danh mục 7 token ERC-20 trên Ethereum chia làm 2 ngành (`DEX`: `UNI`, `CRV`, `SUSHI`, `BAL`; `Cho vay`: `AAVE`, `COMP`, `MKR`), chứa mã định danh API (`gecko_id`, `llama_slug`), địa chỉ hợp đồng (`address`) và giá trị `treasury_usd`.
- **`collect.py`**: Thu thập dữ liệu thị trường từ CoinGecko (`/coins/markets`), TVL và phí năm từ DefiLlama (`/tvl/{slug}`, `/summary/fees/{slug}`), thanh khoản pool lớn nhất từ GeckoTerminal (`/pools`). Áp dụng cơ chế `_throttle()` bảo đảm giãn cách tối thiểu `2,5 giây` giữa mọi lời gọi API, thử lại tối đa `3` lần khi lỗi, lưu cache CoinGecko theo ngày tại `data/raw/YYYY-MM-DD/coingecko.json`, và hỗ trợ `--mock` để kiểm thử ngoại tuyến.
- **`treasury.py`**: Truy vấn `/treasury/{slug}` của DefiLlama, tính tổng tài sản thanh khoản (loại trừ `OwnTokens`, `staking`, `pool2`), giữ nguyên giá trị cũ nếu API lỗi, rồi đồng bộ `treasury_usd` vào `data/tokens.csv` và tệp `snapshot_*.csv` mới nhất.
- **`valuation.py`**: Thực hiện định giá so sánh tương đối theo hai phương pháp `MC/TVL` và `P/F` dựa trên trung vị các đối thủ cùng ngành (`MIN_PEERS = 2`, loại trừ chính token mục tiêu). Tính trung bình cộng `price_fair`, độ lệch `deviation`, phân loại tín hiệu (`±20%`), gắn cờ `treasury_flag` (`< 0.8`) và `risk_flag` (khối lượng bất thường, thanh khoản thấp `< 1%`, tỷ lệ lưu hành thấp `< 30%`, thiếu dữ liệu), xuất ra `results.csv`.
- **`evaluate.py`**: Đọc `results.csv`, tính `MAE`, `RMSE`, `MAPE (%)` và `MdAPE (%)` tách riêng cho từng mô hình (`MC/TVL`, `P/F`, `Kết hợp`) trên toàn bộ mẫu hợp lệ và theo từng ngành, lưu ra `reports/eval_summary.csv`.
- **`charts.py`**: Sinh bộ 3 biểu đồ chuẩn báo cáo vào `reports/figures/` (`fig_3_1_eda.png`, `fig_5_1_valuation.png`, `fig_5_2_risk.png`).
- **`contract/TokenValuation.sol` & `contract/TokenValuation.json`**: Hợp đồng thông minh viết bằng Solidity `^0.8.20` (cùng artifact ABI + bytecode biên dịch sẵn), lưu giá trị hợp lý theo chuẩn 8 chữ số thập phân (`× 10^8`), phân quyền cập nhật qua `onlyOracle`, hỗ trợ cập nhật lô (`setValuationBatch`), sự kiện `ValuationUpdated` và hàm kiểm tra độ cũ dữ liệu `isValuationStale`.
- **`deploy.py`**: Biên dịch lại hợp đồng (`--compile`), chạy thử trên EVM cục bộ (`--local`) hoặc triển khai lên Sepolia Testnet và ghi địa chỉ + mã hash vào `data/deploy_log.csv`.
- **`publish.py`**: Đọc `results.csv`, kiểm tra đúng mạng Sepolia (`chainId = 11155111`), quy đổi `price_fair` sang `uint256`, gọi `setValuation()`, xác minh lại bằng `getValuation()` và ghi nối tiếp nhật ký giao dịch vào `data/tx_log.csv` (có `--dry-run` để mô phỏng không tốn gas).
- **`app.py`**: Giao diện web Streamlit gồm 5 tab (*Tổng quan Định giá*, *Sai số & Rủi ro*, *Khám phá Dữ liệu EDA*, *Smart Contract Sepolia*, *Kiến trúc & Thuyết trình*), cho phép cập nhật dữ liệu API trực tiếp, xem đối chiếu trung vị ngành, chạy mô phỏng dry-run và đọc giá on-chain.
- **`.github/workflows/daily-collect.yml`**: GitHub Actions tự động chạy `python collect.py` vào `00:00 UTC` hằng ngày và lưu ảnh chụp mới vào `data/raw/`.
- **`tests/`**: Gồm `test_core.py` (kiểm thử pipeline, ví dụ số TKX, giãn cách API), `test_valuation_rules.py` (kiểm thử Treasury, thiếu đối thủ, evaluate/charts) và `test_contract.py` (kiểm thử hợp đồng thông minh trên EVM cục bộ).

---

## 3. Cài đặt

```bash
pip install -r requirements.txt
cp .env.example .env   # Điền RPC_URL, PRIVATE_KEY (ví Sepolia có testnet ETH); SEPOLIA_CONTRACT_ADDRESS điền sau khi deploy
```

### Thu thập tự động hằng ngày
Workflow `.github/workflows/daily-collect.yml` chạy `collect.py` lúc **00:00 UTC** mỗi ngày trên GitHub Actions và lưu ảnh chụp mới vào `data/raw/` (không làm thay đổi `results.csv` đã chốt cho Chương 5). Có thể kích hoạt thủ công tại *Actions → Thu thập dữ liệu hằng ngày → Run workflow*.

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

# Bước 5: Deploy smart contract (một lần), rồi điền địa chỉ in ra vào SEPOLIA_CONTRACT_ADDRESS trong .env
python deploy.py --local     # Thử trên EVM cục bộ, không tốn ETH
python deploy.py             # Deploy lên Sepolia, lưu địa chỉ & hash vào data/deploy_log.csv
# (Nếu sửa TokenValuation.sol: biên dịch lại bằng python deploy.py --compile, cần Node.js)

# Bước 6: Kiểm tra thử hoặc ghi kết quả lên Sepolia Testnet
python publish.py --dry-run
python publish.py --token UNI

# Bước 7: Mở giao diện dashboard
streamlit run app.py
```

---

## 5. Kiểm thử

```bash
python -m pytest -v
```
*(Lưu ý: `tests/test_contract.py` yêu cầu `pip install "web3[tester]>=7.0.0"` để chạy EVM cục bộ.)*
