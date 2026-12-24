"""Verified read-only access to an explicitly configured local development EVM.

No signing keys or send-transaction capability exists in this API client.
Live network checks are required before connected=True; loopback RPC, chain ID,
genesis, deployed runtime, source identity and receipt are all verified.
"""

import hashlib
from contextlib import closing
import ipaddress
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit, urlunsplit

from fastapi import APIRouter, HTTPException, Path as PathParameter
import httpx


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "blockchain" / "contracts" / "ModelRegistry.sol"
ADDRESS = re.compile(r"^0x[a-fA-F0-9]{40}$")
DIGEST = re.compile(r"^0x[a-fA-F0-9]{64}$")
HEX_DIGEST = re.compile(r"^[a-f0-9]{64}$")
# Fixed selectors for the audited Solidity source. These never come from HTTP input.
SELECTORS = {"owner": "0x8da5cb5b", "currentRound": "0x8a19c8bc", "latestVerifiedRound": "0xb7bfa719",
             "bestCertifiedAccuracy": "0x46359ef3", "checkpoints": "0xb8a24252"}


def local_rpc_url(value):
    url = urlsplit(value)
    try:
        loopback = ipaddress.ip_address(url.hostname or "").is_loopback
        port = url.port
    except ValueError:
        loopback, port = False, None
    if (url.scheme != "http" or not loopback or url.username or url.password or url.query or url.fragment
            or url.path not in ("", "/") or port is None or not 1 <= port <= 65535):
        raise ValueError("Only numeric loopback HTTP RPC URLs with an explicit port are supported")
    return urlunsplit((url.scheme, url.netloc, "/", "", ""))


def _integer(value):
    if not isinstance(value, str) or not re.fullmatch(r"0x[0-9a-fA-F]+", value):
        raise ValueError("Malformed RPC integer")
    return int(value, 16)


class BlockchainRegistryClient:
    def __init__(self, rpc_url=None, manifest_path=None, *, transport=None):
        self.rpc_url = rpc_url
        self.manifest_path = manifest_path
        self.transport = transport

    @classmethod
    def from_environment(cls):
        return cls(os.environ.get("BLOCKMED_BLOCKCHAIN_RPC_URL"), os.environ.get("BLOCKMED_BLOCKCHAIN_MANIFEST"))

    def _manifest(self):
        if not self.rpc_url or not self.manifest_path:
            raise ValueError("Configure both BLOCKMED_BLOCKCHAIN_RPC_URL and BLOCKMED_BLOCKCHAIN_MANIFEST")
        rpc = local_rpc_url(self.rpc_url)
        path = Path(self.manifest_path).resolve()
        if path.stat().st_size > 256 * 1024:
            raise ValueError("Deployment manifest exceeds the supported size")
        data = json.loads(path.read_text(encoding="utf-8"))
        if (data.get("format_version") != 1 or data.get("network_type") != "local_development"
                or data.get("real_funds") is not False or data.get("contract_name") != "ModelRegistry"
                or isinstance(data.get("chain_id"), bool) or data.get("chain_id") not in (1337, 31337)
                or not ADDRESS.fullmatch(str(data.get("address", "")))
                or not all(DIGEST.fullmatch(str(data.get(key, ""))) for key in
                           ("deployment_transaction", "deployment_block_hash", "genesis_block_hash"))
                or not all(HEX_DIGEST.fullmatch(str(data.get(key, ""))) for key in
                           ("runtime_code_sha256", "source_sha256"))):
            raise ValueError("Unsupported local deployment manifest")
        if hashlib.sha256(SOURCE_PATH.read_bytes()).hexdigest() != data["source_sha256"]:
            raise ValueError("Contract source changed; compile and redeploy before connecting")
        return rpc, data

    @staticmethod
    def _rpc(client, method, params):
        with client.stream("POST", "/", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) as response:
            response.raise_for_status()
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > 64 * 1024:
                    raise ValueError("RPC response exceeds the supported size")
        payload = json.loads(content)
        if payload.get("jsonrpc") != "2.0" or payload.get("id") != 1 or "error" in payload or "result" not in payload:
            raise ValueError("RPC returned an error or malformed response")
        return payload["result"]

    def _connection(self):
        rpc, manifest = self._manifest()
        client = httpx.Client(base_url=rpc, timeout=httpx.Timeout(2), follow_redirects=False,
                              trust_env=False, transport=self.transport)
        try:
            if _integer(self._rpc(client, "eth_chainId", [])) != manifest["chain_id"]:
                raise ValueError("Live chain ID differs from the deployment manifest")
            genesis = self._rpc(client, "eth_getBlockByNumber", ["0x0", False])
            if not isinstance(genesis, dict) or str(genesis.get("hash", "")).lower() != manifest["genesis_block_hash"].lower():
                raise ValueError("Genesis block differs; deployment belongs to another chain")
            runtime = self._rpc(client, "eth_getCode", [manifest["address"], "latest"])
            if not isinstance(runtime, str) or not re.fullmatch(r"0x(?:[a-fA-F0-9]{2})+", runtime):
                raise ValueError("No valid deployed contract code at this address")
            if hashlib.sha256(bytes.fromhex(runtime[2:])).hexdigest() != manifest["runtime_code_sha256"]:
                raise ValueError("Deployed runtime code differs from the verified manifest")
            receipt = self._rpc(client, "eth_getTransactionReceipt", [manifest["deployment_transaction"]])
            if (not isinstance(receipt, dict) or _integer(receipt.get("status")) != 1
                    or str(receipt.get("contractAddress", "")).lower() != manifest["address"].lower()
                    or str(receipt.get("blockHash", "")).lower() != manifest["deployment_block_hash"].lower()):
                raise ValueError("Deployment receipt does not match this contract/chain")
            return client, manifest
        except Exception:
            client.close()
            raise

    def status(self):
        base = {"configured": bool(self.rpc_url or self.manifest_path), "connected": False,
                "network_type": "local_development", "real_funds": False,
                "clinical_use_validated": False, "hospital_identity_verified": False,
                "signing_enabled": False,
                "local_audit_mirror": os.getenv("BLOCKMED_LOCAL_MIRROR") == "1"}
        if not base["configured"]:
            return {**base, "reason": "Local blockchain adapter is not configured"}
        try:
            client, manifest = self._connection()
            with closing(client):
                current = self._call_uint(client, manifest, "currentRound")
                verified = self._call_uint(client, manifest, "latestVerifiedRound")
            return {**base, "connected": True, "chain_id": manifest["chain_id"], "address": manifest["address"],
                    "runtime_code_sha256": manifest["runtime_code_sha256"], "current_round": current,
                    "latest_verified_round": verified, "reason": None,
                    "limitations": "Actual local EVM connection; validator scores are assertions and do not prove model validity."}
        except (OSError, ValueError, TypeError, KeyError, httpx.HTTPError) as error:
            return {**base, "reason": str(error)}

    def _call_uint(self, client, manifest, name):
        value = self._rpc(client, "eth_call", [{"to": manifest["address"], "data": SELECTORS[name]}, "latest"])
        if not isinstance(value, str) or not re.fullmatch(r"0x[a-fA-F0-9]{64}", value):
            raise ValueError("Malformed registry getter response")
        return int(value, 16)

    def checkpoint(self, round_num):
        if isinstance(round_num, bool) or not isinstance(round_num, int) or not 0 <= round_num < 2**64:
            raise ValueError("Round must be a nonnegative 64-bit integer")
        client, manifest = self._connection()
        with closing(client):
            result = self._rpc(client, "eth_call", [{"to": manifest["address"],
                "data": SELECTORS["checkpoints"] + f"{round_num:064x}"}, "latest"])
        if not isinstance(result, str) or not re.fullmatch(r"0x(?:[0-9a-fA-F]{2})+", result):
            raise ValueError("Malformed checkpoint response")
        data = bytes.fromhex(result[2:])
        if not 9 * 32 <= len(data) <= 1024:
            raise ValueError("Invalid checkpoint ABI size")
        words = [int.from_bytes(data[i*32:(i+1)*32], "big") for i in range(8)]
        offset = words[2]
        if offset < 256 or offset % 32 or offset + 32 > len(data):
            raise ValueError("Invalid artifact reference ABI offset")
        length = int.from_bytes(data[offset:offset+32], "big")
        if not 0 <= length <= 512 or offset + 32 + length > len(data):
            raise ValueError("Invalid artifact reference length")
        if words[6] not in (0, 1) or words[5] not in (0, 1, 2, 3):
            raise ValueError("Invalid checkpoint status/exists value")
        if not words[6]:
            return {"exists": False, "round": round_num, "network_type": "local_development"}
        if words[0] != round_num or words[4] > 10000:
            raise ValueError("Invalid checkpoint round/metric")
        return {"exists": True, "round": words[0], "state_hash": "0x" + data[32:64].hex(),
                "artifact_uri": data[offset+32:offset+32+length].decode("utf-8"), "timestamp": words[3],
                "asserted_median_accuracy_bps": words[4], "status": ["CANDIDATE", "VERIFIED", "QUARANTINED", "ROLLED_BACK"][words[5]],
                "parent_verified_round": words[7], "chain_id": manifest["chain_id"], "contract": manifest["address"],
                "network_type": "local_development", "clinical_use_validated": False}


router = APIRouter(prefix="/api/blockchain", tags=["Local blockchain research"])


@router.get("/status")
def blockchain_status():
    return BlockchainRegistryClient.from_environment().status()


@router.get("/checkpoints/{round_num}")
def blockchain_checkpoint(round_num: int = PathParameter(ge=0, lt=2**64)):
    try:
        result = BlockchainRegistryClient.from_environment().checkpoint(round_num)
    except (OSError, ValueError, TypeError, KeyError, httpx.HTTPError) as error:
        raise HTTPException(503, f"Verified local blockchain unavailable: {error}") from error
    if not result["exists"]:
        raise HTTPException(404, "Checkpoint is not present on the configured local chain")
    return result
