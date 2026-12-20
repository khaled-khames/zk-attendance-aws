#!/usr/bin/env bash
# Deploy from AWS CloudShell (or any shell with AWS credentials).
#   bash scripts/deploy.sh bootstrap   # once: state bucket + GitHub OIDC role
#   bash scripts/deploy.sh             # plan + apply the main stack
#   bash scripts/deploy.sh backfill 14 # send 14 days of simulated history
set -euo pipefail

REGION="${AWS_REGION:-eu-north-1}"
TF_VERSION="1.10.5"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

ensure_terraform() {
  if command -v terraform >/dev/null && terraform version | grep -q "v1.1[0-9]"; then return; fi
  echo ">> installing Terraform ${TF_VERSION} into ~/bin"
  mkdir -p ~/bin && cd /tmp
  arch=$(uname -m); [ "$arch" = "x86_64" ] && arch=amd64 || arch=arm64
  curl -sSLo tf.zip "https://releases.hashicorp.com/terraform/${TF_VERSION}/terraform_${TF_VERSION}_linux_${arch}.zip"
  unzip -o -q tf.zip -d ~/bin && rm tf.zip
  export PATH="$HOME/bin:$PATH"
  cd "$ROOT"
}

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
STATE_BUCKET="zk-attendance-tfstate-${ACCOUNT}"

case "${1:-apply}" in
  bootstrap)
    ensure_terraform
    cd "$ROOT/infra/bootstrap"
    # Reuse an existing GitHub OIDC provider if the account already has one.
    if aws iam list-open-id-connect-providers --output text | grep -q token.actions.githubusercontent.com; then
      OIDC=false; else OIDC=true; fi
    terraform init -input=false
    terraform apply -input=false -auto-approve -var "region=${REGION}" -var "create_oidc_provider=${OIDC}"
    ;;
  apply)
    ensure_terraform
    cd "$ROOT/infra"
    terraform init -input=false -reconfigure \
      -backend-config="bucket=${STATE_BUCKET}" -backend-config="region=${REGION}"
    terraform apply -input=false -auto-approve -var "region=${REGION}" ${TF_EXTRA_ARGS:-}
    out() { terraform output -raw "$1"; }
    TABLE=$(out table_name); POOL=$(out user_pool_id); CLIENT=$(out user_pool_client_id)
    API=$(out api_url); BUCKET=$(out site_bucket); DIST=$(out site_distribution_id)
    DEVICES=$(out device_server_address); DEMO_USER=$(out demo_username); DEMO_PW=$(out demo_password)
    URL=$(out dashboard_url)
    cd "$ROOT"

    echo ">> seeding demo company"
    python3 scripts/seed_demo.py --table "$TABLE" --pool "$POOL" --demo-user "$DEMO_USER" --demo-password "$DEMO_PW"

    echo ">> publishing dashboard"
    BUILD=$(mktemp -d)
    cp site/* "$BUILD"/
    cat > "$BUILD/config.js" <<CFG
window.APP_CONFIG = {
  region: "${REGION}",
  clientId: "${CLIENT}",
  apiUrl: "${API}",
  deviceServer: "${DEVICES}",
  demoUser: "${DEMO_USER}",
  demoPassword: "${DEMO_PW}"
};
CFG
    aws s3 sync "$BUILD" "s3://${BUCKET}/" --delete --cache-control "no-cache" --only-show-errors
    aws cloudfront create-invalidation --distribution-id "$DIST" --paths "/*" --query Invalidation.Id --output text
    echo ">> dashboard: ${URL}"
    ;;
  backfill)
    DAYS="${2:-14}"
    aws lambda invoke --region "$REGION" --function-name zk-attendance-simulator \
      --cli-binary-format raw-in-base64-out --payload "{\"backfill_days\": ${DAYS}}" /tmp/backfill.json >/dev/null
    cat /tmp/backfill.json; echo
    ;;
  *)
    echo "usage: $0 [bootstrap|apply|backfill N]"; exit 1 ;;
esac
