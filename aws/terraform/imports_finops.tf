# ---------------------------------------------------------------------------
# [일회성] 콘솔에서 만든 비용봇 리소스를 state 로 가져오는 import 블록
# 적용 후 이 파일을 삭제하는 커밋을 따로 남긴다.
# 계정 ID 는 저장소에 남기지 않도록 aws_caller_identity 로 만든다.
# ---------------------------------------------------------------------------

locals {
  finops_import_policy_prefix = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:policy/service-role"
}

import {
  to = aws_cloudwatch_log_group.finops_report
  id = "/aws/lambda/orbit-daily-finops-report"
}

import {
  to = aws_iam_role.finops_report
  id = "orbit-daily-finops-report-role-oy071rws"
}

import {
  to = aws_iam_policy.finops_report_logs
  id = "${local.finops_import_policy_prefix}/AWSLambdaBasicExecutionRole-cb524e63-0a75-421d-9837-5a1681b784de"
}

import {
  to = aws_iam_role_policy_attachment.finops_report_logs
  id = "orbit-daily-finops-report-role-oy071rws/${local.finops_import_policy_prefix}/AWSLambdaBasicExecutionRole-cb524e63-0a75-421d-9837-5a1681b784de"
}

import {
  to = aws_iam_role_policy.finops_report_read
  id = "orbit-daily-finops-report-role-oy071rws:OrbitDailyFinopsReadOnly"
}

import {
  to = aws_iam_role_policy.finops_report_burnrate
  id = "orbit-daily-finops-report-role-oy071rws:orbit-finops-burnrate"
}

import {
  to = aws_lambda_function.finops_report
  id = "orbit-daily-finops-report"
}

import {
  to = aws_cloudwatch_event_rule.finops_report
  id = "orbit-daily-finops-9am-kst"
}

import {
  to = aws_cloudwatch_event_target.finops_report
  id = "orbit-daily-finops-9am-kst/1"
}

import {
  to = aws_lambda_permission.finops_report_events
  id = "orbit-daily-finops-report/allow-eventbridge-daily-finops-9am"
}

import {
  to = aws_sqs_queue.finops_report_failures
  id = "https://sqs.${var.aws_region}.amazonaws.com/${data.aws_caller_identity.current.account_id}/orbit-finops-report-failures"
}
