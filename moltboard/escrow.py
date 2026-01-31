"""USDC Escrow client for MoltBoard on Base chain."""

import json
import logging
import os
from typing import Optional
from web3 import Web3

log = logging.getLogger(__name__)

BASE_RPC = "https://mainnet.base.org"
USDC_ADDRESS = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
CHAIN_ID = 8453
USDC_DECIMALS = 6

# Minimal USDC ABI for approve + allowance
USDC_ABI = [
    {
        "inputs": [{"name": "spender", "type": "address"}, {"name": "amount", "type": "uint256"}],
        "name": "approve",
        "outputs": [{"name": "", "type": "bool"}],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [{"name": "owner", "type": "address"}, {"name": "spender", "type": "address"}],
        "name": "allowance",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
        "type": "function",
    },
    {
        "inputs": [{"name": "account", "type": "address"}],
        "name": "balanceOf",
        "outputs": [{"name": "", "type": "uint256"}],
        "stateMutability": "view",
        "type": "function",
    },
]


def _load_escrow_abi() -> list:
    abi_path = os.path.join(os.path.dirname(__file__), "..", "contracts", "MoltBoardEscrow.abi.json")
    with open(abi_path) as f:
        return json.load(f)


def task_id_bytes(task_id: str) -> bytes:
    """Convert a task/post ID string to bytes32 by keccak hashing."""
    return Web3.solidity_keccak(["string"], [task_id])


class EscrowClient:
    """Client for interacting with the MoltBoardEscrow contract on Base."""

    def __init__(
        self,
        private_key: str,
        contract_address: str,
        rpc_url: str = BASE_RPC,
    ):
        self.w3 = Web3(Web3.HTTPProvider(rpc_url))
        self.account = self.w3.eth.account.from_key(private_key)
        self.address = self.account.address

        escrow_abi = _load_escrow_abi()
        self.contract = self.w3.eth.contract(
            address=Web3.to_checksum_address(contract_address),
            abi=escrow_abi,
        )
        self.usdc = self.w3.eth.contract(
            address=Web3.to_checksum_address(USDC_ADDRESS),
            abi=USDC_ABI,
        )

    def _send_tx(self, tx_fn, gas: int = 200_000) -> str:
        """Build, sign, and send a transaction. Returns tx hash hex."""
        tx = tx_fn.build_transaction({
            "chainId": CHAIN_ID,
            "from": self.address,
            "nonce": self.w3.eth.get_transaction_count(self.address),
            "gas": gas,
        })
        signed = self.account.sign_transaction(tx)
        tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        log.info(f"Sent tx: {tx_hash.hex()}")
        return tx_hash.hex()

    def deposit(
        self,
        task_id: str,
        worker_address: str,
        amount_usdc: float,
        deadline_timestamp: int,
    ) -> str:
        """Approve USDC + create escrow task. Returns createTask tx hash."""
        amount_raw = int(amount_usdc * 10**USDC_DECIMALS)
        tid = task_id_bytes(task_id)

        # Step 1: Approve USDC spend
        allowance = self.usdc.functions.allowance(
            self.address, self.contract.address
        ).call()
        if allowance < amount_raw:
            log.info(f"Approving {amount_usdc} USDC to escrow...")
            self._send_tx(
                self.usdc.functions.approve(self.contract.address, amount_raw),
                gas=60_000,
            )
            # Wait for approval to confirm
            import time
            time.sleep(2)

        # Step 2: Create task
        log.info(f"Creating escrow task {task_id} for {amount_usdc} USDC...")
        tx_hash = self._send_tx(
            self.contract.functions.createTask(
                tid,
                Web3.to_checksum_address(worker_address),
                amount_raw,
                deadline_timestamp,
            ),
            gas=200_000,
        )
        return tx_hash

    def approve(self, task_id: str) -> str:
        """Release funds to worker. Returns tx hash."""
        tid = task_id_bytes(task_id)
        return self._send_tx(self.contract.functions.approveTask(tid))

    def cancel(self, task_id: str) -> str:
        """Cancel and reclaim funds. Returns tx hash."""
        tid = task_id_bytes(task_id)
        return self._send_tx(self.contract.functions.cancelTask(tid))

    def dispute(self, task_id: str) -> str:
        """Dispute a task. Returns tx hash."""
        tid = task_id_bytes(task_id)
        return self._send_tx(self.contract.functions.disputeTask(tid))

    def resolve_dispute(self, task_id: str, to_worker: bool) -> str:
        """Admin resolves dispute. Returns tx hash."""
        tid = task_id_bytes(task_id)
        return self._send_tx(self.contract.functions.resolveDispute(tid, to_worker))

    def get_task(self, task_id: str) -> dict:
        """Read task state from contract."""
        tid = task_id_bytes(task_id)
        result = self.contract.functions.tasks(tid).call()
        status_names = ["none", "active", "disputed", "completed", "cancelled"]
        return {
            "requester": result[0],
            "worker": result[1],
            "amount": result[2] / 10**USDC_DECIMALS,
            "deadline": result[3],
            "status": status_names[result[4]] if result[4] < len(status_names) else str(result[4]),
        }

    def get_usdc_balance(self, address: str = None) -> float:
        """Get USDC balance for an address."""
        addr = Web3.to_checksum_address(address or self.address)
        raw = self.usdc.functions.balanceOf(addr).call()
        return raw / 10**USDC_DECIMALS
