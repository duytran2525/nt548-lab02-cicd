#!/usr/bin/env bash
set -euo pipefail
umask 077
: "${LAB_OPERATOR_INSTANCE:?}"
source "$LAB_CFN_WORK/venv/bin/activate"
export LAB_INSTANCE_PROFILE=LabInstanceProfile LAB_LAMBDA_ROLE_NAME=LabRole
nonce=$(python -c 'import secrets; print(secrets.token_hex(8))')
export LAB_TASKCAT_STACK="nt548-cfn-$nonce"
export LAB_ARTIFACT_BUCKET="nt548-lab-cfn-$nonce"
bucket="$LAB_ARTIFACT_BUCKET"
stack="$LAB_TASKCAT_STACK"
mode=${LAB_CFN_MODE:-cloudformation-test}
[[ "$mode" == cloudformation-test || "$mode" == cloudformation-pipeline ]]
evidence="$RUNNER_TEMP/nt548-cfn-evidence.txt"
scripts="$PWD/labs/01/scripts"
cd "$LAB_CFN_WORK/source"
aws s3api create-bucket --bucket "$bucket" >/dev/null
remove_stack() {
    local result=$1
    local err="$LAB_CFN_WORK/describe.err"
    if aws cloudformation describe-stacks --stack-name "$stack" --query 'Stacks[0].StackStatus' --output text 2>"$err"; then
        if [[ "$result" -ne 0 ]]; then
            aws cloudformation describe-stack-events --stack-name "$stack" \
                --query 'StackEvents[?ResourceStatus==`CREATE_FAILED`].[LogicalResourceId,ResourceStatusReason]' --output text || true
        fi
        echo "Removing stack $stack"
        aws cloudformation delete-stack --stack-name "$stack"
        aws cloudformation wait stack-delete-complete --stack-name "$stack"
        echo "PASS deleted CloudFormation root and child stacks $stack" | tee -a "$evidence"
    elif ! grep -q 'does not exist' "$err"; then
        echo "Failed to check cleanup of $stack" >&2
        exit 1
    fi
}
cleanup_cfn() {
    local result=$?
    trap - EXIT
    remove_stack "$result"
    aws s3 rb "s3://$bucket" --force >/dev/null
    echo 'PASS removed temporary S3 bucket' | tee -a "$evidence"
    exit "$result"
}
trap cleanup_cfn EXIT
aws s3api put-public-access-block --bucket "$bucket" \
    --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
echo '::group::Build / package the root and three nested templates'
mkdir build
aws cloudformation package --template-file labs/01/cloudformation/template.yml \
    --s3-bucket "$bucket" --s3-prefix nt548/nested --output-template-file build/packaged.yml
python labs/02/codepipeline/taskcat-config.py build
cd build
# Fingerprint the exact CodeCommit package, including the nested objects on S3.
# Check again after Taskcat. Only hashes and sanitized results enter the artifact.
package_digest() {
    local dir
    dir=$(mktemp -d "$LAB_CFN_WORK/digest.XXXXXX")
    aws s3 cp "s3://$bucket/nt548/nested/" "$dir/nested/" --recursive --only-show-errors || return 1
    cp packaged.yml parameters.json "$dir/" || return 1
    (
        cd "$dir" || exit 1
        shopt -s nullglob
        local objects=(nested/*.template)
        [[ ${#objects[@]} == 3 ]] || exit 1
        LC_ALL=C sha256sum packaged.yml parameters.json "${objects[@]}" | sha256sum | cut -d' ' -f1
    )
}
if [[ "$mode" == cloudformation-pipeline ]]; then
    digest=$(package_digest)
    [[ "$digest" =~ ^[0-9a-f]{64}$ ]]
    echo "Build SHA256 $digest" | tee -a "$evidence"
fi
echo '::endgroup::'
echo '::group::Test / launch Taskcat and check stack status'
echo "Taskcat stack $stack in $AWS_REGION" | tee -a "$evidence"
taskcat test run --no-delete --minimal-output
status=$(aws cloudformation describe-stacks --stack-name "$stack" --query 'Stacks[0].StackStatus' --output text)
[[ "$status" == "CREATE_COMPLETE" ]]
echo 'PASS Taskcat CREATE_COMPLETE' | tee -a "$evidence"
if [[ "$mode" == cloudformation-pipeline ]]; then
    # Remove the test VPC before deploying a separate stack to limit NAT charges.
    remove_stack 0
    echo '::endgroup::'
    echo '::group::Deploy / verify package and create an independent stack'
    current=$(package_digest)
    if [[ "$current" != "$digest" ]]; then
        echo 'Package changed after testing. Deployment blocked.' >&2
        exit 1
    fi
    echo "Deploy SHA256 $current" | tee -a "$evidence"
    jq -e '.Parameters | to_entries | map({ParameterKey: .key, ParameterValue: .value})' \
        parameters.json > "$LAB_CFN_WORK/deploy-parameters.json"
    stack="nt548-cfn-deploy-$nonce"
    echo "Deploy stack $stack in $AWS_REGION" | tee -a "$evidence"
    aws cloudformation create-stack --stack-name "$stack" \
        --template-body file://packaged.yml --capabilities CAPABILITY_AUTO_EXPAND \
        --parameters "file://$LAB_CFN_WORK/deploy-parameters.json" \
        --tags Key=Project,Value=nt548-labs "Key=WorkflowRun,Value=$GITHUB_RUN_ID" >/dev/null
    aws cloudformation wait stack-create-complete --stack-name "$stack"
    echo 'PASS independent CloudFormation deployment CREATE_COMPLETE' | tee -a "$evidence"
fi
echo '::endgroup::'
echo '::group::Verify / check the active VPC and authenticate both SSH hops'
mapfile -t ids < <(aws cloudformation describe-stacks --stack-name "$stack" --output json \
    | jq -r '.Stacks[0].Outputs[] | select(.OutputKey | endswith("InstanceId")) | .OutputValue')
[[ ${#ids[@]} == 2 ]]
aws ec2 wait instance-status-ok --instance-ids "${ids[@]}"
for attempt in $(seq 1 30); do
    online=$(aws ssm describe-instance-information \
        --filters "Key=InstanceIds,Values=${ids[0]},${ids[1]}" \
        --query 'length(InstanceInformationList[?PingStatus==`Online`])' --output text)
    if [[ "$online" == 2 ]]; then break; fi
    sleep 8
done
[[ "$online" == 2 ]]
python "$scripts/verify.py" --stack "$stack" --operator-cidr "$LAB_OPERATOR_CIDR" --region "$AWS_REGION" | tee -a "$evidence"
echo '::endgroup::'
