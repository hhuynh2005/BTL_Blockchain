# Công cụ Định giá Token Dựa trên Dữ liệu Thị trường (Đề tài R)

**Môn học:** Chuỗi khối và công nghệ sổ cái phân tán (65KTPM)  
**Nhóm thực hiện:** Huỳnh, Khanh, Kha, Nam Khánh

## 1. Cấu trúc dự án

```text
├── data/
│   ├── tokens.csv              # BTC, ETH, SOL: id nguồn dữ liệu và địa chỉ tham chiếu làm khóa on-chain
│   ├── raw/<SYMBOL>.csv        # Dữ liệu thô theo token (sinh bởi collect.py)
│   ├── market_data.csv         # Dữ liệu ngày đã làm sạch (sinh bởi collect.py)
│   ├── history.csv             # Giá hợp lý theo ngày của 4 mô hình + tổng hợp (valuation.py)
│   ├── results.csv             # Kết quả ngày mới nhất (valuation.py)
│   └── evaluation.csv          # MAE, RMSE, MAPE trên giai đoạn kiểm tra (valuation.py)
├── contract/TokenValuation.sol # Smart contract lưu giá trị hợp lý trên Ethereum Sepolia
├── collect.py                  # Thu thập (CoinGecko, Coin Metrics, DefiLlama) + tiền xử lý
├── valuation.py                # NVT, Metcalfe, dòng thu nhập, so sánh đối thủ + trọng số + sai số
├── publish.py                  # Ghi kết quả định giá lên Sepolia Testnet
├── app.py                      # Giao diện Streamlit (chọn token và khoảng thời gian)
├── requirements.txt
└── .env.example
```

Lưu ý: dữ liệu mẫu (`--mock` hoặc khi API lỗi) là chuỗi tổng hợp, không phải thị trường thật; cột `source` ghi rõ `live`/`sample`.
Địa chỉ trong `tokens.csv` (WBTC, WETH, wSOL) là địa chỉ tham chiếu mainnet dùng làm khóa trong contract, không phải token deploy trên Sepolia.
Mô hình dòng thu nhập dùng giả định r = 15%, g = 5% (`valuation.py`).

## 2. Cài đặt

```bash
pip install -r requirements.txt
cp .env.example .env   # Điền RPC_URL, PRIVATE_KEY, SEPOLIA_CONTRACT_ADDRESS nếu ghi lên Sepolia
```

## 3. Hướng dẫn chạy

```bash
# Bước 1: Thu thập dữ liệu thị trường (thêm --mock nếu chạy offline)
python collect.py

# Bước 2: Tính giá trị hợp lý và xuất data/results.csv
python valuation.py

# Bước 3: Kiểm tra thử hoặc ghi kết quả lên Sepolia Testnet
python publish.py --dry-run
python publish.py --token UNI

# Bước 4: Mở giao diện dashboard
streamlit run app.py
```

## 4. Kiểm thử

```bash
pytest -v
```
