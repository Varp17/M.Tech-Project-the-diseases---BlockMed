import hashlib
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

from src.blockchain_client import BlockchainRegistryClient, SOURCE_PATH, SELECTORS, local_rpc_url, router


def fixture(tmp_path, *, altered=None):
    code = bytes.fromhex("60006000")
    manifest = {"format_version": 1, "network_type": "local_development", "real_funds": False,
        "contract_name": "ModelRegistry", "chain_id": 31337, "address": "0x" + "22" * 20,
        "deployment_transaction": "0x" + "33" * 32, "deployment_block_hash": "0x" + "44" * 32,
        "genesis_block_hash": "0x" + "11" * 32, "runtime_code_sha256": hashlib.sha256(code).hexdigest(),
        "source_sha256": hashlib.sha256(SOURCE_PATH.read_bytes()).hexdigest()}
    path = tmp_path / "deployment.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    calls = []

    def rpc(request):
        payload = json.loads(request.content)
        method = payload["method"]
        calls.append(method)
        results = {"eth_chainId": "0x7a69", "eth_getBlockByNumber": {"hash": manifest["genesis_block_hash"]},
                   "eth_getCode": "0x" + code.hex(), "eth_getTransactionReceipt": {"status": "0x1",
                   "contractAddress": manifest["address"], "blockHash": manifest["deployment_block_hash"]}}
        if method == "eth_call":
            data = payload["params"][0]["data"]
            if data.startswith(SELECTORS["checkpoints"]):
                number = int(data[10:], 16)
                uri = b"sha256:software-test-only"
                words = [number if number == 1 else 0, int("ab" * 32, 16), 256, 123, 8500, 1, int(number == 1), 0]
                result = "0x" + b"".join(value.to_bytes(32, "big") for value in words).hex()
                result += len(uri).to_bytes(32, "big").hex() + uri.hex() + "00" * ((32 - len(uri) % 32) % 32)
            else:
                result = "0x" + f"{2 if data == SELECTORS['currentRound'] else 1:064x}"
        else:
            result = results[method]
        if altered and method in altered:
            result = altered[method]
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})
    return BlockchainRegistryClient("http://127.0.0.1:8545", path, transport=httpx.MockTransport(rpc)), manifest, calls


def test_unconfigured_and_nonloopback_targets_never_connect():
    assert BlockchainRegistryClient().status()["connected"] is False
    for url in ("https://127.0.0.1:8545", "http://example.com:8545", "http://localhost:8545", "http://127.0.0.1:8545?secret=x", "http://user:password@127.0.0.1:8545"):
        with pytest.raises(ValueError):
            local_rpc_url(url)


def test_live_chain_runtime_source_and_receipt_must_all_match(tmp_path):
    client, _, calls = fixture(tmp_path)
    status = client.status()
    assert status["connected"] is True
    assert status["current_round"] == 2
    assert status["latest_verified_round"] == 1
    assert status["network_type"] == "local_development"
    assert status["clinical_use_validated"] is False
    assert set(calls) == {"eth_chainId", "eth_getBlockByNumber", "eth_getCode", "eth_getTransactionReceipt", "eth_call"}
    assert all(not method.startswith("eth_send") for method in calls)
    for mismatch in ({"eth_chainId": "0x1"}, {"eth_getCode": "0x"}, {"eth_getBlockByNumber": {"hash": "0x" + "ff" * 32}}, {"eth_getTransactionReceipt": None}):
        broken, _, _ = fixture(tmp_path, altered=mismatch)
        assert broken.status()["connected"] is False


def test_checkpoint_abi_decoding_and_missing_round(tmp_path):
    client, _, _ = fixture(tmp_path)
    checkpoint = client.checkpoint(1)
    assert checkpoint["state_hash"] == "0x" + "ab" * 32
    assert checkpoint["artifact_uri"] == "sha256:software-test-only"
    assert checkpoint["status"] == "VERIFIED"
    assert checkpoint["asserted_median_accuracy_bps"] == 8500
    assert client.checkpoint(0)["exists"] is False
    with pytest.raises(ValueError):
        client.checkpoint(-1)


def test_tampered_manifest_and_redirecting_rpc_fail_closed(tmp_path):
    client, manifest, _ = fixture(tmp_path)
    manifest["source_sha256"] = "f" * 64
    client.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert client.status()["connected"] is False
    client, _, _ = fixture(tmp_path)
    client.transport = httpx.MockTransport(lambda request: httpx.Response(302, headers={"Location": "https://example.com"}))
    assert client.status()["connected"] is False


def test_router_exposes_only_reads_and_reports_unavailable(monkeypatch):
    monkeypatch.delenv("BLOCKMED_BLOCKCHAIN_RPC_URL", raising=False)
    monkeypatch.delenv("BLOCKMED_BLOCKCHAIN_MANIFEST", raising=False)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.get("/api/blockchain/status").json()["connected"] is False
        assert client.get("/api/blockchain/checkpoints/1").status_code == 503
        assert client.post("/api/blockchain/status").status_code == 405
