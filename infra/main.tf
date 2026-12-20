locals {
  src_dir = "${path.module}/../src"
  sim_dir = "${path.module}/../simulator"
  aliases = var.domain_name == "" ? [] : [var.domain_name]
}

# ---------------------------------------------------------------- storage

resource "aws_dynamodb_table" "main" {
  name         = var.name
  billing_mode = "PAY_PER_REQUEST" # zero cost when idle
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }
  attribute {
    name = "GSI1PK"
    type = "S"
  }
  attribute {
    name = "GSI1SK"
    type = "S"
  }

  global_secondary_index {
    name            = "GSI1"
    hash_key        = "GSI1PK"
    range_key       = "GSI1SK"
    projection_type = "ALL"
  }

  ttl {
    attribute_name = "ttl"
    enabled        = true
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true
  }
}

# ---------------------------------------------------------------- device endpoint (ingest)

data "archive_file" "ingest" {
  type        = "zip"
  source_dir  = local.src_dir
  output_path = "${path.module}/build/ingest.zip"
  excludes    = ["**/__pycache__/**"]
}

resource "random_password" "origin_secret" {
  length  = 40
  special = false
}

resource "aws_iam_role" "ingest" {
  name = "${var.name}-ingest"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "ingest" {
  role = aws_iam_role.ingest.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem",
          "dynamodb:Query", "dynamodb:BatchWriteItem",
        ]
        Resource = [aws_dynamodb_table.main.arn, "${aws_dynamodb_table.main.arn}/index/*"]
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.ingest.arn}:*"
      },
    ]
  })
}

resource "aws_cloudwatch_log_group" "ingest" {
  name              = "/aws/lambda/${var.name}-ingest"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "ingest" {
  function_name    = "${var.name}-ingest"
  role             = aws_iam_role.ingest.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "adms.handler.handler"
  filename         = data.archive_file.ingest.output_path
  source_code_hash = data.archive_file.ingest.output_base64sha256
  memory_size      = 256
  timeout          = 30

  reserved_concurrent_executions = var.ingest_max_concurrency > 0 ? var.ingest_max_concurrency : -1

  environment {
    variables = {
      TABLE_NAME    = aws_dynamodb_table.main.name
      ORIGIN_SECRET = random_password.origin_secret.result
    }
  }

  depends_on = [aws_cloudwatch_log_group.ingest]
}

# Devices cannot sign requests, so the URL is public; the handler refuses any
# request that does not carry CloudFront's secret header.
resource "aws_lambda_function_url" "ingest" {
  function_name      = aws_lambda_function.ingest.function_name
  authorization_type = "NONE"
}

# Since Oct 2025 a NONE-auth function URL needs lambda:InvokeFunction as well.
resource "aws_lambda_permission" "url_invoke" {
  statement_id  = "AllowInvokeForFunctionUrl"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.ingest.function_name
  principal     = "*"
}

# ---------------------------------------------------------------- CloudFront in front of devices

locals {
  ingest_origin_domain = trimsuffix(trimprefix(aws_lambda_function_url.ingest.function_url, "https://"), "/")
}

data "aws_cloudfront_cache_policy" "disabled" {
  name = "Managed-CachingDisabled"
}

data "aws_cloudfront_origin_request_policy" "all_except_host" {
  name = "Managed-AllViewerExceptHostHeader"
}

resource "aws_cloudfront_distribution" "devices" {
  enabled         = true
  comment         = "${var.name}: ZKTeco ADMS endpoint (HTTP allowed for old firmware)"
  aliases         = local.aliases
  price_class     = "PriceClass_100"
  is_ipv6_enabled = true

  origin {
    origin_id   = "ingest"
    domain_name = local.ingest_origin_domain

    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only" # device->edge may be HTTP, edge->AWS is always HTTPS
      origin_ssl_protocols   = ["TLSv1.2"]
    }

    custom_header {
      name  = "x-origin-verify"
      value = random_password.origin_secret.result
    }
  }

  default_cache_behavior {
    target_origin_id         = "ingest"
    viewer_protocol_policy   = "allow-all" # old devices only speak plain HTTP
    allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods           = ["GET", "HEAD"]
    cache_policy_id          = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id = data.aws_cloudfront_origin_request_policy.all_except_host.id
    compress                 = false
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = var.acm_certificate_arn == ""
    acm_certificate_arn            = var.acm_certificate_arn == "" ? null : var.acm_certificate_arn
    ssl_support_method             = var.acm_certificate_arn == "" ? null : "sni-only"
    minimum_protocol_version       = var.acm_certificate_arn == "" ? "TLSv1" : "TLSv1.2_2021"
  }
}

# ---------------------------------------------------------------- simulator (keeps the demo alive 24/7)

resource "aws_iam_role" "simulator" {
  name = "${var.name}-simulator"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# The simulator has no AWS data access at all: it talks to CloudFront over HTTP like a real device.
resource "aws_iam_role_policy" "simulator" {
  role = aws_iam_role.simulator.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
      Resource = "${aws_cloudwatch_log_group.simulator.arn}:*"
    }]
  })
}

resource "aws_cloudwatch_log_group" "simulator" {
  name              = "/aws/lambda/${var.name}-simulator"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "simulator" {
  function_name    = "${var.name}-simulator"
  role             = aws_iam_role.simulator.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "simulator.run.lambda_handler"
  filename         = data.archive_file.simulator_pkg.output_path
  source_code_hash = data.archive_file.simulator_pkg.output_base64sha256
  memory_size      = 256
  timeout          = 120

  environment {
    variables = {
      # Plain http:// on purpose: exercises the same path as an old device.
      SIM_TARGET_URL     = "http://${aws_cloudfront_distribution.devices.domain_name}"
      SIM_WINDOW_MINUTES = tostring(var.simulator_rate_minutes + 1)
    }
  }

  depends_on = [aws_cloudwatch_log_group.simulator]
}

# The handler imports `simulator.*`, so the package folder must sit at the zip root.
data "archive_file" "simulator_pkg" {
  type        = "zip"
  output_path = "${path.module}/build/simulator_pkg.zip"

  dynamic "source" {
    for_each = toset([for f in fileset(local.sim_dir, "*.py") : f])
    content {
      content  = file("${local.sim_dir}/${source.value}")
      filename = "simulator/${source.value}"
    }
  }
}

resource "aws_cloudwatch_event_rule" "simulator" {
  count               = var.simulator_enabled ? 1 : 0
  name                = "${var.name}-simulator"
  schedule_expression = "rate(${var.simulator_rate_minutes} minutes)"
}

resource "aws_cloudwatch_event_target" "simulator" {
  count = var.simulator_enabled ? 1 : 0
  rule  = aws_cloudwatch_event_rule.simulator[0].name
  arn   = aws_lambda_function.simulator.arn
}

resource "aws_lambda_permission" "simulator_schedule" {
  count         = var.simulator_enabled ? 1 : 0
  statement_id  = "AllowEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.simulator.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.simulator[0].arn
}
