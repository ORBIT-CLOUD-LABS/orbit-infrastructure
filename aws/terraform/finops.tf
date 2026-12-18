# ---------------------------------------------------------------------------
# 일일 비용 리포트 봇 (FinOps 영수증 봇)
# 콘솔에서 만든 리소스를 그대로 옮긴 것이다. 이름의 무작위 접미사(-oy071rws 등)와
# 콘솔 자동 생성 정책 이름은 바꾸면 교체(삭제 후 재생성)되므로 그대로 둔다.
# 기존 리소스 연결은 imports_finops.tf 의 import 블록이 맡는다.
# ---------------------------------------------------------------------------

data "archive_file" "finops_report" {
  type        = "zip"
  source_file = "${path.module}/../lambda/orbit-daily-finops-report/lambda_function.py"
  output_path = "${path.module}/.build/orbit-daily-finops-report.zip"
}

resource "aws_cloudwatch_log_group" "finops_report" {
  name              = "/aws/lambda/orbit-daily-finops-report"
  retention_in_days = 14
}

resource "aws_iam_role" "finops_report" {
  name = "orbit-daily-finops-report-role-oy071rws"
  path = "/service-role/"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# 콘솔이 함수 생성 시 자동으로 만든 로그 정책
resource "aws_iam_policy" "finops_report_logs" {
  name = "AWSLambdaBasicExecutionRole-cb524e63-0a75-421d-9837-5a1681b784de"
  path = "/service-role/"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "logs:CreateLogGroup"
        Resource = "arn:aws:logs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:*"
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = ["${aws_cloudwatch_log_group.finops_report.arn}:*"]
      }
    ]
  })
}

resource "aws_iam_role_policy_attachment" "finops_report_logs" {
  role       = aws_iam_role.finops_report.name
  policy_arn = aws_iam_policy.finops_report_logs.arn
}

# Cost Explorer 조회 + 활성 리소스 수 집계 + Vault 스냅샷 최신 여부 확인
resource "aws_iam_role_policy" "finops_report_read" {
  name = "OrbitDailyFinopsReadOnly"
  role = aws_iam_role.finops_report.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "ce:GetCostAndUsage",
          "ce:GetCostForecast",
          "ec2:DescribeInstances",
          "ec2:DescribeVolumes",
          "ec2:DescribeAddresses",
          "ec2:DescribeVpcEndpoints",
          "ec2:DescribeVpnConnections",
          "rds:DescribeDBInstances"
        ]
        Resource = "*"
      },
      {
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = local.vault_bucket_arn
      }
    ]
  })
}

# 현재 지출 속도(켜진 리소스 × 시간당 단가) 계산용
resource "aws_iam_role_policy" "finops_report_burnrate" {
  name = "orbit-finops-burnrate"
  role = aws_iam_role.finops_report.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["pricing:GetProducts", "ec2:DescribeNatGateways", "ec2:DescribeNetworkInterfaces"]
      Resource = "*"
    }]
  })
}

resource "aws_lambda_function" "finops_report" {
  function_name = "orbit-daily-finops-report"
  role          = aws_iam_role.finops_report.arn
  runtime       = "python3.12"
  handler       = "lambda_function.lambda_handler"
  architectures = ["arm64"]
  memory_size   = 128
  timeout       = 30

  filename         = data.archive_file.finops_report.output_path
  source_code_hash = data.archive_file.finops_report.output_base64sha256

  # VAULT_OWNER_DISCORD_ID 와 ALTER_USER_ID 는 코드에서 읽지 않지만 콘솔 값 그대로 옮긴다
  environment {
    variables = {
      DISCORD_WEBHOOK_URL    = var.finops_discord_webhook_url
      CREDIT_TOTAL_USD       = "1000"
      VPN_PRIMARY_TUNNEL_IP  = var.finops_vpn_primary_tunnel_ip
      VAULT_OWNER_DISCORD_ID = var.finops_vault_owner_discord_id
      ALTER_USER_ID          = var.finops_alter_user_id
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.finops_report.name
  }

  depends_on = [aws_iam_role_policy_attachment.finops_report_logs]
}

# 규칙 이름은 9am 이지만 실제 스케줄은 하루 5회(KST 07·10·13·16·19시)다. 콘솔 값 그대로.
resource "aws_cloudwatch_event_rule" "finops_report" {
  name                = "orbit-daily-finops-9am-kst"
  schedule_expression = "cron(0 1,4,7,10,22 * * ? *)"
}

resource "aws_cloudwatch_event_target" "finops_report" {
  rule      = aws_cloudwatch_event_rule.finops_report.name
  target_id = "1"
  arn       = aws_lambda_function.finops_report.arn
}

resource "aws_lambda_permission" "finops_report_events" {
  statement_id  = "allow-eventbridge-daily-finops-9am"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.finops_report.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.finops_report.arn
}

# 콘솔에 만들어져 있으나 Lambda·EventBridge 어디에도 연결돼 있지 않다.
# 연결(비동기 실패 대상) 또는 삭제는 이관 후 별도로 결정한다.
resource "aws_sqs_queue" "finops_report_failures" {
  name                      = "orbit-finops-report-failures"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}
