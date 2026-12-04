#!/usr/bin/env python3
# S3 버킷 객체 수·크기를 ListObjectsV2로 세어 node-exporter textfile로 씀 (lgtm role, docs/lgtm.md "S3 객체 수")
# CloudWatch NumberOfObjects는 하루 한 번이라 업로드 직후 개수를 볼 수 없어서 1분마다 직접 셈
# 표준 라이브러리만 씀(SigV4 서명 직접). 키·리전·버킷·출력 경로는 환경 변수 (systemd EnvironmentFile)
import datetime
import hashlib
import hmac
import os
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

NS = "{http://s3.amazonaws.com/doc/2006-03-01/}"


def sign(key, msg):
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def list_page(bucket, region, ak, sk, token):
    host = f"s3.{region}.amazonaws.com"
    params = {"list-type": "2", "max-keys": "1000"}
    if token:
        params["continuation-token"] = token
    query = "&".join(f"{urllib.parse.quote(k, safe='-_.~')}={urllib.parse.quote(v, safe='-_.~')}"
                     for k, v in sorted(params.items()))
    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    payload = hashlib.sha256(b"").hexdigest()
    path = "/" + urllib.parse.quote(bucket)
    headers = f"host:{host}\nx-amz-content-sha256:{payload}\nx-amz-date:{amz_date}\n"
    signed = "host;x-amz-content-sha256;x-amz-date"
    creq = f"GET\n{path}\n{query}\n{headers}\n{signed}\n{payload}"
    scope = f"{day}/{region}/s3/aws4_request"
    sts = f"AWS4-HMAC-SHA256\n{amz_date}\n{scope}\n{hashlib.sha256(creq.encode()).hexdigest()}"
    k = sign(sign(sign(sign(("AWS4" + sk).encode(), day), region), "s3"), "aws4_request")
    sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(f"https://{host}{path}?{query}", headers={
        "x-amz-date": amz_date,
        "x-amz-content-sha256": payload,
        "Authorization": f"AWS4-HMAC-SHA256 Credential={ak}/{scope}, SignedHeaders={signed}, Signature={sig}",
    })
    with urllib.request.urlopen(req, timeout=20) as r:
        return ET.fromstring(r.read())


def count(bucket, region, ak, sk):
    objects, size, token = 0, 0, None
    while True:
        root = list_page(bucket, region, ak, sk, token)
        for c in root.iter(NS + "Contents"):
            objects += 1
            size += int(c.findtext(NS + "Size", "0"))
        if root.findtext(NS + "IsTruncated") != "true":
            return objects, size
        token = root.findtext(NS + "NextContinuationToken")


def main():
    region = os.environ["S3_REGION"]
    ak, sk = os.environ["S3_ACCESS_KEY_ID"], os.environ["S3_SECRET_ACCESS_KEY"]
    buckets = os.environ["S3_BUCKETS"].split()
    out = os.environ["S3_TEXTFILE"]
    lines = [
        "# HELP orbit_s3_objects S3 버킷 객체 수 (ListObjectsV2)",
        "# TYPE orbit_s3_objects gauge",
        "# HELP orbit_s3_bytes S3 버킷 객체 크기 합",
        "# TYPE orbit_s3_bytes gauge",
        "# HELP orbit_s3_list_success 마지막 목록 조회 성공 1, 실패 0",
        "# TYPE orbit_s3_list_success gauge",
        "# HELP orbit_s3_list_timestamp_seconds 마지막 조회 시각",
        "# TYPE orbit_s3_list_timestamp_seconds gauge",
    ]
    failed = False
    for b in buckets:
        try:
            n, s = count(b, region, ak, sk)
            lines += [f'orbit_s3_objects{{bucket="{b}"}} {n}', f'orbit_s3_bytes{{bucket="{b}"}} {s}',
                      f'orbit_s3_list_success{{bucket="{b}"}} 1']
        except Exception as e:  # 실패해도 다른 버킷과 성공 여부는 씀. 개수는 비워 둠(0으로 보이지 않게)
            print(f"{b}: {e}", file=sys.stderr)
            lines.append(f'orbit_s3_list_success{{bucket="{b}"}} 0')
            failed = True
        lines.append(f'orbit_s3_list_timestamp_seconds{{bucket="{b}"}} {int(time.time())}')
    tmp = out + ".tmp"
    with open(tmp, "w") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, out)   # node-exporter가 반쯤 쓴 파일을 읽지 않게
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
