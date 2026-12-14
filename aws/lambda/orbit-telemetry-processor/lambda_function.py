import json, math, os, urllib.parse
import boto3

s3 = boto3.client("s3", region_name="ap-northeast-2")
firehose = boto3.client("firehose", region_name="ap-northeast-2")
sqs = boto3.client("sqs", region_name="ap-northeast-2")

FIREHOSE_STREAM = os.environ["FIREHOSE_STREAM"]
ALERT_QUEUE_URL = os.environ["ALERT_QUEUE_URL"]
CDN_EDGES = {
    "edge-seoul": (37.5665, 126.9780),
    "edge-daejeon": (36.3504, 127.3845),
    "edge-busan": (35.1796, 129.0756),
}


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 1)


def classify_region(lat, lon):
    if not (33.0 <= lat <= 39.0 and 124.0 <= lon <= 132.0):
        return "영역외", "OUT_OF_BOUNDS"
    if lat < 34.0:
        return "제주", None
    if lat >= 37.0:
        return ("수도권", None) if lon < 127.6 else ("강원", None)
    if lat >= 36.0 and lon < 128.0:
        return "충청", None
    if lat < 36.0 and lon < 127.7:
        return "호남", None
    return "영남", None


def enrich_record(raw):
    cleaned = {k: v for k, v in raw.items() if v is not None and v != ""}
    cleaned["schema_version"] = "v2"
    lat, lon = cleaned.get("latitude"), cleaned.get("longitude")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        zone, anomaly = classify_region(lat, lon)
        cleaned["region_zone"] = zone
        if anomaly:
            cleaned["anomaly_flag"] = anomaly
        dists = {eid: haversine_km(lat, lon, elat, elon) for eid, (elat, elon) in CDN_EDGES.items()}
        nearest_id = min(dists, key=dists.get)
        cleaned["nearest_edge_id"] = nearest_id
        cleaned["nearest_edge_km"] = dists[nearest_id]
        assigned = cleaned.get("assigned_edge_id")
        if assigned in dists:
            cleaned["assigned_edge_km"] = dists[assigned]
            cleaned["edge_mismatch"] = (assigned != nearest_id)
        else:
            cleaned["edge_mismatch"] = False
    return cleaned


def lambda_handler(event, context):
    total_sent, total_alerts = 0, 0
    for s3_event in event.get("Records", []):
        bucket = s3_event["s3"]["bucket"]["name"]
        key = urllib.parse.unquote_plus(s3_event["s3"]["object"]["key"])
        if not key.startswith("landing/"):
            continue
        rows = json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8"))

        batch = []
        failed_samples, campaign_events, revoked_artifacts = [], [], []
        failed_count = mismatch_count = oob_count = 0

        for row in rows:
            enriched = enrich_record(row)
            batch.append({"Data": (json.dumps(enriched, ensure_ascii=False) + "\n").encode("utf-8")})
            rtype = enriched.get("record_type")

            if rtype == "campaign_change":
                campaign_events.append({
                    "campaign": enriched.get("campaign_name"),
                    "model": enriched.get("model"),
                    "ver": enriched.get("current_version"),
                    "action": enriched.get("last_change_action"),
                    "trigger": enriched.get("last_change_trigger"),
                    "stage": enriched.get("rollout_current_stage"),
                    "ok": enriched.get("last_change_success_count"),
                    "fail": enriched.get("last_change_failure_count"),
                })
            elif rtype == "artifact_revoked":
                revoked_artifacts.append({
                    "model": enriched.get("model"),
                    "ver": enriched.get("current_version"),
                    "reason": enriched.get("revoke_reason"),
                })
            else:
                if enriched.get("result") == "FAILED":
                    failed_count += 1
                    if len(failed_samples) < 3:
                        failed_samples.append({
                            "vehicle": enriched.get("external_id"),
                            "reason": enriched.get("failure_reason", "UNKNOWN"),
                            "zone": enriched.get("region_zone", "-"),
                        })
                if enriched.get("edge_mismatch") is True:
                    mismatch_count += 1
                if enriched.get("anomaly_flag") == "OUT_OF_BOUNDS":
                    oob_count += 1

            if len(batch) == 500:
                firehose.put_record_batch(DeliveryStreamName=FIREHOSE_STREAM, Records=batch)
                total_sent += len(batch)
                batch = []
        if batch:
            firehose.put_record_batch(DeliveryStreamName=FIREHOSE_STREAM, Records=batch)
            total_sent += len(batch)

        # 핵심 이벤트(카나리 변경 · 펌웨어 폐기 · FAILED · 좌표 이탈)가 있을 때만 알림 발송
        if campaign_events or revoked_artifacts or failed_count > 0 or oob_count > 0:
            sqs.send_message(
                QueueUrl=ALERT_QUEUE_URL,
                MessageBody=json.dumps({
                    "source_key": key,
                    "total_rows": len(rows),
                    "campaign_events": campaign_events,
                    "revoked_artifacts": revoked_artifacts,
                    "failed_count": failed_count,
                    "failed_samples": failed_samples,
                    "mismatch_count": mismatch_count,
                    "out_of_bounds_count": oob_count,
                }, ensure_ascii=False),
            )
            total_alerts += 1

    return {"firehose_records_sent": total_sent, "sqs_alert_batches_sent": total_alerts}