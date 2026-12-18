import datetime
import json
import os
import urllib.parse
import urllib.request

import boto3

# 임베드 왼쪽 컬러 바 (와쥬 알림과 같은 방식)
COLOR_OK = 0x2ECC71      # 초록: 정상
COLOR_WARN = 0xF1C40F    # 노랑: 주의 (터널 일부 DOWN 등)
COLOR_CRIT = 0xE74C3C    # 빨강: 경고 (비용 초과, 퍼블릭 RDS 등)

HOURS_PER_MONTH = 730
RDS_ENGINE = {"mysql": "MySQL", "postgres": "PostgreSQL", "mariadb": "MariaDB"}


def get_unit_price(pricing, cache, service, usagetype, extra=None):
    """AWS Price List API에서 온디맨드 단가(USD)를 조회. 실패하면 None."""
    key = (service, usagetype, tuple(sorted((extra or {}).items())))
    if key in cache:
        return cache[key]
    price = None
    try:
        filters = [{"Type": "TERM_MATCH", "Field": "usagetype", "Value": usagetype}]
        for k, v in (extra or {}).items():
            filters.append({"Type": "TERM_MATCH", "Field": k, "Value": v})
        items = pricing.get_products(ServiceCode=service, Filters=filters, MaxResults=10)["PriceList"]
        for raw in items:
            prod = json.loads(raw)
            for term in prod.get("terms", {}).get("OnDemand", {}).values():
                for dim in term["priceDimensions"].values():
                    usd = float(dim["pricePerUnit"].get("USD", "0"))
                    if usd > 0:
                        price = usd
                        break
                if price:
                    break
            if price:
                break
    except Exception as e:
        print(f"pricing lookup failed {service} {usagetype}: {e!r}")
    cache[key] = price
    return price


def estimate_burn_rate(ec2, rds_list, vpn_cnt, vpces):
    """지금 켜져 있는 리소스 × 시간당 단가. (항목, 수량설명, $/h) 목록과 실패 항목을 반환."""
    pricing = boto3.client("pricing", region_name="us-east-1")
    cache, rows, missing = {}, [], []
    pfx = "APN2"  # 서울 리전 usagetype 접두어

    def add(label, qty, usagetype, service, extra=None, per_month=False, mult=1.0):
        unit = get_unit_price(pricing, cache, service, usagetype, extra)
        if unit is None:
            missing.append(label)
            return
        hourly = unit * mult / (HOURS_PER_MONTH if per_month else 1)
        rows.append((label, qty, hourly))

    # EC2 (running만 과금)
    types = {}
    for r in ec2.describe_instances(
        Filters=[{"Name": "instance-state-name", "Values": ["running"]}]
    )["Reservations"]:
        for i in r["Instances"]:
            types[i["InstanceType"]] = types.get(i["InstanceType"], 0) + 1
    for t, n in types.items():
        add(f"EC2 {t}", f"x{n}", f"{pfx}-BoxUsage:{t}", "AmazonEC2",
            {"operation": "RunInstances"}, mult=n)

    # EBS (인스턴스가 꺼져 있어도 과금)
    gb = {}
    for v in ec2.describe_volumes()["Volumes"]:
        gb[v["VolumeType"]] = gb.get(v["VolumeType"], 0) + v["Size"]
    for vt, size in gb.items():
        add(f"EBS {vt}", f"{size}GB", f"{pfx}-EBS:VolumeUsage.{vt}", "AmazonEC2",
            per_month=True, mult=size)

    # RDS 인스턴스 + 스토리지
    for d in rds_list:
        if d.get("DBInstanceStatus") == "stopped":
            continue
        cls, multi = d["DBInstanceClass"], d.get("MultiAZ", False)
        engine = RDS_ENGINE.get(d.get("Engine", ""), "MySQL")
        add(f"RDS {cls}", "Multi-AZ" if multi else "x1",
            f"{pfx}-{'Multi-AZUsage' if multi else 'InstanceUsage'}:{cls}", "AmazonRDS",
            {"databaseEngine": engine})
        st, size = d.get("StorageType", "gp2").upper(), d.get("AllocatedStorage", 0)
        add(f"RDS {st.lower()}", f"{size}GB",
            f"{pfx}-RDS:{'Multi-AZ-' if multi else ''}{st}-Storage", "AmazonRDS",
            per_month=True, mult=size)

    # Site-to-Site VPN
    if vpn_cnt:
        add("VPN", f"x{vpn_cnt}", f"{pfx}-VPN-Usage-Hours:ipsec.1", "AmazonVPC", mult=vpn_cnt)

    # Interface 엔드포인트 (AZ마다 ENI 1개씩 과금, Gateway 엔드포인트는 무료)
    enis = sum(len(e.get("NetworkInterfaceIds", [])) for e in vpces
               if e.get("VpcEndpointType") == "Interface")
    if enis:
        add("VPCE", f"{enis}AZ", f"{pfx}-VpcEndpoint-Hours", "AmazonVPC", mult=enis)

    # NAT Gateway
    try:
        nat = len(ec2.describe_nat_gateways(
            Filter=[{"Name": "state", "Values": ["available"]}])["NatGateways"])
        if nat:
            add("NAT GW", f"x{nat}", f"{pfx}-NatGateway-Hours", "AmazonEC2", mult=nat)
    except Exception as e:
        print(f"nat check failed: {e!r}")
        missing.append("NAT GW")

    # 퍼블릭 IPv4 (사용 중 + 미연결 EIP 모두 과금)
    try:
        ips = set()
        for ni in ec2.describe_network_interfaces()["NetworkInterfaces"]:
            for a in ni.get("PrivateIpAddresses", []):
                if a.get("Association", {}).get("PublicIp"):
                    ips.add(a["Association"]["PublicIp"])
        for a in ec2.describe_addresses()["Addresses"]:
            ips.add(a["PublicIp"])
        if ips:
            add("Public IPv4", f"x{len(ips)}", f"{pfx}-PublicIPv4:InUseAddress", "AmazonVPC",
                mult=len(ips))
    except Exception as e:
        print(f"ipv4 check failed: {e!r}")
        missing.append("Public IPv4")

    rows.sort(key=lambda r: r[2], reverse=True)
    return rows, missing


def lambda_handler(event, context):
    webhook = os.environ["DISCORD_WEBHOOK_URL"]
    credit_total = float(os.environ.get("CREDIT_TOTAL_USD", "1000"))
    credit_start = os.environ.get("CREDIT_START_DATE", "2026-11-19")
    daily_limit = float(os.environ.get("DAILY_LIMIT_USD", "5"))
    vault_bucket = os.environ.get("VAULT_SNAPSHOT_BUCKET", "orbit-vault-snapshot-prod")
    region = os.environ.get("TARGET_REGION", "ap-northeast-2")

    # Cost Explorer 는 UTC 날짜 기준
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    today = now_utc.date()
    yesterday = today - datetime.timedelta(days=1)
    # 1일에 실행되면 '이번 달'은 지난달 전체를 의미
    month_start = today.replace(day=1) if today.day > 1 else yesterday.replace(day=1)

    ce = boto3.client("ce", region_name="us-east-1")
    usage_filter = {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Usage"]}}

    # 1. 최근 14일 서비스별 일별 사용량 (어제 내역 + 추이 그래프를 한 번에)
    days = ce.get_cost_and_usage(
        TimePeriod={"Start": (today - datetime.timedelta(days=14)).isoformat(),
                    "End": today.isoformat()},
        Granularity="DAILY",
        Metrics=["UnblendedCost"],
        Filter=usage_filter,
        GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
    )["ResultsByTime"]

    def day_sum(d):
        return sum(float(g["Metrics"]["UnblendedCost"]["Amount"]) for g in d.get("Groups", []))

    trend = [(d["TimePeriod"]["Start"], day_sum(d)) for d in days]

    last = days[-1] if days else {}
    groups = [(g["Keys"][0], float(g["Metrics"]["UnblendedCost"]["Amount"]))
              for g in last.get("Groups", [])]
    y_items = sorted(groups, key=lambda x: x[1], reverse=True)
    y_total = sum(v for _, v in y_items)

    # 2. 이번 달 누적 / 크레딧 잔여
    def total_cost(start: str) -> float:
        res = ce.get_cost_and_usage(
            TimePeriod={"Start": start, "End": today.isoformat()},
            Granularity="MONTHLY",
            Metrics=["UnblendedCost"],
            Filter=usage_filter,
        )["ResultsByTime"]
        return sum(float(r["Total"]["UnblendedCost"]["Amount"]) for r in res)

    mtd_total = total_cost(month_start.isoformat())
    credit_left = max(credit_total - total_cost(credit_start), 0.0)

    # 3. 활성 리소스 (서울 리전)
    ec2 = boto3.client("ec2", region_name=region)
    rds = boto3.client("rds", region_name=region)

    ec2_cnt = sum(
        len(r["Instances"])
        for r in ec2.describe_instances(
            Filters=[{"Name": "instance-state-name",
                      "Values": ["pending", "running", "stopping", "stopped"]}]
        )["Reservations"]
    )
    rds_list = rds.describe_db_instances()["DBInstances"]
    rds_cnt = len(rds_list)
    public_rds = sum(1 for d in rds_list if d.get("PubliclyAccessible"))

    vpces = ec2.describe_vpc_endpoints(
        Filters=[{"Name": "vpc-endpoint-state", "Values": ["pending", "available"]}]
    )["VpcEndpoints"]
    vpce_cnt = len(vpces)
    vpns = ec2.describe_vpn_connections(
        Filters=[{"Name": "state", "Values": ["pending", "available"]}]
    )["VpnConnections"]
    vpn_cnt = len(vpns)

    unattached_ebs = len(
        ec2.describe_volumes(Filters=[{"Name": "status", "Values": ["available"]}])["Volumes"]
    )
    unassoc_eip = sum(1 for a in ec2.describe_addresses()["Addresses"] if "AssociationId" not in a)

    # 4. VPN 터널 상태
    # 설계(#122): 주 터널만 붙이고 예비 터널은 평소 DOWN(수동 전환용).
    # 정책 기반이라 두 터널이 동시에 붙으면 응답이 버려지므로, 둘 다 UP도 이상 상태로 본다.
    # ※ 두 터널 모두 UP 으로 운영하도록 설계를 바꿨다면 아래 "both" 판정을 정상으로 바꿀 것
    primary_ip = os.environ.get("VPN_PRIMARY_TUNNEL_IP", "")
    vpn_state = "none"
    if vpns:
        tel = vpns[0].get("VgwTelemetry", [])
        primary = next((t for t in tel if t.get("OutsideIpAddress") == primary_ip), tel[0] if tel else None)
        backup = next((t for t in tel if t is not primary), None)
        p_up = bool(primary) and primary["Status"] == "UP"
        b_up = bool(backup) and backup["Status"] == "UP"
        if p_up and not b_up:
            vpn_state, vpn_line = "normal", "주: UP / 예비: 대기"
        elif b_up and not p_up:
            vpn_state, vpn_line = "backup", "주: DOWN / 예비: UP (수동 전환)"
        elif p_up and b_up:
            vpn_state, vpn_line = "both", "주: UP / 예비: UP (동시 연결)"
        else:
            vpn_state, vpn_line = "down", "주: DOWN / 예비: DOWN"
    else:
        vpn_line = "활성 VPN 없음"

    # 5. Vault 스냅샷 최근 백업
    snap_stale = False
    try:
        s3 = boto3.client("s3", region_name=region)
        objs = s3.list_objects_v2(Bucket=vault_bucket, Prefix="vault/").get("Contents", [])
        snaps = [o for o in objs if o["Key"].endswith(".snap")]
        if snaps:
            latest = max(snaps, key=lambda o: o["LastModified"])
            age_h = (now_utc - latest["LastModified"]).total_seconds() / 3600.0
            snap_stale = age_h > 26.0
            snap_line = f"{age_h:.1f}시간 전 {'⚠️' if snap_stale else '✅'}"
        else:
            snap_line = "백업 없음 ⚠️"
            snap_stale = True
    except Exception as e:
        print(f"vault snapshot check failed: {e!r}")
        snap_line = "조회 실패"

    # 5-1. 현재 지출 속도 (켜져 있는 리소스 × 시간당 단가)
    try:
        burn_rows, burn_missing = estimate_burn_rate(ec2, rds_list, vpn_cnt, vpces)
    except Exception as e:
        print(f"burn rate failed: {e!r}")
        burn_rows, burn_missing = [], ["전체"]
    burn_hourly = sum(h for _, _, h in burn_rows)

    # 6. 상태 판정 → 카드 색
    critical = []   # 빨강 (@here)
    caution = []    # 노랑
    if y_total >= daily_limit:
        critical.append(f"일일 사용량 ${y_total:.2f} (${daily_limit:.0f} 초과)")
    if public_rds > 0:
        critical.append(f"퍼블릭 RDS {public_rds}대 감지")
    if vpn_state == "down":
        critical.append("VPN 주·예비 터널 모두 DOWN (RDS·S3 연결 끊김)")
    if vpn_state == "both":
        critical.append("VPN 두 터널 동시 연결 — 응답이 버려질 수 있음, 하나 내리기 (#122)")
    if snap_stale:
        critical.append("Vault 스냅샷 26시간 이상 미갱신")
    if unattached_ebs > 0 or unassoc_eip > 0:
        caution.append(f"미연결 EBS {unattached_ebs}개 / EIP {unassoc_eip}개")
    if vpn_state == "backup":
        caution.append("VPN 예비 터널로 운영 중 — 주 터널 복구 후 되돌리기 (docs/fw.md)")

    if critical:
        color, status = COLOR_CRIT, "경고"
    elif caution:
        color, status = COLOR_WARN, "주의"
    else:
        color, status = COLOR_OK, "정상"

    # 7. 임베드 구성
    # 서비스 이름 줄이기 (코드 블록 표 폭 맞추기용)
    short_names = {
        "Amazon Virtual Private Cloud": "VPC",
        "Amazon Relational Database Service": "RDS",
        "Amazon Elastic Compute Cloud - Compute": "EC2 - Compute",
        "EC2 - Other": "EC2 - Other",
        "AWS Cost Explorer": "Cost Explorer",
        "AWS Key Management Service": "KMS",
        "Amazon Simple Storage Service": "S3",
        "AmazonCloudWatch": "CloudWatch",
        "AWS Lambda": "Lambda",
        "Amazon Elastic Load Balancing": "ELB",
        "Amazon Simple Queue Service": "SQS",
        "Amazon Simple Notification Service": "SNS",
    }

    def short(name: str) -> str:
        s = short_names.get(name) or name.replace("Amazon ", "").replace("AWS ", "")
        return s if len(s) <= 18 else s[:17] + "…"

    rows = [(short(n), c) for n, c in y_items if c >= 0.01][:10]
    if rows:
        table_lines = [f"{'Service':<18}{'Cost':>8}", "-" * 26]
        table_lines += [f"{n:<18}{'$' + format(c, '.2f'):>8}" for n, c in rows]
        table_lines += ["-" * 26, f"{'Total':<18}{'$' + format(y_total, '.2f'):>8}"]
        table = "```\n" + "\n".join(table_lines) + "\n```"
    else:
        table = "$0.01 이상 사용 항목 없음"

    if burn_rows:
        burn_lines = [f"{'Resource':<16}{'Qty':>7}{'$/h':>9}", "-" * 32]
        burn_lines += [f"{n[:16]:<16}{q[:7]:>7}{'$' + format(h, '.3f'):>9}"
                       for n, q, h in burn_rows]
        burn_lines += ["-" * 32, f"{'Total':<16}{'':>7}{'$' + format(burn_hourly, '.3f'):>9}"]
        burn_table = "```\n" + "\n".join(burn_lines) + "\n```"
    else:
        burn_table = "단가 조회 실패 (Lambda 권한 확인)"
    burn_note = "데이터 전송·요청·KMS 등 사용량 요금 제외"
    if burn_missing:
        burn_note += f" · 조회 실패: {', '.join(burn_missing)}"
    burn_table = (burn_table + f"\n*{burn_note}*")[:1024]

    embed = {
        "title": "📊 [AWS] 일일 영수증 & 헬스 리포트",
        "description": (
            f"`orbit-cloud-labs / {region} / 데이터 {yesterday.isoformat()} (UTC 기준)`\n\n"
            f"💵 **어제 사용량** `${y_total:.2f}` · 상태 `{status}`\n"
            f"📅 **이번 달 누적** `${mtd_total:.2f}` (잔여 `~${credit_left:.1f}`)\n"
            f"⏱️ **현재 지출 속도** `~${burn_hourly:.3f}/h` (하루 `~${burn_hourly * 24:.2f}`)\n"
            f"🩺 **인프라 헬스** VPN `{vpn_line}` · Vault 백업 `{snap_line}`\n"
            f"🖥️ **활성 리소스** EC2 `{ec2_cnt}` · RDS `{rds_cnt}` · VPN `{vpn_cnt}` · VPCE `{vpce_cnt}`"
        ),
        "color": color,
        "fields": [
            {"name": "⏱️ 지금 켜진 리소스 (시간당)", "value": burn_table, "inline": False},
            {"name": "🧾 어제 서비스별 내역", "value": table[:1024], "inline": False},
        ],
        "footer": {"text": "Cost Explorer · UnblendedCost (크레딧·세금 제외) · 최근 날짜는 집계 중일 수 있음"},
        "timestamp": now_utc.isoformat(),
    }

    # 최근 14일 추이 그래프
    if trend:
        chart = {
            "type": "line",
            "data": {"labels": [d[5:] for d, _ in trend],
                     "datasets": [{"data": [round(v, 2) for _, v in trend], "fill": True,
                                   "borderColor": "#8b7cf6",
                                   "backgroundColor": "rgba(139,124,246,0.15)"}]},
            "options": {"legend": {"display": False}},
        }
        embed["image"] = {"url": "https://quickchart.io/chart?" + urllib.parse.urlencode(
            {"c": json.dumps(chart), "w": 600, "h": 260, "bkg": "#2b2d31"})}

    embeds = [embed]

    if critical or caution:
        embeds.append({
            "title": "🚨 [AWS] 확인 필요" if critical else "⚠️ [AWS] 확인 필요",
            "description": "\n".join(f"- {w}" for w in critical + caution),
            "color": color,
        })

    # 빨강(critical)일 때만 @here
    payload = {"embeds": embeds, "allowed_mentions": {"parse": []}}
    if critical:
        payload["content"] = "@here 확인이 필요한 항목이 있어요"
        payload["allowed_mentions"] = {"parse": ["everyone"]}

    req = urllib.request.Request(
        webhook,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return {
            "status": resp.status,
            "yesterday_usd": round(y_total, 2),
            "health": status,
            "warnings": critical + caution,
        }