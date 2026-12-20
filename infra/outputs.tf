output "device_server_address" {
  description = "Enter this in the device: COMM > Cloud Server Setting (ADMS), port 80."
  value       = var.domain_name != "" ? var.domain_name : aws_cloudfront_distribution.devices.domain_name
}

output "cloudfront_domain" {
  description = "Point a CNAME for domain_name here (DNS only, not proxied)."
  value       = aws_cloudfront_distribution.devices.domain_name
}

output "table_name" {
  value = aws_dynamodb_table.main.name
}

output "simulator_function" {
  value = aws_lambda_function.simulator.function_name
}

output "dashboard_url" {
  value = local.site_url
}

output "site_bucket" {
  value = aws_s3_bucket.site.bucket
}

output "site_distribution_id" {
  value = aws_cloudfront_distribution.site.id
}

output "api_url" {
  value = aws_apigatewayv2_api.dashboard.api_endpoint
}

output "user_pool_id" {
  value = aws_cognito_user_pool.main.id
}

output "user_pool_client_id" {
  value = aws_cognito_user_pool_client.web.id
}

output "demo_username" {
  value = var.demo_username
}

output "demo_password" {
  value = var.demo_password
}
