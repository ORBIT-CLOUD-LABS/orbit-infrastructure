# ---------------------------------------------------------------------------
# 펌웨어 Origin 버킷 요청 지표 (CloudWatch AWS/S3, 1분 단위)
# Grafana [Infra] AWS 현황의 펌웨어 업로드 수·Origin 요청·내보낸 양 패널이 읽는다.
# 사용자 지정 지표 요금(지표당 월 단위, 요청이 있는 시간만)이 붙는다.
# ---------------------------------------------------------------------------
resource "aws_s3_bucket_metric" "firmware_requests" {
  bucket = local.firmware_bucket_id
  name   = "EntireBucket"
}
