# ---------------------------------------------------------------------------
# RDS 인스턴스 (vehicle DB): 사설 전용, 퍼블릭 접근 off, TLS 강제, 아웃바운드 규칙 없음
# ---------------------------------------------------------------------------
resource "aws_db_subnet_group" "orbit" {
  name       = "orbit-db-subnets"
  subnet_ids = [aws_subnet.private_2a.id, aws_subnet.private_2c.id]

  tags = {
    Name      = "orbit-db-subnets"
    Component = "database"
  }
}

resource "aws_security_group" "rds" {
  name        = "orbit-rds-sg"
  description = "MySQL 3306 from on-prem clusters and admin-jump-sg only (no outbound rules)"
  vpc_id      = aws_vpc.orbit.id

  ingress {
    description = "MySQL from on-prem cluster nodes via VPN"
    from_port   = 3306
    to_port     = 3306
    protocol    = "tcp"
    cidr_blocks = var.onprem_rds_cidrs
  }

  dynamic "ingress" {
    for_each = var.enable_admin_jump ? [1] : []
    content {
      description     = "MySQL from admin-jump SSM port-forwarding instance"
      from_port       = 3306
      to_port         = 3306
      protocol        = "tcp"
      security_groups = [aws_security_group.admin_jump[0].id]
    }
  }

  # 텔레메트리 collector Lambda가 쓰는 경로. 콘솔에서 추가한 규칙이라 빼면 terraform apply가 지워 수집이 끊긴다
  dynamic "ingress" {
    for_each = data.aws_security_group.telemetry_lambda
    content {
      from_port       = 3306
      to_port         = 3306
      protocol        = "tcp"
      security_groups = [ingress.value.id]
    }
  }

  tags = {
    Name      = "orbit-rds-sg"
    Component = "database"
  }
}

resource "aws_security_group_rule" "jump_to_rds" {
  count = var.enable_admin_jump ? 1 : 0

  type                     = "egress"
  from_port                = 3306
  to_port                  = 3306
  protocol                 = "tcp"
  security_group_id        = aws_security_group.admin_jump[0].id
  source_security_group_id = aws_security_group.rds.id
}

resource "aws_db_parameter_group" "mysql8" {
  name   = "orbit-mysql84-tls"
  family = "mysql8.4"

  parameter {
    name  = "character_set_server"
    value = "utf8mb4"
  }

  parameter {
    name  = "collation_server"
    value = "utf8mb4_0900_ai_ci"
  }

  # TLS 암호화 연결 강제 (구성도 요구사항)
  parameter {
    name  = "require_secure_transport"
    value = "1"
  }

  # 최대 연결 수를 기본 공식({DBInstanceClassMemory/12582880}) 대신 고정한다. 인스턴스 클래스를 바꿔도 한도가 변하지 않고,
  # Grafana 한도선(aws-overview.json RDS 연결 수, orbit-server.json DB 커넥션 수와 RDS 한도)과 같은 값을 유지한다.
  # orbit-server 풀 최대 합(파드당 10 × HPA 최대 4 × OTA 클러스터 2 = 80)보다 넉넉하다. 바꾸면 위 두 대시보드의 150도 함께 고친다
  parameter {
    name         = "max_connections"
    value        = "150"
    apply_method = "immediate"
  }

  # 슬로우 쿼리 로그. 콘솔에서 켜 둔 값을 코드로 옮긴 것이다. 빼면 terraform apply가 로그를 끈다
  parameter {
    name  = "slow_query_log"
    value = "1"
  }

  parameter {
    name  = "long_query_time"
    value = "1"
  }

  parameter {
    name  = "log_output"
    value = "FILE"
  }

  tags = {
    Name      = "orbit-mysql84-tls"
    Component = "database"
  }

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_db_instance" "orbit" {
  identifier     = "orbit-vehicle-mysql"
  engine         = "mysql"
  engine_version = "8.4"
  instance_class = var.db_instance_class

  allocated_storage = var.db_allocated_storage
  storage_type      = "gp3"
  storage_encrypted = true

  db_name  = var.db_name
  username = var.db_username
  password = var.db_password

  db_subnet_group_name   = aws_db_subnet_group.orbit.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  parameter_group_name   = aws_db_parameter_group.mysql8.name

  # 콘솔에서 켠 CloudWatch 로그 내보내기. 빼면 terraform apply가 끈다
  enabled_cloudwatch_logs_exports = ["error", "slowquery"]

  publicly_accessible     = false
  multi_az                = var.db_multi_az
  backup_retention_period = 7

  skip_final_snapshot = true
  deletion_protection = false

  tags = {
    Name      = "orbit-vehicle-mysql"
    Component = "database"
  }
}
