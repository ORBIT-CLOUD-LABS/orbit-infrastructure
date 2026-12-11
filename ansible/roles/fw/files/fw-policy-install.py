#!/usr/bin/env python3
"""Apply a rendered policy and record the process that replaced it."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

POLICY = Path("/etc/nftables.conf")
JOURNAL = Path("/var/log/orbit-fw-policy-deploy.jsonl")


def now():
    return datetime.now(timezone.utc).isoformat()


def install(source, run_id, commit, host):
    record = {
        "event_type": "fw_policy_deploy",
        "run_id": run_id,
        "git_commit": commit,
        "host": host,
        "path": str(POLICY),
        "writer_pid": str(os.getpid()),
        "started_at": now(),
        "status": "failed",
    }
    with JOURNAL.open("a", encoding="utf-8") as journal:
        candidate = None
        try:
            content = Path(source).read_bytes()
            record["sha256_after"] = hashlib.sha256(content).hexdigest()
            if POLICY.exists() and POLICY.read_bytes() == content:
                os.chown(POLICY, 0, 0)
                POLICY.chmod(0o600)
                record["status"] = "unchanged"
                return
            with tempfile.NamedTemporaryFile(dir=POLICY.parent, prefix=".orbit-nft-", delete=False) as output:
                candidate = Path(output.name)
                output.write(content)
            subprocess.run(["nft", "-c", "-f", str(candidate)], check=True)
            record["write_started_at"] = now()
            os.replace(candidate, POLICY)
            record["write_finished_at"] = now()
            subprocess.run(["systemctl", "reload", "nftables"], check=True)
            record["status"] = "success"
            print("policy changed")
        finally:
            if candidate is not None:
                candidate.unlink(missing_ok=True)
            record["finished_at"] = now()
            journal.write(json.dumps(record) + "\n")


if __name__ == "__main__":
    install(*sys.argv[1:])
