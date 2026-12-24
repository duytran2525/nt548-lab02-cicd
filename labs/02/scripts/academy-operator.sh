#!/usr/bin/env bash
# The runner has HTTP(S)-only egress. Keep its security groups unchanged.
set -euo pipefail
umask 077
client_stack="nt548-client-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
caller=$(aws sts get-caller-identity --query Arn --output text)
read -r vpc subnet < <(aws ec2 describe-instances --instance-ids "${caller##*/}" \
    --query 'Reservations[0].Instances[0].[VpcId,SubnetId]' --output text)
[[ "$subnet" == subnet-* && "$vpc" == vpc-* ]]
client_id=$(aws cloudformation create-stack --stack-name "$client_stack" \
    --template-body file://labs/02/scripts/operator.yml --parameters \
    "ParameterKey=Vpc,ParameterValue=$vpc" "ParameterKey=Subnet,ParameterValue=$subnet" \
    --query StackId --output text)
cleanup_client() {
    local rc=$?
    trap - EXIT
    aws cloudformation delete-stack --stack-name "$client_id"
    aws cloudformation wait stack-delete-complete --stack-name "$client_id"
    if [[ -n "${LAB_CFN_MODE:-}" ]]; then
        echo 'PASS removed temporary SSH client and its security group' | tee -a "$RUNNER_TEMP/nt548-cfn-evidence.txt"
    else
        echo 'PASS removed temporary SSH client and its security group'
    fi
    exit "$rc"
}
trap cleanup_client EXIT
if ! aws cloudformation wait stack-create-complete --stack-name "$client_id"; then
    aws cloudformation describe-stack-events --stack-name "$client_id" \
        --query 'StackEvents[?ResourceStatus==`CREATE_FAILED`].[LogicalResourceId,ResourceStatusReason]' --output text
    exit 1
fi
outputs=$(aws cloudformation describe-stacks --stack-name "$client_id" --output json | \
    jq '.Stacks[0].Outputs | map({key:.OutputKey, value:.OutputValue}) | from_entries')
LAB_OPERATOR_INSTANCE=$(jq -er '.ClientId' <<< "$outputs")
LAB_OPERATOR_GROUP=$(jq -er '.ClientGroupId' <<< "$outputs")
operator_ip=$(jq -er '.ClientIp' <<< "$outputs")
echo "::add-mask::$operator_ip"
export LAB_OPERATOR_CIDR="$operator_ip/32" LAB_OPERATOR_INSTANCE LAB_OPERATOR_GROUP
for attempt in $(seq 1 30); do
    online=$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$LAB_OPERATOR_INSTANCE" \
        --query 'length(InstanceInformationList[?PingStatus==`Online`])' --output text)
    if [[ "$online" == 1 ]]; then break; fi
    sleep 6
done
[[ "$online" == 1 ]]
cmd_id=$(aws ssm send-command --instance-ids "$LAB_OPERATOR_INSTANCE" --document-name AWS-RunShellScript \
    --parameters '{"commands":["umask 077; ssh-keygen -q -t ed25519 -C nt548 -N \"\" -f /run/nt548_key && cat /run/nt548_key.pub"]}' \
    --query Command.CommandId --output text)
aws ssm wait command-executed --instance-id "$LAB_OPERATOR_INSTANCE" --command-id "$cmd_id"
LAB_OPERATOR_PUBLIC_KEY=$(aws ssm get-command-invocation --instance-id "$LAB_OPERATOR_INSTANCE" \
    --command-id "$cmd_id" --query StandardOutputContent --output text)
[[ "$LAB_OPERATOR_PUBLIC_KEY" == "ssh-ed25519 "* ]]
export LAB_OPERATOR_PUBLIC_KEY
echo "::add-mask::$LAB_OPERATOR_PUBLIC_KEY"
echo 'PASS external test client ready, private key remains on the disposable client'
bash "$@"
