import json
import os
import urllib.request

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"]


def post_discord(text):
    req = urllib.request.Request(
        WEBHOOK_URL,
        data=json.dumps({"content": text}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "OrbitTelemetryNotifier/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def lambda_handler(event, context):
    for rec in event.get("Records", []):
        body = json.loads(rec["body"])
        lines = [
            "🚨 **[ORBIT AWS Data Lake 이상 탐지 요약]**",
            f"- 배치: `{body.get('source_key')}` (총 {body.get('total_rows', 0)}건)",
            f"- ❌ 업데이트 실패(`FAILED`): **{body.get('failed_count', 0)}건**",
            f"- 📡 Edge 미스매치: **{body.get('mismatch_count', 0)}건**",
            f"- 🧭 좌표 영역 이탈: **{body.get('out_of_bounds_count', 0)}건**",
        ]

        if body.get("failed_samples"):
            lines.append("**실패 샘플:**")
            for s in body["failed_samples"]:
                lines.append(f"  • `{s['vehicle']}` ({s['zone']}) — `{s['reason']}`")

        if body.get("mismatch_samples"):
            lines.append("**Edge 미스매치 샘플:**")
            for m in body["mismatch_samples"]:
                lines.append(
                    f"  • `{m['vehicle']}` ({m['zone']}): 배정 `{m['assigned']}`({m['assigned_km']}km) → 최단 `{m['nearest']}`({m['nearest_km']}km)"
                )

        post_discord("\n".join(lines))

    return {"notified": len(event.get("Records", []))}