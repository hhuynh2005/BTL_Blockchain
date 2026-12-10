"""
Biên dịch và triển khai hợp đồng TokenValuation.sol lên Ethereum Sepolia (Nam Khánh phụ trách).

Biến môi trường cần có trong .env (giống publish.py):
    RPC_URL     : Endpoint Sepolia RPC (Alchemy/Infura)
    PRIVATE_KEY : Private key ví testnet có Sepolia ETH (không đưa lên Git)

Chạy:
    python deploy.py --compile   # Biên dịch lại contract/TokenValuation.sol -> contract/TokenValuation.json (cần Node.js/npx)
    python deploy.py --local     # Triển khai thử trên EVM cục bộ (eth-tester), không cần RPC hay ETH
    python deploy.py             # Triển khai lên Sepolia, in địa chỉ contract và hash giao dịch

Sau khi triển khai Sepolia: điền địa chỉ in ra vào SEPOLIA_CONTRACT_ADDRESS trong .env,
rồi chạy publish.py; địa chỉ và hash được lưu thêm vào data/deploy_log.csv (Bảng 4.5, Phụ lục B).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

import pandas as pd

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - tùy chọn nếu chưa cài python-dotenv
    def load_dotenv() -> bool:
        return False

ROOT = Path(__file__).resolve().parent
SOURCE_PATH = ROOT / "contract" / "TokenValuation.sol"
ARTIFACT_PATH = ROOT / "contract" / "TokenValuation.json"
DEPLOY_LOG_PATH = ROOT / "data" / "deploy_log.csv"

SEPOLIA_CHAIN_ID = 11155111
SOLC_VERSION = "0.8.20"


def source_sha256(source_path: Path = SOURCE_PATH) -> str:
    """Trả về mã băm SHA-256 (chuỗi hex) của file .sol.

    Mã băm này được ghi vào artifact lúc biên dịch (compile_contract). Về sau, deploy_sepolia và
    test so sánh lại: nếu ai đó sửa .sol mà quên biên dịch lại, hai mã băm khác nhau -> báo lỗi
    thay vì deploy nhầm bytecode cũ.
    """
    return hashlib.sha256(source_path.read_bytes()).hexdigest()


def compile_contract(source_path: Path = SOURCE_PATH, artifact_path: Path = ARTIFACT_PATH) -> dict:
    """Biên dịch TokenValuation.sol và lưu kết quả (artifact) ra contract/TokenValuation.json.

    Artifact gồm 2 phần chính:
      - ABI: mô tả các hàm của hợp đồng (tên, tham số, kiểu trả về) để Python biết cách gọi.
      - bytecode: mã máy mà EVM thực thi, được gửi lên chuỗi khi deploy.

    Cách hoạt động:
      1. Gọi trình biên dịch solc-js qua `npx solc@0.8.20 --bin --abi --optimize` (cần Node.js),
         xuất file .abi và .bin vào một thư mục tạm (tự xóa khi xong).
      2. Đọc ABI (JSON) và bytecode (thêm tiền tố "0x").
      3. Ghi artifact kèm tên compiler và sourceSha256 (xem source_sha256) để sau này phát hiện
         .sol bị sửa mà chưa biên dịch lại.

    Trả về dict artifact vừa ghi.
    """
    with tempfile.TemporaryDirectory() as out_dir:
        subprocess.run(
            ["npx", "--yes", f"solc@{SOLC_VERSION}", "--bin", "--abi", "--optimize",
             "--base-path", str(source_path.parent), "-o", out_dir, str(source_path)],
            check=True,
        )
        out = Path(out_dir)
        abi = json.loads(next(out.glob("*TokenValuation.abi")).read_text())
        bytecode = "0x" + next(out.glob("*TokenValuation.bin")).read_text().strip()

    artifact = {
        "contractName": "TokenValuation",
        "compiler": f"solc {SOLC_VERSION} (solc-js, optimizer 200 runs)",
        "sourceSha256": source_sha256(source_path),
        "abi": abi,
        "bytecode": bytecode,
    }
    artifact_path.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")
    print(f"[deploy] Đã biên dịch -> {artifact_path}")
    return artifact


def load_artifact(artifact_path: Path = ARTIFACT_PATH) -> dict:
    """Đọc ABI và bytecode đã biên dịch của TokenValuation."""
    if not artifact_path.exists():
        raise FileNotFoundError(f"Chưa có {artifact_path}. Hãy chạy 'python deploy.py --compile'.")
    return json.loads(artifact_path.read_text(encoding="utf-8"))


def deploy_contract(w3, acct, artifact: dict | None = None) -> tuple[str, str]:
    """Ký và gửi giao dịch tạo hợp đồng; dùng chung cho cả EVM cục bộ và Sepolia.

    Cách hoạt động:
      1. Tạo "factory" hợp đồng từ ABI + bytecode, dựng giao dịch gọi constructor với:
         - nonce: số thứ tự giao dịch của ví; mỗi giao dịch cần nonce mới để không bị gửi trùng/phát lại.
         - chainId: gắn mã mạng vào chữ ký -> giao dịch chỉ hợp lệ trên đúng mạng này.
      2. Ký giao dịch ngay trên máy bằng private key của acct; chỉ bản đã ký được gửi đi,
         private key không bao giờ rời máy.
      3. Gửi lên mạng và chờ biên lai (receipt) tối đa 180 giây.
      4. receipt.status = 1 là thành công; 0 là bị revert (hợp đồng từ chối, mọi thay đổi bị hoàn tác)
         -> ném RuntimeError.

    Trả về (địa chỉ contract mới, hash giao dịch dạng hex).
    """
    from web3 import Web3

    artifact = artifact or load_artifact()
    factory = w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"])
    tx = factory.constructor().build_transaction(
        {
            "from": acct.address,
            "nonce": w3.eth.get_transaction_count(acct.address),
            "chainId": w3.eth.chain_id,
        }
    )
    signed = acct.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)
    if receipt.status != 1:
        raise RuntimeError(f"Giao dịch deploy thất bại: {Web3.to_hex(tx_hash)}")
    return receipt.contractAddress, Web3.to_hex(tx_hash)


def deploy_local() -> tuple[str, str]:
    """Triển khai thử trên EVM cục bộ (eth-tester) để kiểm tra artifact mà không tốn ETH.

    Cách hoạt động:
      1. Tạo blockchain giả lập chạy trong RAM (EthereumTesterProvider): không cần mạng, không tốn ETH thật.
      2. Tạo một ví mới, chuyển 1 ETH (10**18 wei) từ tài khoản có sẵn của mạng giả lập sang để trả phí gas.
      3. Gọi deploy_contract như khi deploy thật và in địa chỉ + hash.
    """
    from eth_account import Account
    from web3 import EthereumTesterProvider, Web3

    w3 = Web3(EthereumTesterProvider())
    acct = Account.create()
    w3.eth.send_transaction({"from": w3.eth.accounts[0], "to": acct.address, "value": 10**18})
    address, tx_hex = deploy_contract(w3, acct)
    print(f"[deploy] (EVM cục bộ) contract={address} | tx={tx_hex}")
    return address, tx_hex


def deploy_sepolia(log_path: Path = DEPLOY_LOG_PATH) -> tuple[str, str]:
    """Triển khai TokenValuation lên Sepolia bằng RPC_URL và PRIVATE_KEY trong .env.

    Cách hoạt động (kiểm tra kỹ trước khi tốn phí gas thật):
      1. Đọc RPC_URL, PRIVATE_KEY từ .env; thiếu thì dừng.
      2. Đọc artifact và so sourceSha256 với mã băm .sol hiện tại; lệch nghĩa là quên biên dịch lại -> dừng.
      3. Kết nối RPC và kiểm tra chainId = 11155111 (mỗi mạng Ethereum có chainId riêng, mainnet = 1)
         để không deploy nhầm mạng.
      4. Kiểm tra ví còn Sepolia ETH để trả phí gas.
      5. Gọi deploy_contract, in địa chỉ contract, hash và link Etherscan.
      6. Ghi thêm 1 dòng vào data/deploy_log.csv (chỉ ghi tiêu đề cột khi file chưa tồn tại).

    Trả về (địa chỉ contract, hash giao dịch).
    """
    from web3 import Web3

    load_dotenv()
    rpc_url = os.getenv("RPC_URL", "")
    private_key = os.getenv("PRIVATE_KEY", "")
    if not rpc_url or not private_key:
        raise EnvironmentError("Thiếu RPC_URL hoặc PRIVATE_KEY trong .env.")

    artifact = load_artifact()
    if artifact.get("sourceSha256") != source_sha256():
        raise RuntimeError("contract/TokenValuation.json không khớp mã nguồn .sol. Hãy chạy 'python deploy.py --compile'.")

    w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 20}))
    if not w3.is_connected():
        raise ConnectionError("Không kết nối được tới RPC Sepolia.")
    if w3.eth.chain_id != SEPOLIA_CHAIN_ID:
        raise ConnectionError(f"RPC không phải Sepolia (chainId={w3.eth.chain_id}, cần {SEPOLIA_CHAIN_ID}).")

    acct = w3.eth.account.from_key(private_key)
    balance = w3.eth.get_balance(acct.address)
    if balance == 0:
        raise RuntimeError(f"Ví {acct.address} chưa có Sepolia ETH để trả phí gas.")

    address, tx_hex = deploy_contract(w3, acct, artifact)
    print(f"[deploy] Contract : {address}")
    print(f"[deploy] Tx hash  : {tx_hex}")
    print(f"[deploy] Etherscan: https://sepolia.etherscan.io/address/{address}")
    print(f"[deploy] Điền vào .env: SEPOLIA_CONTRACT_ADDRESS={address}")

    row = pd.DataFrame(
        [{
            "contract_address": address,
            "tx_hash": tx_hex,
            "deployer": acct.address,
            "chain_id": SEPOLIA_CHAIN_ID,
            "deployed_at": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M:%S"),
        }]
    )
    log_path.parent.mkdir(parents=True, exist_ok=True)
    row.to_csv(log_path, mode="a", header=not log_path.exists(), index=False)
    print(f"[deploy] Đã lưu log triển khai -> {log_path}")
    return address, tx_hex


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Biên dịch và triển khai TokenValuation.sol")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--compile", action="store_true", help="Biên dịch lại contract (cần Node.js/npx)")
    group.add_argument("--local", action="store_true", help="Triển khai thử trên EVM cục bộ (eth-tester)")
    args = parser.parse_args()
    if args.compile:
        compile_contract()
    elif args.local:
        deploy_local()
    else:
        deploy_sepolia()
