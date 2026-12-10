"""
Ghi kết quả định giá từ results.csv lên Smart Contract TokenValuation.sol trên Sepolia (Nam Khánh phụ trách).

Biến môi trường cần có trong .env:
    RPC_URL                  : Endpoint Sepolia RPC (Alchemy/Infura)
    PRIVATE_KEY              : Private key ví testnet (không đưa lên Git)
    SEPOLIA_CONTRACT_ADDRESS : Địa chỉ hợp đồng TokenValuation đã deploy

Chạy:
    python publish.py --dry-run      # Kiểm tra dữ liệu và quy đổi uint256 không gửi giao dịch
    python publish.py --token UNI    # Ghi giá của 1 token lên Sepolia
    python publish.py                # Ghi toàn bộ token trong results.csv lên Sepolia
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Optional

import pandas as pd

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - tùy chọn nếu chưa cài python-dotenv
    def load_dotenv() -> bool:
        return False

ROOT = Path(__file__).resolve().parent
RESULTS_PATH = ROOT / "results.csv"
TX_LOG_PATH = ROOT / "data" / "tx_log.csv"

SEPOLIA_CHAIN_ID = 11155111
SCALE = 10**8  # Solidity không có số thực: lưu USD * 1e8

ABI = [
    {
        "type": "function",
        "name": "setValuation",
        "stateMutability": "nonpayable",
        "inputs": [{"name": "token", "type": "address"}, {"name": "value", "type": "uint256"}],
        "outputs": [],
    },
    {
        "type": "function",
        "name": "getValuation",
        "stateMutability": "view",
        "inputs": [{"name": "token", "type": "address"}],
        "outputs": [{"name": "value", "type": "uint256"}, {"name": "updatedAt", "type": "uint256"}],
    },
]


def to_onchain_value(price_usd: float) -> int:
    """Quy đổi giá USD sang số nguyên uint256 để ghi lên chuỗi.

    Solidity không có số thực nên giá được lưu dạng USD x 10^8 (vd 6.25$ -> 625000000).
    Giá thiếu hoặc <= 0 bị từ chối (hợp đồng cũng revert với giá 0).
    Dùng round() trước int(): số thực có sai số (vd 6.25 * 1e8 có thể ra 624999999.99...),
    int() cắt thẳng phần thập phân sẽ hụt mất 1 đơn vị.
    """
    if pd.isna(price_usd) or price_usd <= 0:
        raise ValueError("Giá trị định giá phải lớn hơn 0.")
    return int(round(float(price_usd) * SCALE))


def publish_valuations(
    results_path: Path = RESULTS_PATH,
    log_path: Path = TX_LOG_PATH,
    token_symbol: Optional[str] = None,
    dry_run: bool = False,
) -> pd.DataFrame:
    """Đọc results.csv và gọi setValuation trên Sepolia để ghi giá hợp lý của từng token.

    Hàm dùng ABI rút gọn ở đầu file, chỉ khai báo 2 hàm cần thiết: setValuation (ghi dữ liệu,
    tốn gas, phải ký giao dịch) và getValuation ("view" = chỉ đọc, gọi miễn phí).

    Cách hoạt động:
      1. Đọc results.csv, bỏ token thiếu price_fair hoặc thiếu địa chỉ hợp đồng; nếu truyền
         token_symbol thì chỉ giữ token đó.
      2. dry_run=True: chỉ tính giá trị uint256 sẽ gửi (to_onchain_value) rồi trả bảng, không gửi gì lên chuỗi.
      3. Chạy thật: đọc RPC_URL, PRIVATE_KEY, SEPOLIA_CONTRACT_ADDRESS từ .env, kết nối RPC và
         kiểm tra đúng mạng Sepolia. Địa chỉ được chuẩn hóa chữ hoa/thường theo EIP-55
         (to_checksum_address, web3 bắt buộc).
      4. Lấy nonce của ví 1 lần, rồi với mỗi token: dựng giao dịch setValuation, ký bằng private key,
         gửi và chờ biên lai; sau đó tự tăng nonce thay vì hỏi lại RPC mỗi lần.
      5. Đọc lại giá vừa ghi bằng getValuation để kiểm chứng: chỉ đánh dấu "confirmed" khi giao dịch
         thành công VÀ giá trên chuỗi khớp giá vừa gửi, ngược lại "failed".
      6. Ghi thêm kết quả (token, giá, hash, trạng thái, thời điểm) vào data/tx_log.csv.

    Trả về DataFrame kết quả từng token.
    """
    load_dotenv()
    if not results_path.exists():
        raise FileNotFoundError(f"Chưa có {results_path}. Hãy chạy 'python valuation.py' trước.")

    df = pd.read_csv(results_path).dropna(subset=["price_fair", "address"])
    if token_symbol:
        df = df[df["token"].str.upper() == token_symbol.upper()]
    if df.empty:
        raise ValueError("Không có token phù hợp để publish.")

    if dry_run:
        rows = [
            {
                "token": r["token"],
                "address": str(r["address"]),
                "price_fair": float(r["price_fair"]),
                "onchain_value": to_onchain_value(r["price_fair"]),
                "tx_hash": "DRY_RUN",
                "status": "simulated",
            }
            for _, r in df.iterrows()
        ]
        out = pd.DataFrame(rows)
        print(out.to_string(index=False))
        return out

    from web3 import Web3

    rpc_url = os.getenv("RPC_URL", "")
    private_key = os.getenv("PRIVATE_KEY", "")
    contract_addr = os.getenv("SEPOLIA_CONTRACT_ADDRESS") or os.getenv("CONTRACT_ADDRESS", "")
    if not rpc_url or not private_key or not contract_addr:
        raise EnvironmentError("Thiếu RPC_URL, PRIVATE_KEY hoặc SEPOLIA_CONTRACT_ADDRESS trong .env.")

    w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 20}))
    if not w3.is_connected():
        raise ConnectionError("Không kết nối được tới RPC Sepolia.")

    if w3.eth.chain_id != SEPOLIA_CHAIN_ID:
        raise ConnectionError(f"RPC không phải Sepolia (chainId={w3.eth.chain_id}, cần {SEPOLIA_CHAIN_ID}).")

    acct = w3.eth.account.from_key(private_key)
    contract = w3.eth.contract(address=Web3.to_checksum_address(contract_addr), abi=ABI)
    nonce = w3.eth.get_transaction_count(acct.address)

    rows = []
    for _, r in df.iterrows():
        token_addr = Web3.to_checksum_address(r["address"])
        value = to_onchain_value(r["price_fair"])

        tx = contract.functions.setValuation(token_addr, value).build_transaction(
            {"from": acct.address, "nonce": nonce, "chainId": SEPOLIA_CHAIN_ID}
        )
        signed = acct.sign_transaction(tx)
        tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
        receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
        stored_value, _ = contract.functions.getValuation(token_addr).call()

        tx_hex = Web3.to_hex(tx_hash)
        status = "confirmed" if receipt.status == 1 and stored_value == value else "failed"
        print(f"[publish] {r['token']}: value={value} | tx={tx_hex} | status={status}")
        rows.append(
            {
                "token": r["token"],
                "address": token_addr,
                "price_fair": float(r["price_fair"]),
                "onchain_value": value,
                "tx_hash": tx_hex,
                "status": status,
            }
        )
        nonce += 1

    out = pd.DataFrame(rows)
    out["published_at"] = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M:%S")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(log_path, mode="a", header=not log_path.exists(), index=False)
    print(f"[publish] Đã lưu log giao dịch -> {log_path}")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ghi kết quả định giá lên Sepolia")
    parser.add_argument("--token", type=str, default=None, help="Chỉ publish 1 token (vd: UNI)")
    parser.add_argument("--dry-run", action="store_true", help="Chạy thử không gửi giao dịch thật")
    args = parser.parse_args()
    publish_valuations(token_symbol=args.token, dry_run=args.dry_run)
