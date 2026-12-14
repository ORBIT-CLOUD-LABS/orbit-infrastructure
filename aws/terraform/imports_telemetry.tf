# ---------------------------------------------------------------------------
# [일회성] 콘솔에서 만든 텔레메트리 리소스를 state 로 가져오는 import 블록
#
# 1) terraform plan 에서 아래 주소가 모두 "will be imported" 로 나오는지 확인
# 2) 적용 후 이 파일을 삭제하는 커밋을 따로 남긴다 (import 블록은 다시 실행해도 무해하지만,
#    리소스를 지우거나 이름을 바꾸면 plan 이 실패하므로 남겨 두지 않는다)
#
# 계정 ID 는 저장소에 남기지 않도록 aws_caller_identity 로 만든다.
# ---------------------------------------------------------------------------

locals {
  import_policy_prefix = "arn:aws:iam::${local.account_id}:policy/service-role"
  import_sqs_prefix    = "https://sqs.${var.aws_region}.amazonaws.com/${local.account_id}"
}

# 콘솔에서 만든 Lambda 보안 그룹을 이름으로 찾아 import ID 로 쓴다.
data "aws_security_group" "import_telemetry_lambda" {
  name   = "orbit-telemery-lambda-sg"
  vpc_id = aws_vpc.orbit.id
}

# ===========================================================================
# 텔레메트리 파이프라인 (telemetry.tf)
# ===========================================================================

# --- S3 데이터 레이크 ---
import {
  to = aws_s3_bucket.telemetry
  id = "orbit-telemetry-datalake-prod-0504"
}

import {
  to = aws_s3_bucket_public_access_block.telemetry
  id = "orbit-telemetry-datalake-prod-0504"
}

import {
  to = aws_s3_bucket_ownership_controls.telemetry
  id = "orbit-telemetry-datalake-prod-0504"
}

import {
  to = aws_s3_bucket_server_side_encryption_configuration.telemetry
  id = "orbit-telemetry-datalake-prod-0504"
}

import {
  to = aws_s3_bucket_notification.telemetry
  id = "orbit-telemetry-datalake-prod-0504"
}

# --- 보안 그룹 ---
import {
  to = aws_security_group.telemetry_lambda
  id = data.aws_security_group.import_telemetry_lambda.id
}

# --- collector ---
import {
  to = aws_cloudwatch_log_group.telemetry_collector
  id = "/aws/lambda/orbit-rds-telemetry-collector"
}

import {
  to = aws_iam_role.telemetry_collector
  id = "orbit-rds-telemetry-collector-role-js2lk5of"
}

import {
  to = aws_iam_policy.telemetry_collector_logs
  id = "${local.import_policy_prefix}/AWSLambdaBasicExecutionRole-70b9fffc-139c-4906-b9e8-9ba9fc79ac42"
}

import {
  to = aws_iam_policy.telemetry_collector_vpc
  id = "${local.import_policy_prefix}/AWSLambdaVPCAccessExecutionRole-1b29e06b-c996-4dd6-b6a7-0c7dbe2a128f"
}

import {
  to = aws_iam_role_policy_attachment.telemetry_collector["logs"]
  id = "orbit-rds-telemetry-collector-role-js2lk5of/${local.import_policy_prefix}/AWSLambdaBasicExecutionRole-70b9fffc-139c-4906-b9e8-9ba9fc79ac42"
}

import {
  to = aws_iam_role_policy_attachment.telemetry_collector["vpc"]
  id = "orbit-rds-telemetry-collector-role-js2lk5of/${local.import_policy_prefix}/AWSLambdaVPCAccessExecutionRole-1b29e06b-c996-4dd6-b6a7-0c7dbe2a128f"
}

import {
  to = aws_iam_role_policy_attachment.telemetry_collector["vpc_managed"]
  id = "orbit-rds-telemetry-collector-role-js2lk5of/arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
}

import {
  to = aws_iam_role_policy.telemetry_collector_s3
  id = "orbit-rds-telemetry-collector-role-js2lk5of:OrbitTelemetryLandingS3"
}

import {
  to = aws_lambda_function.telemetry_collector
  id = "orbit-rds-telemetry-collector"
}

import {
  to = aws_cloudwatch_event_rule.telemetry_collector
  id = "orbit-rds-telemetry-schedule"
}

import {
  to = aws_cloudwatch_event_target.telemetry_collector
  id = "orbit-rds-telemetry-schedule/y0nkzg9dl719fuvidc"
}

import {
  to = aws_lambda_permission.telemetry_collector_events
  id = "orbit-rds-telemetry-collector/lambda-26a0b1ab-9a3f-4fdd-bb2a-64172f6b92bf"
}

# --- processor ---
import {
  to = aws_cloudwatch_log_group.telemetry_processor
  id = "/aws/lambda/orbit-telemetry-processor"
}

import {
  to = aws_iam_role.telemetry_processor
  id = "orbit-telemetry-processor-role-o7thcjfu"
}

import {
  to = aws_iam_policy.telemetry_processor_logs
  id = "${local.import_policy_prefix}/AWSLambdaBasicExecutionRole-82435fa5-a3aa-4b85-833d-c8dc9b96f52c"
}

import {
  to = aws_iam_role_policy_attachment.telemetry_processor_logs
  id = "orbit-telemetry-processor-role-o7thcjfu/${local.import_policy_prefix}/AWSLambdaBasicExecutionRole-82435fa5-a3aa-4b85-833d-c8dc9b96f52c"
}

import {
  to = aws_iam_role_policy.telemetry_processor
  id = "orbit-telemetry-processor-role-o7thcjfu:OrbitTelemetryProcessorPolicy"
}

import {
  to = aws_lambda_function.telemetry_processor
  id = "orbit-telemetry-processor"
}

import {
  to = aws_lambda_permission.telemetry_processor_s3
  id = "orbit-telemetry-processor/lambda-a6c3bdaf-25b2-4870-ae88-da755abdc51b"
}

# --- Firehose ---
import {
  to = aws_cloudwatch_log_group.telemetry_firehose
  id = "/aws/kinesisfirehose/orbit-telemetry-stream"
}

import {
  to = aws_iam_role.telemetry_firehose
  id = "KinesisFirehoseServiceRole-orbit-te-ap-northeast-2-1796605227582"
}

import {
  to = aws_iam_policy.telemetry_firehose
  id = "${local.import_policy_prefix}/KinesisFirehoseServicePolicy-orbit-telemetry-stream-ap-northeast-2"
}

import {
  to = aws_iam_role_policy_attachment.telemetry_firehose
  id = "KinesisFirehoseServiceRole-orbit-te-ap-northeast-2-1796605227582/${local.import_policy_prefix}/KinesisFirehoseServicePolicy-orbit-telemetry-stream-ap-northeast-2"
}

import {
  to = aws_kinesis_firehose_delivery_stream.telemetry
  id = "arn:aws:firehose:${var.aws_region}:${local.account_id}:deliverystream/orbit-telemetry-stream"
}

# --- Glue ---
import {
  to = aws_glue_catalog_database.telemetry
  id = "${local.account_id}:orbit_telemetry"
}

import {
  to = aws_glue_catalog_table.vehicle_telemetry
  id = "${local.account_id}:orbit_telemetry:vehicle_telemetry"
}

# --- 알림 ---
import {
  to = aws_sqs_queue.telemetry_alert_dlq
  id = "${local.import_sqs_prefix}/orbit-telemetry-alert-dlq"
}

import {
  to = aws_sqs_queue.telemetry_alert
  id = "${local.import_sqs_prefix}/orbit-telemetry-alert-queue"
}

import {
  to = aws_cloudwatch_log_group.telemetry_notifier
  id = "/aws/lambda/orbit-telemetry-alert-notifier"
}

import {
  to = aws_iam_role.telemetry_notifier
  id = "orbit-telemetry-alert-notifier-role-on15khkm"
}

import {
  to = aws_iam_policy.telemetry_notifier_logs
  id = "${local.import_policy_prefix}/AWSLambdaBasicExecutionRole-b472eb5f-2df9-4c7a-bf2a-e8c0569323ea"
}

import {
  to = aws_iam_role_policy_attachment.telemetry_notifier["logs"]
  id = "orbit-telemetry-alert-notifier-role-on15khkm/${local.import_policy_prefix}/AWSLambdaBasicExecutionRole-b472eb5f-2df9-4c7a-bf2a-e8c0569323ea"
}

import {
  to = aws_iam_role_policy_attachment.telemetry_notifier["sqs"]
  id = "orbit-telemetry-alert-notifier-role-on15khkm/arn:aws:iam::aws:policy/service-role/AWSLambdaSQSQueueExecutionRole"
}

import {
  to = aws_lambda_function.telemetry_notifier
  id = "orbit-telemetry-alert-notifier"
}

import {
  to = aws_lambda_event_source_mapping.telemetry_notifier
  id = "a7d983ee-464c-46b1-874f-4a580f726864"
}
