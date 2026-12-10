# Nội dung dán vào báo cáo

## Bảng 4.5 – dòng "Địa chỉ & Hash Sepolia thật"

Thay placeholder "[Nam Khánh cập nhật từ data/deploy_log.csv ...]" bằng:

Hợp đồng TokenValuation triển khai trên Ethereum Sepolia (chainId 11155111) ngày 10/12/2026.
- Địa chỉ hợp đồng: 0x588DFBdBbDf2816D6b85612E6aA3d222F8D5A15c
- Tx triển khai: 0x5553deb157cac73c0bba090c24d48a2d48cafa82926d4c97f695d3e1d33f48fa
- Ví triển khai: 0xbd47A989a4168CB1ef787868264a05042845328d
- Tx setValuation (đều confirmed, đã kiểm tra lại bằng getValuation):
  - UNI (324452917 = 3.2445 USD): 0x223668330044e328d7aae5f9d455b64d8c4fac37e7710ca63bb7187153fd0997
  - CRV (19133842 = 0.1913 USD): 0x28964794386261d5f8df4f753d50534719712dc7e4692b86f3c341dd891a505a
  - SUSHI (10081109 = 0.1008 USD): 0xb7c287b6e24efd6ebaa1df1d402b28faaa8e9c1d0a5bfee106534a2f7416c849
  - BAL (16112698 = 0.1611 USD): 0x8b22a9c37302c926c5ca8e4bb956c8013964bcb7ccec17e3f8fd28f6e4993356
- Etherscan: https://sepolia.etherscan.io/address/0x588DFBdBbDf2816D6b85612E6aA3d222F8D5A15c

Nguồn: data/deploy_log.csv, data/tx_log.csv. Giá trị lưu dạng uint256 × 10^8.
AAVE, COMP, MKR không đẩy lên chuỗi vì không đủ dữ liệu định giá.

## Mục 4.4 – chú thích hình (chèn sau đoạn mô tả tương ứng)

- hinh_4_1.png – Hình 4.1. Tab "Tổng quan Định giá": thẻ KPI, biểu đồ so sánh mức giá, bội số so với ngành và bảng results.csv.
- hinh_4_2.png – Hình 4.2. Tab "Sai số & Rủi ro": các chỉ số sai số, bảng đánh giá và biểu đồ thanh khoản/khối lượng.
- hinh_4_3.png – Hình 4.3. Tab "Khám phá Dữ liệu (EDA)": phân phối dữ liệu snapshot (thang log).
- hinh_4_4.png – Hình 4.4. Tab "Smart Contract Sepolia": thông tin hợp đồng đã triển khai và lịch sử giao dịch đã xác nhận.
- hinh_4_4b.png – Hình 4.5. Đọc giá on-chain bằng getValuation cho UNI.
- hinh_4_5.png – Hình 4.6. Tab "Kiến trúc & Thuyết trình": công thức mô hình và phân công nhóm.

Sau khi chèn hình, bỏ tô đỏ mục 4.4.
