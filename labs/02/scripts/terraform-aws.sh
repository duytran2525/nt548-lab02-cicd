#!/usr/bin/env bash
set -euo pipefail
umask 077

lab_dir="${NT548_TF_DIR:-$HOME/.local/state/nt548-labs}"
variables="$lab_dir/terraform.tfvars.json"
state="$lab_dir/terraform.tfstate"
plan="$RUNNER_TEMP/nt548-lab-terraform.tfplan"
outputs="$RUNNER_TEMP/nt548-lab-terraform.json"
evidence="$RUNNER_TEMP/nt548-lab-terraform-verification.txt"
tf=(terraform -chdir=labs/01/terraform)
trap 'rm -f -- "$plan" "$outputs"' EXIT

if [[ ! -f "$variables" || ! -O "$variables" ]]; then
    printf 'Missing runner-owned configuration: %s\n' "$variables" >&2
    exit 1
fi

region=$(jq -er '.region // "us-east-1"' "$variables")
export AWS_REGION="$region" AWS_DEFAULT_REGION="$region"
aws sts get-caller-identity --query Arn --output text >/dev/null

"${tf[@]}" init -input=false -lockfile=readonly
"${tf[@]}" validate
case "$LAB_OPERATION" in
    apply)
        "${tf[@]}" plan -input=false -var-file="$variables" -state="$state" -out="$plan"
        "${tf[@]}" apply -input=false -state="$state" "$plan"
        "${tf[@]}" output -json -state="$state" > "$outputs"
        mapfile -t instances < <(jq -er '.public_instance_id.value, .private_instance_id.value' "$outputs")
        [[ ${#instances[@]} -eq 2 ]]
        aws ec2 wait instance-status-ok --instance-ids "${instances[@]}"
        for attempt in $(seq 1 30); do
            online=$(aws ssm describe-instance-information \
              --filters "Key=InstanceIds,Values=${instances[0]},${instances[1]}" \
              --query 'length(InstanceInformationList[?PingStatus==`Online`])' --output text)
            if [[ "$online" == 2 ]]; then break; fi
            if [[ "$attempt" == 30 ]]; then
                echo 'Both lab nodes must register with Systems Manager.' >&2
                exit 1
            fi
            sleep 8
        done
        python3 labs/01/scripts/verify.py --terraform-outputs "$outputs" --region "$region" \
          --operator-cidr "$(jq -er '.operator_cidr' "$variables")" | tee "$evidence"
        ;;
    destroy)
        [[ -s "$state" ]]
        "${tf[@]}" plan -destroy -input=false -var-file="$variables" -state="$state" -out="$plan"
        "${tf[@]}" apply -input=false -state="$state" "$plan" | tee "$RUNNER_TEMP/nt548-destroy.log"
        grep 'Apply complete!' "$RUNNER_TEMP/nt548-destroy.log" | tee -a "$evidence"
        ;;
    *)
        printf 'Unsupported operation: %s\n' "$LAB_OPERATION" >&2
        exit 2
        ;;
esac
