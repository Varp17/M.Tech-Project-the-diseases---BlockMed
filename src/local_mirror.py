"""Opt-in local research audit. Never use a failed mirror to claim consensus."""
import json
import logging
from pathlib import Path
import subprocess


def mirror_checkpoint(digest, scores):
    try:
        result = subprocess.run(
            ["node", "scripts/mirror.mjs", digest, json.dumps(scores)],
            cwd=Path(__file__).resolve().parents[1] / "blockchain",
            capture_output=True, text=True, timeout=35, check=True)
        receipt = json.loads(result.stdout)
        if receipt["state_hash"] != digest or receipt["status"] not in ("Verified", "RolledBack"):
            raise ValueError("Invalid registry readback")
        return receipt
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
        logging.exception("Local mirror incomplete. Inspect the registry before retrying.")
        return {"status": "Unconfirmed", "state_hash": digest}
