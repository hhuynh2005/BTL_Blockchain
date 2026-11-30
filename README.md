# Công cụ Định giá Token Dựa trên Dữ liệu Thị trường (Đề tài R)

**Môn học:** Chuỗi khối và công nghệ sổ cái phân tán (65KTPM)  
**Nhóm thực hiện:** Huỳnh, Khanh, Kha, Nam Khánh

## 1. Cấu trúc dự án

```text
├── data/
│   ├── tokens.csv              # Danh sách token, ngành và địa chỉ trên Sepolia
│   ├── market_data.csv         # Dữ liệu giá, vốn hóa, volume, TVL (sinh bởi collect.py)
│   └── results.csv             # Kết quả định giá (sinh bởi valuation.py)
├── contract/
│   └── TokenValuation.sol      # Smart contract lưu giá trị hợp lý trên Ethereum Sepolia
├── collect.py                  # Thu thập dữ liệu từ CoinGecko & DefiLlama
├── valuation.py                # Tính giá hợp lý theo MC/TVL, NVT và tổng hợp
├── publish.py                  # Ghi kết quả định giá lên Sepolia Testnet
├── app.py                      # Giao diện Streamlit hiển thị kết quả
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
