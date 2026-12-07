# Công cụ Định giá Token Dựa trên Dữ liệu Thị trường (Đề tài R)

**Môn học:** Chuỗi khối và công nghệ sổ cái phân tán (65KTPM)  
**Nhóm thực hiện:** Nguyễn Văn Huỳnh, Ngô Đức Nam Khánh, Nguyễn Đình Kha, Lê Tuấn Khanh

## 1. Cấu trúc dự án

```text
├── data/
│   ├── tokens.csv                  # Danh sách 7 token (DEX, Cho vay) và địa chỉ ERC-20
│   ├── raw/
│   │   ├── YYYY-MM-DD/coingecko.json   # Cache phản hồi CoinGecko theo ngày
│   │   └── snapshot_YYYY-MM-DD.csv     # Ảnh chụp dữ liệu thô theo ngày
│   └── tx_log.csv                  # Lịch sử giao dịch ghi lên Sepolia (sinh bởi publish.py)
├── results.csv                     # Kết quả định giá, kết luận và cờ cảnh báo (sinh bởi valuation.py)
├── contract/
│   └── TokenValuation.sol          # Smart contract lưu giá trị hợp lý trên Ethereum Sepolia
├── collect.py                      # Thu thập dữ liệu từ CoinGecko, DefiLlama & GeckoTerminal
├── valuation.py                    # Tính giá hợp lý theo MC/TVL, tỷ số P/F, Treasury & risk_flag
├── publish.py                      # Ghi kết quả định giá lên Sepolia Testnet
├── app.py                          # Giao diện Streamlit hiển thị kết quả
├── tests/
│   └── test_core.py                # Unit test kiểm thử pipeline và ví dụ TKX
├── requirements.txt
└── .env.example
```

## 2. Cài đặt

```bash
pip install -r requirements.txt
cp .env.example .env   # Điền RPC_URL, PRIVATE_KEY, SEPOLIA_CONTRACT_ADDRESS nếu ghi lên Sepolia
```

## 3. Hướng dẫn chạy

```bash
# Bước 1: Thu thập dữ liệu thị trường (thêm --mock nếu chạy offline)
python collect.py

# Bước 2: Tính giá trị hợp lý và xuất results.csv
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
