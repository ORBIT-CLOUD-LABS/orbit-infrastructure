# ---------------------------------------------------------------------------
# 차량 텔레메트리 파이프라인 (지도 뷰어 orbit-telemetry-map 의 데이터 출처)
#
#   EventBridge(10분) → collector Lambda(VPC 안, RDS 증분 조회) → S3 landing/
#   → S3 이벤트 → processor Lambda(VPC 밖, 정제·권역 태깅) → Firehose → S3 raw/
#                                                       └→ SQS(이상 요약) → notifier Lambda → Discord
#   Athena 는 Glue 테이블 orbit_telemetry.vehicle_telemetry 로 raw/ 를 조회한다.
#
# 콘솔에서 만든 리소스를 그대로 옮긴 것이다. 이름의 무작위 접미사와 콘솔 자동 생성 정책 이름,
# 보안 그룹 이름의 오타(telemery)는 바꾸면 교체되므로 그대로 둔다.
# 기존 리소스 연결은 imports_console.tf 의 import 블록이 맡는다.
# ---------------------------------------------------------------------------

locals {
  telemetry_bucket_name = "orbit-telemetry-datalake-prod-0504"
  account_id            = data.aws_caller_identity.current.account_id

  lambda_assume_role = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# ---------------------------------------------------------------------------
# 저장소: S3 데이터 레이크 (state/ 책갈피, landing/ 착지, raw/ 적재, errors/, athena-results/)
# ---------------------------------------------------------------------------
resource "aws_s3_bucket" "telemetry" {
  bucket = local.telemetry_bucket_name
}

resource "aws_s3_bucket_public_access_block" "telemetry" {
  bucket = aws_s3_bucket.telemetry.id

  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "telemetry" {
  bucket = aws_s3_bucket.telemetry.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "telemetry" {
  bucket = aws_s3_bucket.telemetry.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
    bucket_key_enabled = true
  }
}

# landing/*.json 이 생기면 processor 를 호출
resource "aws_s3_bucket_notification" "telemetry" {
  bucket = aws_s3_bucket.telemetry.id

  lambda_function {
    id                  = "bf31ab17-6044-4237-86e9-7d87dc6383e4"
    lambda_function_arn = aws_lambda_function.telemetry_processor.arn
    events              = ["s3:ObjectCreated:*"]
    filter_prefix       = "landing/"
    filter_suffix       = ".json"
  }

  depends_on = [aws_lambda_permission.telemetry_processor_s3]
}

# ---------------------------------------------------------------------------
# 네트워크: collector Lambda 전용 보안 그룹
# RDS(3306)·S3 엔드포인트(443) 인바운드는 rds.tf · network.tf 의 보안 그룹에 함께 선언한다.
# ---------------------------------------------------------------------------
resource "aws_security_group" "telemetry_lambda" {
  name        = "orbit-telemery-lambda-sg"
  description = "Telemetry VPC Lambda to RDS and S3 VPCE"
  vpc_id      = aws_vpc.orbit.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# ---------------------------------------------------------------------------
# 수집: collector Lambda (VPC 안, pymysql 레이어, 읽기 전용 DB 계정 telemetry_ro)
# ---------------------------------------------------------------------------
data "archive_file" "telemetry_collector" {
  type        = "zip"
  source_file = "${path.module}/../lambda/orbit-rds-telemetry-collector/lambda_function.py"
  output_path = "${path.module}/.build/orbit-rds-telemetry-collector.zip"
}

# 레이어 버전은 바꿀 수 없는(immutable) 리소스라 Terraform 으로 다시 만들지 않고 참조만 한다.
data "aws_lambda_layer_version" "pymysql" {
  layer_name = "orbit-pymysql-layer"
  version    = 1
}

resource "aws_cloudwatch_log_group" "telemetry_collector" {
  name = "/aws/lambda/orbit-rds-telemetry-collector"
}

resource "aws_iam_role" "telemetry_collector" {
  name               = "orbit-rds-telemetry-collector-role-js2lk5of"
  path               = "/service-role/"
  assume_role_policy = local.lambda_assume_role
}

resource "aws_iam_policy" "telemetry_collector_logs" {
  name = "AWSLambdaBasicExecutionRole-70b9fffc-139c-4906-b9e8-9ba9fc79ac42"
  path = "/service-role/"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "logs:CreateLogGroup"
        Resource = "arn:aws:logs:${var.aws_region}:${local.account_id}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = ["${aws_cloudwatch_log_group.telemetry_collector.arn}:*"]
      }
    ]
  })
}

resource "aws_iam_policy" "telemetry_collector_vpc" {
  name = "AWSLambdaVPCAccessExecutionRole-1b29e06b-c996-4dd6-b6a7-0c7dbe2a128f"
  path = "/service-role/"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ec2:CreateNetworkInterface", "ec2:DeleteNetworkInterface", "ec2:DescribeNetworkInterfaces"]
      Resource = "*"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "telemetry_collector" {
  for_each = {
    logs        = aws_iam_policy.telemetry_collector_logs.arn
    vpc         = aws_iam_policy.telemetry_collector_vpc.arn
    vpc_managed = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
  }

  role       = aws_iam_role.telemetry_collector.name
  policy_arn = each.value
}

resource "aws_iam_role_policy" "telemetry_collector_s3" {
  name = "OrbitTelemetryLandingS3"
  role = aws_iam_role.telemetry_collector.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = ["s3:GetObject", "s3:PutObject"]
        Resource = [
          "${aws_s3_bucket.telemetry.arn}/landing/*",
          "${aws_s3_bucket.telemetry.arn}/state/*"
        ]
      },
      {
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = aws_s3_bucket.telemetry.arn
        Condition = { StringLike = { "s3:prefix" = ["state/*", "landing/*"] } }
      }
    ]
  })
}

resource "aws_lambda_function" "telemetry_collector" {
  function_name = "orbit-rds-telemetry-collector"
  role          = aws_iam_role.telemetry_collector.arn
  runtime       = "python3.12"
  handler       = "lambda_function.lambda_handler"
  architectures = ["x86_64"]
  memory_size   = 256
  timeout       = 30
  layers        = [data.aws_lambda_layer_version.pymysql.arn]

  filename         = data.archive_file.telemetry_collector.output_path
  source_code_hash = data.archive_file.telemetry_collector.output_base64sha256

  vpc_config {
    subnet_ids         = [aws_subnet.private_2a.id]
    security_group_ids = [aws_security_group.telemetry_lambda.id]
  }

  environment {
    variables = {
      DB_HOST     = aws_db_instance.orbit.address
      DB_NAME     = "vehicle"
      DB_USER     = "telemetry_ro"
      DB_PASSWORD = var.telemetry_db_password
      LAKE_BUCKET = aws_s3_bucket.telemetry.bucket
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.telemetry_collector.name
  }

  depends_on = [aws_iam_role_policy_attachment.telemetry_collector]
}

resource "aws_cloudwatch_event_rule" "telemetry_collector" {
  name                = "orbit-rds-telemetry-schedule"
  schedule_expression = "rate(10 minutes)"
}

resource "aws_cloudwatch_event_target" "telemetry_collector" {
  rule      = aws_cloudwatch_event_rule.telemetry_collector.name
  target_id = "y0nkzg9dl719fuvidc"
  arn       = aws_lambda_function.telemetry_collector.arn
}

resource "aws_lambda_permission" "telemetry_collector_events" {
  statement_id  = "lambda-26a0b1ab-9a3f-4fdd-bb2a-64172f6b92bf"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.telemetry_collector.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.telemetry_collector.arn
}

# ---------------------------------------------------------------------------
# 정제·분기: processor Lambda (VPC 밖)
# ---------------------------------------------------------------------------
data "archive_file" "telemetry_processor" {
  type        = "zip"
  source_file = "${path.module}/../lambda/orbit-telemetry-processor/lambda_function.py"
  output_path = "${path.module}/.build/orbit-telemetry-processor.zip"
}

resource "aws_cloudwatch_log_group" "telemetry_processor" {
  name = "/aws/lambda/orbit-telemetry-processor"
}

resource "aws_iam_role" "telemetry_processor" {
  name               = "orbit-telemetry-processor-role-o7thcjfu"
  path               = "/service-role/"
  assume_role_policy = local.lambda_assume_role
}

resource "aws_iam_policy" "telemetry_processor_logs" {
  name = "AWSLambdaBasicExecutionRole-82435fa5-a3aa-4b85-833d-c8dc9b96f52c"
  path = "/service-role/"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "logs:CreateLogGroup"
        Resource = "arn:aws:logs:${var.aws_region}:${local.account_id}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = ["${aws_cloudwatch_log_group.telemetry_processor.arn}:*"]
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "telemetry_processor_logs" {
  role       = aws_iam_role.telemetry_processor.name
  policy_arn = aws_iam_policy.telemetry_processor_logs.arn
}

resource "aws_iam_role_policy" "telemetry_processor" {
  name = "OrbitTelemetryProcessorPolicy"
  role = aws_iam_role.telemetry_processor.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = ["s3:GetObject"]
        Resource = "${aws_s3_bucket.telemetry.arn}/landing/*"
      },
      {
        Effect   = "Allow"
        Action   = ["firehose:PutRecord", "firehose:PutRecordBatch"]
        Resource = "arn:aws:firehose:${var.aws_region}:*:deliverystream/orbit-telemetry-stream"
      },
      {
        Effect   = "Allow"
        Action   = ["sqs:SendMessage"]
        Resource = "arn:aws:sqs:${var.aws_region}:*:orbit-telemetry-alert-queue"
      }
    ]
  })
}

resource "aws_lambda_function" "telemetry_processor" {
  function_name = "orbit-telemetry-processor"
  role          = aws_iam_role.telemetry_processor.arn
  runtime       = "python3.12"
  handler       = "lambda_function.lambda_handler"
  architectures = ["x86_64"]
  memory_size   = 256
  timeout       = 30

  filename         = data.archive_file.telemetry_processor.output_path
  source_code_hash = data.archive_file.telemetry_processor.output_base64sha256

  environment {
    variables = {
      FIREHOSE_STREAM = aws_kinesis_firehose_delivery_stream.telemetry.name
      # notifier 가 읽는 서울 큐. IAM 정책(OrbitTelemetryProcessorPolicy)도 이 큐만 허용한다
      ALERT_QUEUE_URL = aws_sqs_queue.telemetry_alert.url
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.telemetry_processor.name
  }

  depends_on = [aws_iam_role_policy_attachment.telemetry_processor_logs]
}

resource "aws_lambda_permission" "telemetry_processor_s3" {
  statement_id   = "lambda-a6c3bdaf-25b2-4870-ae88-da755abdc51b"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.telemetry_processor.function_name
  principal      = "s3.amazonaws.com"
  source_arn     = aws_s3_bucket.telemetry.arn
  source_account = local.account_id
}

# ---------------------------------------------------------------------------
# 적재: Firehose (Direct PUT → S3 raw/year=/month=/day=, 60초·1MiB 버퍼, GZIP)
# ---------------------------------------------------------------------------
resource "aws_cloudwatch_log_group" "telemetry_firehose" {
  name = "/aws/kinesisfirehose/orbit-telemetry-stream"
}

resource "aws_iam_role" "telemetry_firehose" {
  name = "KinesisFirehoseServiceRole-orbit-te-ap-northeast-2-1796605227582"
  path = "/service-role/"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "firehose.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# 콘솔이 만든 Firehose 서비스 정책. 실제로 쓰는 건 S3 쓰기와 로그 쓰기뿐이고,
# 나머지(%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%)는 콘솔 템플릿이 남긴 빈 자리다.
# 이관 단계에서는 콘솔 값을 그대로 두고, 정리는 별도 커밋에서 한다.
resource "aws_iam_policy" "telemetry_firehose" {
  name = "KinesisFirehoseServicePolicy-orbit-telemetry-stream-ap-northeast-2"
  path = "/service-role/"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = ""
        Effect = "Allow"
        Action = ["glue:GetTable", "glue:GetTableVersion", "glue:GetTableVersions"]
        Resource = [
          "arn:aws:glue:${var.aws_region}:${local.account_id}:catalog",
          "arn:aws:glue:${var.aws_region}:${local.account_id}:database/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%",
          "arn:aws:glue:${var.aws_region}:${local.account_id}:table/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%"
        ]
      },
      {
        Sid      = ""
        Effect   = "Allow"
        Action   = ["kafka:GetBootstrapBrokers", "kafka:DescribeCluster", "kafka:DescribeClusterV2", "kafka-cluster:Connect"]
        Resource = "arn:aws:kafka:${var.aws_region}:${local.account_id}:cluster/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%"
      },
      {
        Sid      = ""
        Effect   = "Allow"
        Action   = ["kafka-cluster:DescribeTopic", "kafka-cluster:DescribeTopicDynamicConfiguration", "kafka-cluster:ReadData"]
        Resource = "arn:aws:kafka:${var.aws_region}:${local.account_id}:topic/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%"
      },
      {
        Sid      = ""
        Effect   = "Allow"
        Action   = ["kafka-cluster:DescribeGroup"]
        Resource = "arn:aws:kafka:${var.aws_region}:${local.account_id}:group/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%/*"
      },
      {
        Sid    = ""
        Effect = "Allow"
        Action = [
          "s3:AbortMultipartUpload",
          "s3:GetBucketLocation",
          "s3:GetObject",
          "s3:ListBucket",
          "s3:ListBucketMultipartUploads",
          "s3:PutObject"
        ]
        Resource = [aws_s3_bucket.telemetry.arn, "${aws_s3_bucket.telemetry.arn}/*"]
      },
      {
        Sid      = ""
        Effect   = "Allow"
        Action   = ["lambda:InvokeFunction", "lambda:GetFunctionConfiguration"]
        Resource = "arn:aws:lambda:${var.aws_region}:${local.account_id}:function:%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%"
      },
      {
        Effect   = "Allow"
        Action   = ["kms:GenerateDataKey", "kms:Decrypt"]
        Resource = ["arn:aws:kms:${var.aws_region}:${local.account_id}:key/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%"]
        Condition = {
          StringEquals = { "kms:ViaService" = "s3.${var.aws_region}.amazonaws.com" }
          StringLike = {
            "kms:EncryptionContext:aws:s3:arn" = [
              "arn:aws:s3:::%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%/*",
              "arn:aws:s3:::%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%"
            ]
          }
        }
      },
      {
        Sid    = ""
        Effect = "Allow"
        Action = ["logs:PutLogEvents"]
        Resource = [
          "${aws_cloudwatch_log_group.telemetry_firehose.arn}:log-stream:*",
          "arn:aws:logs:${var.aws_region}:${local.account_id}:log-group:%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%:log-stream:*"
        ]
      },
      {
        Sid      = ""
        Effect   = "Allow"
        Action   = ["kinesis:DescribeStream", "kinesis:GetShardIterator", "kinesis:GetRecords", "kinesis:ListShards"]
        Resource = "arn:aws:kinesis:${var.aws_region}:${local.account_id}:stream/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%"
      },
      {
        Effect   = "Allow"
        Action   = ["kms:Decrypt"]
        Resource = ["arn:aws:kms:${var.aws_region}:${local.account_id}:key/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%"]
        Condition = {
          StringEquals = { "kms:ViaService" = "kinesis.${var.aws_region}.amazonaws.com" }
          StringLike   = { "kms:EncryptionContext:aws:kinesis:arn" = "arn:aws:kinesis:${var.aws_region}:${local.account_id}:stream/%FIREHOSE_POLICY_TEMPLATE_PLACEHOLDER%" }
        }
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "telemetry_firehose" {
  role       = aws_iam_role.telemetry_firehose.name
  policy_arn = aws_iam_policy.telemetry_firehose.arn
}

resource "aws_kinesis_firehose_delivery_stream" "telemetry" {
  name        = "orbit-telemetry-stream"
  destination = "extended_s3"

  extended_s3_configuration {
    role_arn            = aws_iam_role.telemetry_firehose.arn
    bucket_arn          = aws_s3_bucket.telemetry.arn
    prefix              = "raw/year=!{timestamp:yyyy}/month=!{timestamp:MM}/day=!{timestamp:dd}/"
    error_output_prefix = "errors/!{firehose:error-output-type}/year=!{timestamp:yyyy}/month=!{timestamp:MM}/day=!{timestamp:dd}/"
    buffering_size      = 1
    buffering_interval  = 60
    # Athena 는 .gz 확장자를 보고 자동으로 풀어 읽는다. 이전에 쌓인 비압축 파일도 그대로 함께 조회된다
    compression_format  = "GZIP"
    custom_time_zone    = "UTC"

    cloudwatch_logging_options {
      enabled         = true
      log_group_name  = aws_cloudwatch_log_group.telemetry_firehose.name
      log_stream_name = "DestinationDelivery"
    }
  }
}

# ---------------------------------------------------------------------------
# 조회: Glue 데이터 카탈로그 (Athena 에서 orbit_telemetry.vehicle_telemetry 로 조회)
# 날짜 파티션은 Partition Projection 으로 자동 인식하므로 MSCK REPAIR 가 필요 없다.
# ---------------------------------------------------------------------------
resource "aws_glue_catalog_database" "telemetry" {
  name = "orbit_telemetry"
}

resource "aws_glue_catalog_table" "vehicle_telemetry" {
  database_name = aws_glue_catalog_database.telemetry.name
  name          = "vehicle_telemetry"
  table_type    = "EXTERNAL_TABLE"
  owner         = "hadoop"

  parameters = {
    "EXTERNAL"                  = "TRUE"
    "projection.enabled"        = "true"
    "projection.year.type"      = "integer"
    "projection.year.range"     = "2026,2030"
    "projection.month.type"     = "integer"
    "projection.month.range"    = "1,12"
    "projection.month.digits"   = "2"
    "projection.day.type"       = "integer"
    "projection.day.range"      = "1,31"
    "projection.day.digits"     = "2"
    "storage.location.template" = "s3://${local.telemetry_bucket_name}/raw/year=$${year}/month=$${month}/day=$${day}/"
  }

  partition_keys {
    name = "year"
    type = "string"
  }
  partition_keys {
    name = "month"
    type = "string"
  }
  partition_keys {
    name = "day"
    type = "string"
  }

  storage_descriptor {
    location      = "s3://${local.telemetry_bucket_name}/raw"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.IgnoreKeyTextOutputFormat"
    compressed    = false

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
      parameters = {
        "serialization.format"  = "1"
        "ignore.malformed.json" = "true"
      }
    }

    dynamic "columns" {
      for_each = [
        ["record_type", "string"],
        ["ingested_at", "string"],
        ["schema_version", "string"],
        ["id", "bigint"],
        ["external_id", "string"],
        ["model", "string"],
        ["factory", "string"],
        ["hw_version", "string"],
        ["region", "string"],
        ["current_version", "string"],
        ["latitude", "double"],
        ["longitude", "double"],
        ["location_updated_at", "string"],
        ["assigned_edge_id", "string"],
        ["downloaded_edge_id", "string"],
        ["edge_id", "string"],
        ["campaign_id", "bigint"],
        ["result", "string"],
        ["failure_reason", "string"],
        ["failure_detail", "string"],
        ["last_seen_at", "string"],
        ["finished_at", "string"],
        ["recorded_at", "string"],
        ["updated_at", "string"],
        # v2: processor 가 붙이는 권역·Edge 거리 태그
        ["region_zone", "string"],
        ["nearest_edge_id", "string"],
        ["nearest_edge_km", "double"],
        ["assigned_edge_km", "double"],
        ["edge_mismatch", "boolean"],
        ["anomaly_flag", "string"],
        # 카나리 변경(campaign_change) · 펌웨어 폐기(artifact_revoked) 레코드
        ["campaign_name", "string"],
        ["campaign_status", "string"],
        ["rollout_current_stage", "int"],
        ["last_change_action", "string"],
        ["last_change_trigger", "string"],
        ["last_changed_at", "string"],
        ["last_change_success_count", "int"],
        ["last_change_failure_count", "int"],
        ["revoked_at", "string"],
        ["revoke_reason", "string"],
      ]
      content {
        name = columns.value[0]
        type = columns.value[1]
      }
    }
  }

  # Athena 가 ALTER TABLE 때마다 갱신하는 값이라 Terraform 이 되돌리지 않게 한다.
  lifecycle {
    ignore_changes = [parameters["last_modified_by"], parameters["last_modified_time"]]
  }
}

# ---------------------------------------------------------------------------
# 알림: SQS(이상 요약) → notifier Lambda → Discord
# processor 는 실패·좌표 이탈·카나리 변경·펌웨어 폐기가 있는 배치에만 요약 1건을 보낸다.
# ---------------------------------------------------------------------------
resource "aws_sqs_queue" "telemetry_alert_dlq" {
  name                      = "orbit-telemetry-alert-dlq"
  message_retention_seconds = 345600
  sqs_managed_sse_enabled   = true

  # 콘솔 큐는 1 MiB 로 만들어졌고 고정된 프로바이더(5.100)는 256 KiB 까지만 받는다. 줄어들지 않도록 이 값은 관리하지 않는다.
  lifecycle {
    ignore_changes = [max_message_size]
  }
}

resource "aws_sqs_queue" "telemetry_alert" {
  name                      = "orbit-telemetry-alert-queue"
  message_retention_seconds = 345600
  sqs_managed_sse_enabled   = true

  # 콘솔 큐는 1 MiB 로 만들어졌고 고정된 프로바이더(5.100)는 256 KiB 까지만 받는다. 줄어들지 않도록 이 값은 관리하지 않는다.
  lifecycle {
    ignore_changes = [max_message_size]
  }

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.telemetry_alert_dlq.arn
    maxReceiveCount     = 3
  })
}

data "archive_file" "telemetry_notifier" {
  type        = "zip"
  source_file = "${path.module}/../lambda/orbit-telemetry-alert-notifier/lambda_function.py"
  output_path = "${path.module}/.build/orbit-telemetry-alert-notifier.zip"
}

resource "aws_cloudwatch_log_group" "telemetry_notifier" {
  name = "/aws/lambda/orbit-telemetry-alert-notifier"
}

resource "aws_iam_role" "telemetry_notifier" {
  name               = "orbit-telemetry-alert-notifier-role-on15khkm"
  path               = "/service-role/"
  assume_role_policy = local.lambda_assume_role
}

resource "aws_iam_policy" "telemetry_notifier_logs" {
  name = "AWSLambdaBasicExecutionRole-b472eb5f-2df9-4c7a-bf2a-e8c0569323ea"
  path = "/service-role/"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "logs:CreateLogGroup"
        Resource = "arn:aws:logs:${var.aws_region}:${local.account_id}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = ["${aws_cloudwatch_log_group.telemetry_notifier.arn}:*"]
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "telemetry_notifier" {
  for_each = {
    logs = aws_iam_policy.telemetry_notifier_logs.arn
    sqs  = "arn:aws:iam::aws:policy/service-role/AWSLambdaSQSQueueExecutionRole"
  }

  role       = aws_iam_role.telemetry_notifier.name
  policy_arn = each.value
}

resource "aws_lambda_function" "telemetry_notifier" {
  function_name = "orbit-telemetry-alert-notifier"
  role          = aws_iam_role.telemetry_notifier.arn
  runtime       = "python3.12"
  handler       = "lambda_function.lambda_handler"
  architectures = ["x86_64"]
  memory_size   = 128
  # Discord 요청 제한 시간(8초)보다 길게 둔다. 콘솔 기본값 3초는 응답이 늦으면 전송 중에 끊긴다
  timeout       = 15

  filename         = data.archive_file.telemetry_notifier.output_path
  source_code_hash = data.archive_file.telemetry_notifier.output_base64sha256

  environment {
    variables = {
      DISCORD_WEBHOOK_URL = var.telemetry_discord_webhook_url
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.telemetry_notifier.name
  }

  depends_on = [aws_iam_role_policy_attachment.telemetry_notifier]
}

resource "aws_lambda_event_source_mapping" "telemetry_notifier" {
  event_source_arn                   = aws_sqs_queue.telemetry_alert.arn
  function_name                      = aws_lambda_function.telemetry_notifier.arn
  batch_size                         = 1
  maximum_batching_window_in_seconds = 0
  enabled                            = true
}