# Registers the simulator's fictional devices to the demo tenant, exactly as a
# company would claim its devices from the dashboard. Runtime fields
# (last_seen, attlog_stamp, ...) are written by the Lambda, so Terraform only
# creates these items and then leaves them alone.

locals {
  demo_tenant = "demo-alwaha"
  demo_devices = {
    SIMZK0OLAYA1 = "Olaya branch (MB160)"
    SIMZK0MALQA2 = "Al Malqa branch (SpeedFace-V5L)"
    SIMZK0BAKE03 = "Central bakery (uFace 800)"
  }
}

resource "aws_dynamodb_table_item" "demo_device" {
  for_each   = local.demo_devices
  table_name = aws_dynamodb_table.main.name
  hash_key   = aws_dynamodb_table.main.hash_key
  range_key  = aws_dynamodb_table.main.range_key

  item = jsonencode({
    PK             = { S = "DEVICE#${each.key}" }
    SK             = { S = "META" }
    tenant_id      = { S = local.demo_tenant }
    status         = { S = "ACTIVE" }
    name           = { S = each.value }
    timezone_hours = { N = "3" }
    GSI1PK         = { S = "TENANT#${local.demo_tenant}" }
    GSI1SK         = { S = "DEVICE#${each.key}" }
  })

  lifecycle {
    ignore_changes = [item]
  }
}
