#!/usr/bin/env python3
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

POLICY = Path("/etc/nftables.conf")
RESULT = Path("/var/log/wazuh-fw-policy-result.jsonl")

def collect(request_id):
    result = {
        "event_type": "fw_policy_investigation",
        "request_id": request_id,
        "status": "failed",
    }
    try:
        try:
            result["file_sha256"] = hashlib.sha256(POLICY.read_bytes()).hexdigest()
            result["file_state"] = "present"
        except FileNotFoundError:
            result["file_state"] = "missing"
        ruleset = subprocess.run(
            ["/usr/sbin/nft", "-s", "list", "ruleset"],
            check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=8,
        )
        result["ruleset_sha256"] = hashlib.sha256(ruleset.stdout).hexdigest()
        result["status"] = "success"
    except (OSError, subprocess.SubprocessError) as error:
        result["error"] = type(error).__name__
    return result

def main():
    message = json.loads(sys.stdin.readline())
    if message.get("command") != "add":
        return
    parameters = message.get("parameters", {})
    request_id = parameters.get("alert", {}).get("data", {}).get("request_id")
    if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise SystemExit("Invalid investigation request ID")
    with RESULT.open("a", encoding="utf-8") as output:
        print(json.dumps(collect(request_id)), file=output)

if __name__ == "__main__":
    main()