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
