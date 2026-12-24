#!/usr/bin/env bash
set -euo pipefail
umask 077
err=$(mktemp)
trap 'rm -f -- "$err"' EXIT
probe() {
    local op="$1 $2" msg
    if aws "$@" >/dev/null 2>"$err"; then
        echo "OK $op"
    elif grep -q DryRunOperation "$err"; then
        echo "OK $op (dry run)"
    else
        msg=$(sed -nE 's/.*[Ee]rror (\([a-zA-Z0-9._-]+\)).*/\1/p' "$err" | head -1)
        if [[ -z "$msg" ]]; then
            msg=$(grep -Eio 'AccessDenied(Exception)?|UnauthorizedOperation|explicit deny|not authorized|not permitted|unknown options|invalid choice|[a-zA-Z]+Exception|timed out|Could not connect' "$err" | head -1 || true)
        fi
        echo "UNAVAILABLE $op ${msg:-CLI or network error}"
    fi
}
for tool in python3 jq ssh-keygen pip3 docker; do
    command -v "$tool" || echo "Missing $tool"
done
df -h "$RUNNER_TEMP" | tail -1
python3 --version
probe ec2 create-vpc --cidr-block 10.54.0.0/16 --dry-run
probe ec2 allocate-address --domain vpc --dry-run
probe ec2 describe-nat-gateways --max-results 5
probe iam get-instance-profile --instance-profile-name LabInstanceProfile
probe iam get-role --role-name LabRole
probe ssm describe-instance-information --max-results 5
probe ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64
probe cloudformation list-stacks --max-items 1
probe s3api list-buckets
probe lambda list-functions --max-items 1
probe codecommit list-repositories --max-items 1
probe codebuild list-projects --no-paginate
probe codepipeline list-pipelines --max-items 1
aws iam list-roles --output json | jq -r '
  [.Roles[] | . as $role | .AssumeRolePolicyDocument.Statement[]
    | select(.Effect == "Allow") | .Principal.Service? | arrays // [.] | .[]?
    | select(. == "codebuild.amazonaws.com" or . == "codepipeline.amazonaws.com")
    | [$role.RoleName, .]] | if length==0 then "No CodeBuild or CodePipeline service trusts found" else .[] | @tsv end' || echo "Unable to list IAM roles"
aws iam get-role --role-name LabRole --output json | jq -r '
  .Role.AssumeRolePolicyDocument.Statement[].Principal.Service | arrays // [.] | .[]?
  | select(. == "codebuild.amazonaws.com" or . == "codepipeline.amazonaws.com" or . == "lambda.amazonaws.com" or . == "cloudformation.amazonaws.com") | "LabRole trust " + .' || true
aws ec2 describe-addresses --query 'length(Addresses)' --output text | sed 's/^/EIPs allocated /'
aws ec2 describe-vpcs --query 'length(Vpcs)' --output text | sed 's/^/VPCs allocated /'
aws ec2 describe-instances --filters Name=instance-state-name,Values=running,pending --query 'length(Reservations[].Instances[])' --output text | sed 's/^/Running or pending EC2 /'
aws ec2 describe-nat-gateways --filter Name=state,Values=available,pending,deleting --query 'length(NatGateways)' --output text | sed 's/^/Active or deleting NAT gateways /'
if [[ -e "$HOME/.local/state/nt548-labs/terraform.tfstate" ]]; then echo "Lab state exists"; fi

# Scope to resources created by these two workflows; exclude deleted CFN history.
aws cloudformation list-stacks --output json | jq '
  [.StackSummaries[] | select(.StackStatus != "DELETE_COMPLETE") |
   select(.StackName | test("^(nt548-client-|nt548-cfn-|tCaT-nt548-cfn-)"))] | length' | sed 's/^/Active test stacks /'
aws s3api list-buckets --output json | jq '
  [.Buckets[] | select(.Name | startswith("nt548-lab-cfn-"))] | length' | sed 's/^/Temporary template buckets /'
aws codecommit list-repositories --output json | jq '
  [.repositories[] | select(.repositoryName | startswith("nt548-lab-cfn-"))] | length' | sed 's/^/Temporary source repositories /'
aws ec2 describe-instances --filters Name=tag:Project,Values=nt548-labs Name=instance-state-name,Values=pending,running,stopping,stopped \
    --query 'length(Reservations[].Instances[])' --output text | sed 's/^/Remaining lab instances /'
aws ec2 describe-vpcs --filters Name=tag:Project,Values=nt548-labs \
    --query 'length(Vpcs)' --output text | sed 's/^/Remaining lab VPCs /'
