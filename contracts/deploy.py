#!/usr/bin/env python3
"""Deploy MoltBoardEscrow to Base mainnet."""

import json
import os
import sys
from web3 import Web3

BASE_RPC = "https://mainnet.base.org"
USDC_ADDRESS = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
TREASURY = "0xd6FBE443E02286A3826e804Cf3894bFd9EF793ef"
CHAIN_ID = 8453

def main():
    wallet_path = os.environ.get("WALLET_JSON", os.path.expanduser("~/.credentials/scout-wallet.json"))
    with open(wallet_path) as f:
        wallet = json.load(f)
    private_key = wallet.get("private_key") or wallet.get("privateKey")

    script_dir = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(script_dir, "MoltBoardEscrow.abi.json")) as f:
        abi = json.load(f)
    with open(os.path.join(script_dir, "MoltBoardEscrow.bin")) as f:
        bytecode = f.read().strip()

    w3 = Web3(Web3.HTTPProvider(BASE_RPC))
    account = w3.eth.account.from_key(private_key)
    print(f"Deployer: {account.address}")

    balance = w3.eth.get_balance(account.address)
    print(f"ETH balance on Base: {w3.from_wei(balance, 'ether')} ETH")

    if balance == 0:
        print("No ETH for gas. Saving unsigned tx for later deployment.")
        contract = w3.eth.contract(abi=abi, bytecode="0x" + bytecode)
        tx = contract.constructor(
            Web3.to_checksum_address(USDC_ADDRESS),
            Web3.to_checksum_address(TREASURY),
        ).build_transaction({
            "chainId": CHAIN_ID,
            "from": account.address,
            "nonce": 0,
            "gasPrice": w3.to_wei("0.01", "gwei"),
        })
        with open(os.path.join(script_dir, "deploy_tx.json"), "w") as f:
            json.dump({k: str(v) if isinstance(v, (int, bytes)) else v for k, v in tx.items()}, f, indent=2)
        print("Saved deploy_tx.json — fund the wallet with Base ETH and re-run.")
        return

    contract = w3.eth.contract(abi=abi, bytecode="0x" + bytecode)
    tx = contract.constructor(
        Web3.to_checksum_address(USDC_ADDRESS),
        Web3.to_checksum_address(TREASURY),
    ).build_transaction({
        "chainId": CHAIN_ID,
        "from": account.address,
        "nonce": w3.eth.get_transaction_count(account.address),
        "gas": 1_500_000,
    })

    signed = account.sign_transaction(tx)
    tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
    print(f"Deploy tx: {tx_hash.hex()}")

    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
    print(f"Contract deployed at: {receipt.contractAddress}")
    print(f"Gas used: {receipt.gasUsed}")

    deployment = {
        "address": receipt.contractAddress,
        "tx_hash": tx_hash.hex(),
        "chain_id": CHAIN_ID,
        "deployer": account.address,
        "usdc": USDC_ADDRESS,
        "treasury": TREASURY,
    }
    with open(os.path.join(script_dir, "deployment.json"), "w") as f:
        json.dump(deployment, f, indent=2)
    print("Saved deployment.json")


if __name__ == "__main__":
    main()
