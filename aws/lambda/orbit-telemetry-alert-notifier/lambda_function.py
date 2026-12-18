import json
import os
import urllib.request

WEBHOOK_URL = os.environ["DISCORD_WEBHOOK_URL"]
DISCORD_LIMIT = 2000  # Discord 메시지 content 최대 길이


def post_discord(text):
    if len(text) > DISCORD_LIMIT:
        text = text[: DISCORD_LIMIT - 20] + "\n… (이하 생략)"
    req = urllib.request.Request(
        WEBHOOK_URL,
        data=json.dumps({"content": text}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "OrbitTelemetryNotifier/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        return resp.status


def format_message(body):
    lines = [
        "🚨 **[ORBIT 텔레메트리 이상 요약]**",
        f"- 배치: `{body.get('source_key')}` (총 {body.get('total_rows', 0)}건)",
    ]

    # processor 가 보내는 핵심 이벤트 4종을 모두 표시한다
    events = body.get("campaign_events") or []
    if events:
        lines.append(f"- 🎯 카나리 변경: **{len(events)}건**")
        for e in events[:5]:
            lines.append(
                f"  • `{e.get('campaign')}` ({e.get('model')} {e.get('ver')}) "
                f"{e.get('action')}/{e.get('trigger')} · 단계 {e.get('stage')} · 성공 {e.get('ok')} / 실패 {e.get('fail')}"
            )

    revoked = body.get("revoked_artifacts") or []
    if revoked:
        lines.append(f"- 🛑 펌웨어 폐기: **{len(revoked)}건**")
        for r in revoked[:5]:
            lines.append(f"  • `{r.get('model')} {r.get('ver')}` — {r.get('reason')}")

    lines.append(f"- ❌ 업데이트 실패(`FAILED`): **{body.get('failed_count', 0)}건**")
    for s in body.get("failed_samples") or []:
        lines.append(f"  • `{s.get('vehicle')}` ({s.get('zone')}) — `{s.get('reason')}`")

    lines.append(f"- 🧭 좌표 영역 이탈: **{body.get('out_of_bounds_count', 0)}건**")
    lines.append(f"- 📡 Edge 미스매치(참고): {body.get('mismatch_count', 0)}건")
    return "\n".join(lines)


def lambda_handler(event, context):
    # 한 건이라도 전송에 실패하면 예외로 끝내 SQS 가 재시도하고, 3번 실패하면 DLQ 로 보낸다
    for rec in event.get("Records", []):
        post_discord(format_message(json.loads(rec["body"])))
    return {"notified": len(event.get("Records", []))}
