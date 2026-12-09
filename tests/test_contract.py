"""Kiểm thử hợp đồng TokenValuation.sol trên EVM cục bộ (eth-tester): ghi/đọc, phân quyền, theo lô, dữ liệu cũ."""

import pytest

pytest.importorskip("eth_tester", reason="cần web3[tester] để chạy EVM cục bộ")

from eth_account import Account
from web3 import EthereumTesterProvider, Web3
from eth_tester.exceptions import TransactionFailed
from web3.exceptions import ContractLogicError

from deploy import deploy_contract, load_artifact, source_sha256
from publish import ABI, to_onchain_value

UNI = Web3.to_checksum_address("0x1f9840a85d5aF5bf1D1762F925BDADdC4201F984")
CRV = Web3.to_checksum_address("0xD533a949740bb3306d119CC777fa900bA034cd52")
REVERT = (ContractLogicError, TransactionFailed)  # tùy provider, revert báo qua một trong hai lỗi


@pytest.fixture()
def chain():
    w3 = Web3(EthereumTesterProvider())
    owner, outsider = Account.create(), Account.create()
    for a in (owner, outsider):
        w3.eth.send_transaction({"from": w3.eth.accounts[0], "to": a.address, "value": 10**18})
    address, _ = deploy_contract(w3, owner)
    contract = w3.eth.contract(address=address, abi=load_artifact()["abi"])
    return w3, contract, owner, outsider


def send(w3, acct, fn):
    """Ký và gửi giao dịch giống publish.py (build_transaction -> sign -> send_raw_transaction)."""
    tx = fn.build_transaction(
        {"from": acct.address, "nonce": w3.eth.get_transaction_count(acct.address), "chainId": w3.eth.chain_id}
    )
    tx_hash = w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
    return w3.eth.wait_for_transaction_receipt(tx_hash)


def test_artifact_matches_source_and_publish_abi():
    artifact = load_artifact()
    assert artifact["sourceSha256"] == source_sha256(), "Hãy chạy 'python deploy.py --compile' sau khi sửa .sol"
    compiled = {f["name"]: f for f in artifact["abi"] if f["type"] == "function"}
    for f in ABI:  # ABI rút gọn mà publish.py và app.py dùng phải khớp hợp đồng thật
        c = compiled[f["name"]]
        assert [i["type"] for i in c["inputs"]] == [i["type"] for i in f["inputs"]]
        assert [o["type"] for o in c["outputs"]] == [o["type"] for o in f["outputs"]]


def test_set_and_get_valuation_roundtrip(chain):
    w3, contract, owner, _ = chain
    value = to_onchain_value(3.322736911984265)  # giá hợp lý UNI ngày 07/12/2026
    receipt = send(w3, owner, contract.functions.setValuation(UNI, value))
    assert receipt.status == 1

    stored, updated_at = contract.functions.getValuation(UNI).call()
    assert stored == value == 332_273_691
    assert updated_at == w3.eth.get_block(receipt.blockNumber)["timestamp"]

    v, _, block_number, updated_by = contract.functions.getValuationDetail(UNI).call()
    assert (v, block_number, updated_by) == (value, receipt.blockNumber, owner.address)

    event = contract.events.ValuationUpdated().process_receipt(receipt)[0]["args"]
    assert (event["token"], event["value"], event["updatedBy"]) == (UNI, value, owner.address)


def test_only_authorized_oracle_can_write(chain):
    w3, contract, owner, outsider = chain
    with pytest.raises(REVERT, match="not an authorized oracle"):
        send(w3, outsider, contract.functions.setValuation(UNI, 1))

    send(w3, owner, contract.functions.setOracle(outsider.address, True))
    assert send(w3, outsider, contract.functions.setValuation(UNI, 5)).status == 1

    with pytest.raises(REVERT, match="not the owner"):
        send(w3, outsider, contract.functions.setOracle(outsider.address, True))


def test_rejects_invalid_input_and_unknown_token(chain):
    w3, contract, owner, _ = chain
    with pytest.raises(REVERT, match="strictly positive"):
        send(w3, owner, contract.functions.setValuation(UNI, 0))
    with pytest.raises(REVERT, match="cannot be zero"):
        send(w3, owner, contract.functions.setValuation("0x" + "00" * 20, 1))
    with pytest.raises(REVERT, match="no valuation recorded"):
        contract.functions.getValuation(CRV).call()


def test_batch_update_and_registry(chain):
    w3, contract, owner, _ = chain
    send(w3, owner, contract.functions.setValuationBatch([UNI, CRV], [332_273_691, 19_640_508]))
    send(w3, owner, contract.functions.setValuation(UNI, 332_000_000))  # cập nhật lại không đăng ký trùng

    assert contract.functions.getValuation(CRV).call()[0] == 19_640_508
    assert contract.functions.getRegisteredTokenCount().call() == 2
    assert {contract.functions.getRegisteredToken(i).call() for i in range(2)} == {UNI, CRV}
    with pytest.raises(REVERT, match="length mismatch"):
        send(w3, owner, contract.functions.setValuationBatch([UNI], [1, 2]))


def test_is_valuation_stale(chain):
    w3, contract, owner, _ = chain
    assert contract.functions.isValuationStale(UNI, 86_400).call() is True  # chưa từng ghi
    send(w3, owner, contract.functions.setValuation(UNI, 100))
    assert contract.functions.isValuationStale(UNI, 86_400).call() is False

    w3.provider.ethereum_tester.time_travel(w3.eth.get_block("latest")["timestamp"] + 86_401)
    w3.provider.ethereum_tester.mine_blocks(1)
    assert contract.functions.isValuationStale(UNI, 86_400).call() is True
