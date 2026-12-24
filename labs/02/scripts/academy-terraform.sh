#!/usr/bin/env bash
set -euo pipefail
umask 077
bash labs/02/scripts/academy-check.sh
tf_bin=$(mktemp -d "$RUNNER_TEMP/terraform.XXXXXX")
(
    cd "$tf_bin"
    curl -fsSL --retry 2 https://releases.hashicorp.com/terraform/1.12.2/terraform_1.12.2_linux_amd64.zip -o terraform.zip
    echo '1eaed12ca41fcfe094da3d76a7e9aa0639ad3409c43be0103ee9f5a1ff4b7437  terraform.zip' | sha256sum -c -
    python3 -m zipfile -e terraform.zip .
    chmod 700 terraform
)
export PATH="$tf_bin:$PATH"
export NT548_TF_DIR="$HOME/.local/state/nt548-labs/test-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
mkdir -p "$(dirname "$NT548_TF_DIR")"
mkdir "$NT548_TF_DIR"
: "${LAB_OPERATOR_INSTANCE:?}"
jq -n --arg ip "$LAB_OPERATOR_CIDR" --arg public "$LAB_OPERATOR_PUBLIC_KEY" \
  --arg name "nt548-lab-tf-$GITHUB_RUN_ID" \
  '{name:$name, operator_cidr:$ip, operator_public_key:$public, region:"us-east-1"}' \
  > "$NT548_TF_DIR/terraform.tfvars.json"
cleanup_tf() {
    local result=$?
    trap - EXIT
    if [[ -s "$NT548_TF_DIR/terraform.tfstate" ]]; then
        echo 'Removing resources recorded in this run only'
        LAB_OPERATION=destroy bash labs/02/scripts/terraform-aws.sh || exit 1
        jq -e '[.resources[]? | select(.mode=="managed") | .instances[]?] | length==0' \
          "$NT548_TF_DIR/terraform.tfstate" >/dev/null
        echo 'PASS no managed Terraform resources left in this state' | tee -a "$RUNNER_TEMP/nt548-lab-terraform-verification.txt"
    fi
    exit "$result"
}
trap cleanup_tf EXIT
LAB_OPERATION=apply bash labs/02/scripts/terraform-aws.sh
