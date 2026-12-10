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
# Artifact = kết quả biên dịch: ABI (mô tả các hàm để Python biết cách gọi) + bytecode (mã máy EVM chạy).
ARTIFACT_PATH = ROOT / "contract" / "TokenValuation.json"
DEPLOY_LOG_PATH = ROOT / "data" / "deploy_log.csv"

# Mỗi mạng Ethereum có chainId riêng (mainnet = 1). Kiểm tra số này để không deploy nhầm mạng.
SEPOLIA_CHAIN_ID = 11155111
SOLC_VERSION = "0.8.20"


def source_sha256(source_path: Path = SOURCE_PATH) -> str:
    """Mã băm của mã nguồn Solidity, dùng để kiểm tra artifact có khớp với mã nguồn hay không."""
    return hashlib.sha256(source_path.read_bytes()).hexdigest()


def compile_contract(source_path: Path = SOURCE_PATH, artifact_path: Path = ARTIFACT_PATH) -> dict:
    """Biên dịch hợp đồng bằng solc-js (npx solc@0.8.20, bật optimizer) và lưu ABI + bytecode ra JSON."""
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
        # Lưu mã băm .sol lúc biên dịch: sửa .sol mà quên biên dịch lại thì deploy_sepolia và test sẽ phát hiện.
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
    """Ký và gửi giao dịch tạo hợp đồng bằng tài khoản acct; trả về (địa chỉ contract, hash giao dịch)."""
    from web3 import Web3

    artifact = artifact or load_artifact()
    factory = w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"])
    tx = factory.constructor().build_transaction(
        {
            "from": acct.address,
            # nonce = số thứ tự giao dịch của ví; mỗi giao dịch cần nonce mới để không bị gửi trùng/phát lại.
            "nonce": w3.eth.get_transaction_count(acct.address),
            # Gắn chainId vào chữ ký -> giao dịch chỉ hợp lệ trên đúng mạng này.
            "chainId": w3.eth.chain_id,
        }
    )
    # Ký ngay trên máy bằng private key; chỉ giao dịch đã ký được gửi đi, private key không rời máy.
    signed = acct.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)
    # status = 1: thành công; 0: bị revert (hợp đồng từ chối, mọi thay đổi bị hoàn tác).
    if receipt.status != 1:
        raise RuntimeError(f"Giao dịch deploy thất bại: {Web3.to_hex(tx_hash)}")
    return receipt.contractAddress, Web3.to_hex(tx_hash)


def deploy_local() -> tuple[str, str]:
    """Triển khai thử trên EVM cục bộ (eth-tester) để kiểm tra artifact mà không tốn ETH."""
    from eth_account import Account
    from web3 import EthereumTesterProvider, Web3

    # Blockchain giả lập chạy trong RAM: không cần mạng, không tốn ETH thật.
    w3 = Web3(EthereumTesterProvider())
    acct = Account.create()
    # Chuyển 1 ETH (10**18 wei) từ tài khoản có sẵn của mạng giả lập sang ví mới để trả phí gas.
    w3.eth.send_transaction({"from": w3.eth.accounts[0], "to": acct.address, "value": 10**18})
    address, tx_hex = deploy_contract(w3, acct)
    print(f"[deploy] (EVM cục bộ) contract={address} | tx={tx_hex}")
    return address, tx_hex


def deploy_sepolia(log_path: Path = DEPLOY_LOG_PATH) -> tuple[str, str]:
    """Triển khai TokenValuation lên Sepolia bằng RPC_URL và PRIVATE_KEY trong .env."""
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
