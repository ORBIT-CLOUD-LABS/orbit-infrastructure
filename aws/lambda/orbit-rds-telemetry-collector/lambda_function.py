import datetime, decimal, json, os, ssl
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
import pymysql

BUCKET = os.environ["LAKE_BUCKET"]
WATERMARK_KEY = "state/watermark.json"
DEFAULT_TS = "1970-01-01 00:00:00.000"
# 한 번에 가져오는 최대 행 수. 부하 시험 차량(2,500대)이 10분마다 모두 들어오도록 여유 있게 둔다
ROW_LIMIT = 5000

s3 = boto3.client("s3", region_name="ap-northeast-2", config=Config(s3={"addressing_style": "path"}))


def json_default(obj):
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    if isinstance(obj, decimal.Decimal):
        return float(obj)
    return str(obj)


def load_watermark():
    try:
        res = s3.get_object(Bucket=BUCKET, Key=WATERMARK_KEY)
        return json.loads(res["Body"].read().decode("utf-8"))
    except ClientError as e:
        if e.response["Error"]["Code"] in ("NoSuchKey", "404"):
            return {}
        raise


def save_watermark(wm):
    s3.put_object(
        Bucket=BUCKET,
        Key=WATERMARK_KEY,
        Body=json.dumps(wm, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )


def get_db_connection():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return pymysql.connect(
        host=os.environ["DB_HOST"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        port=3306,
        charset="utf8mb4",
        ssl=ctx,
        connect_timeout=5,
        read_timeout=10,
        cursorclass=pymysql.cursors.DictCursor,
    )


def fmt_ts(val, fallback):
    if isinstance(val, datetime.datetime):
        return val.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
    return fallback


def lambda_handler(event, context):
    wm = load_watermark()
    last_ts = wm.get("last_status_updated_at", DEFAULT_TS)
    last_event_id = int(wm.get("last_event_id", 0))
    last_cmp_ts = wm.get("last_campaign_changed_at", DEFAULT_TS)
    last_rev_ts = wm.get("last_artifact_revoked_at", DEFAULT_TS)

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    ingested_at = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT external_id, model, factory, hw_version, region,
                       current_version, latitude, longitude, location_updated_at,
                       assigned_edge_id, downloaded_edge_id,
                       campaign_id, result, failure_reason, failure_detail,
                       last_seen_at, finished_at, updated_at
                FROM vehicle_status
                WHERE updated_at > %s ORDER BY updated_at ASC LIMIT %s
                """,
                (last_ts, ROW_LIMIT),
            )
            status_rows = cur.fetchall()

            cur.execute(
                """
                SELECT e.id, v.external_id, v.model, v.factory, v.region,
                       e.campaign_id, e.result, e.failure_reason, e.failure_detail,
                       e.edge_id, e.finished_at, e.recorded_at
                FROM vehicle_event e JOIN vehicle v ON v.id = e.vehicle_id
                WHERE e.id > %s ORDER BY e.id ASC LIMIT %s
                """,
                (last_event_id, ROW_LIMIT),
            )
            event_rows = cur.fetchall()

            # 카나리 승격·자동 중단(PAUSED)·재개 이력 (V17)
            cur.execute(
                """
                SELECT c.id AS campaign_id, c.name AS campaign_name, c.model,
                       a.version AS current_version, c.status AS campaign_status,
                       c.rollout_current_stage, c.last_change_action,
                       c.last_change_trigger, c.last_changed_at,
                       c.last_change_success_count, c.last_change_failure_count
                FROM campaign c JOIN artifact a ON a.id = c.artifact_id
                WHERE c.last_changed_at IS NOT NULL AND c.last_changed_at > %s
                ORDER BY c.last_changed_at ASC LIMIT 100
                """,
                (last_cmp_ts,),
            )
            cmp_rows = cur.fetchall()

            # 펌웨어 Artifact 폐기(REVOKED) 감사 이력 (V21)
            cur.execute(
                """
                SELECT id, model, version AS current_version, status AS campaign_status,
                       revoked_at, revoke_reason
                FROM artifact
                WHERE revoked_at IS NOT NULL AND revoked_at > %s
                ORDER BY revoked_at ASC LIMIT 100
                """,
                (last_rev_ts,),
            )
            rev_rows = cur.fetchall()
    finally:
        conn.close()

    records = []
    new_last_ts, new_last_event_id = last_ts, last_event_id
    new_last_cmp_ts, new_last_rev_ts = last_cmp_ts, last_rev_ts

    for r in status_rows:
        r["record_type"], r["ingested_at"] = "vehicle_status", ingested_at
        records.append(r)
        new_last_ts = fmt_ts(r.get("updated_at"), new_last_ts)

    for r in event_rows:
        r["record_type"], r["ingested_at"] = "vehicle_event", ingested_at
        records.append(r)
        if int(r["id"]) > new_last_event_id:
            new_last_event_id = int(r["id"])

    for r in cmp_rows:
        r["record_type"], r["ingested_at"] = "campaign_change", ingested_at
        records.append(r)
        new_last_cmp_ts = fmt_ts(r.get("last_changed_at"), new_last_cmp_ts)

    for r in rev_rows:
        r["record_type"], r["ingested_at"] = "artifact_revoked", ingested_at
        records.append(r)
        new_last_rev_ts = fmt_ts(r.get("revoked_at"), new_last_rev_ts)

    landing_key = None
    if records:
        landing_key = f"landing/batch_{now_utc.strftime('%Y%m%dT%H%M%SZ')}.json"
        s3.put_object(
            Bucket=BUCKET,
            Key=landing_key,
            Body=json.dumps(records, default=json_default, ensure_ascii=False).encode("utf-8"),
            ContentType="application/json",
        )
        save_watermark({
            "last_status_updated_at": new_last_ts,
            "last_event_id": new_last_event_id,
            "last_campaign_changed_at": new_last_cmp_ts,
            "last_artifact_revoked_at": new_last_rev_ts,
            "updated_at_utc": ingested_at,
        })

    return {
        "status_rows": len(status_rows),
        "event_rows": len(event_rows),
        "campaign_changes": len(cmp_rows),
        "artifact_revocations": len(rev_rows),
        "landing_key": landing_key,
    }