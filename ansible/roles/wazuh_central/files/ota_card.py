"""Poll OTA signature monitors. No inbound listener."""
import base64
import json
import os
import re
import sqlite3
import ssl
import time
from pathlib import Path
from http.client import HTTPSConnection

INTERVAL = 15
TYPES = {
    "unknown-key": ("알 수 없는 키 버전", "매니페스트 keyId와 차량 공개 키를 대조합니다."),
    "missing-key": ("키 ID 누락", "매니페스트 생성 단계에서 keyId가 포함되는지 확인합니다."),
    "bad-format": ("서명 형식 오류", "서명 인코딩과 디코딩 후 길이를 확인합니다."),
    "mismatch": ("서명 불일치", "배포 파일과 서명 원본, 검증 공개 키를 대조합니다."),
    "metadata": ("검증 메타데이터 오류", "모델과 버전의 줄바꿈, SHA-256 형식과 파일 크기를 확인합니다."),
    "resume": ("재개 시 검증 정보 누락", "재개 시 저장된 검증 정보가 복원되는지 확인합니다."),
}
ALERTS = "/_plugins/_alerting/monitors/alerts?monitorId={}&alertState=ALL&size=100&sortString=start_time&sortOrder=desc&startIndex="
CONF = Path(os.getenv("CREDENTIALS_DIRECTORY", "/etc/orbit-ota-card"))
DB = "/var/lib/orbit-ota-card/delivery.sqlite"


def pages(get):
    offset = 0
    while True:
        page = get(offset)
        rows = page.get("alerts", [])
        yield from rows
        offset += len(rows)
        if offset >= page["totalAlerts"]:
            return
        if not rows or offset >= 10000:
            raise RuntimeError("incomplete page")


def poll(db, get, send, since, monitor, kind):
    for row in pages(get):
        if row["monitor_id"] != monitor or row["state"] not in (
                "ACTIVE", "COMPLETED", "ACKNOWLEDGED"):
            continue
        if int(row["start_time"]) < since:
            return
        alert_id = row["id"]
        if not alert_id or db.execute("SELECT 1 FROM deliveries WHERE id=?",
                                     (alert_id,)).fetchone():
            continue
        try:
            data = row["agg_alert_content"]
            campaign, = data["bucket_keys"]
            if type(campaign) not in (str, int) or not str(campaign).strip() or len(str(campaign)) > 1024:
                continue
            count = data["bucket"]["vehicles"]["value"]
            if type(count) is not int or count < 5:
                raise ValueError
            payload = card(str(campaign), count, kind)
        except (KeyError, TypeError, ValueError):
            print("invalid bucket", alert_id, flush=True)
            continue
        with db:
            if not db.execute("INSERT OR IGNORE INTO deliveries VALUES (?, 'pending')",
                              (alert_id,)).rowcount:
                continue
        try:
            send(payload)
        except Exception as err:
            print("pending", alert_id, type(err).__name__, flush=True)
            continue
        with db:
            db.execute("UPDATE deliveries SET status='sent' WHERE id=?", (alert_id,))
        print("sent", alert_id, campaign, count, flush=True)


def card(campaign, count, kind):
    reason, action = TYPES[kind]
    fields = [
        ("캠페인 ID", campaign),
        ("탐지 구간", "Monitor 실행 종료 기준 최근 5분"),
        ("탐지 조건", "같은 캠페인에서 동일 원인으로 고유 차량 5대 이상 실패"),
        ("영향 차량", f"{count}대"),
        ("실패 원인", reason),
        ("조사 항목", action),
    ]
    return {"allowed_mentions": {"parse": []}, "embeds": [{
        "title": "🚨 OTA 캠페인 펌웨어 서명 실패 확산", "color": 15158332,
        "fields": [{"name": k, "value": v} for k, v in fields],
    }]}


def exchange(conn, method, path, headers, body=None):
    try:
        conn.request(method, path, body, {"User-Agent": "ORBIT-OTA/1.0", **headers})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError
        return json.load(response)
    finally:
        conn.close()


def main():
    cfg = json.loads((CONF / "credentials.json").read_text())
    if not re.fullmatch(r"https://discord\.com/api/webhooks/[0-9]+/[\w.-]+", cfg["webhook_url"]):
        raise ValueError("Invalid webhook")
    auth = base64.b64encode((cfg["username"] + ":" + cfg["password"]).encode()).decode()
    ca = ssl.create_default_context(cafile=str(CONF / "indexer-ca.pem"))
    db = sqlite3.connect(DB)
    db.execute("CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY, status TEXT)")

    monitors = cfg["monitors"]
    if (set(monitors) != set(TYPES) or len(set(monitors.values())) != len(TYPES)
            or not all(re.fullmatch(r"[A-Za-z0-9_-]+", mid) for mid in monitors.values())):
        raise ValueError("Expected six distinct OTA monitor IDs")

    def fetch(monitor, offset):
        result = exchange(HTTPSConnection("127.0.0.1", 9200, context=ca, timeout=3),
                          "GET", ALERTS.format(monitor) + str(offset), {"Authorization": "Basic " + auth})
        return result

    def send(payload):
        path = cfg["webhook_url"].removeprefix("https://discord.com")
        info = exchange(HTTPSConnection("discord.com", timeout=4), "GET", path, {})
        if info.get("channel_id") != cfg["channel_id"] or not cfg["channel_id"]:
            raise RuntimeError
        path += "?wait=true"
        result = exchange(HTTPSConnection("discord.com", timeout=5), "POST", path,
                          {"Content-Type": "application/json"}, json.dumps(payload).encode())
        if not result.get("id"):
            raise RuntimeError

    with db:
        db.execute("CREATE TABLE IF NOT EXISTS baseline(singleton INTEGER PRIMARY KEY, ms INTEGER)")
        db.execute("INSERT OR IGNORE INTO baseline VALUES (1, ?)", (int(time.time()*1000),))
    since = db.execute("SELECT ms FROM baseline WHERE singleton=1").fetchone()[0]
    while True:
        for kind, monitor in monitors.items():
            try:
                poll(db, lambda offset: fetch(monitor, offset), send, since, monitor, kind)
                print("poll ok", kind, flush=True)
            except Exception as err:
                print("poll failed", kind, type(err).__name__, flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
