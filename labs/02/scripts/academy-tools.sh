#!/usr/bin/env bash
# Source this from a job on the designated AWS Academy EC2 runner.
set -euo pipefail
umask 077
: "${RUNNER_TEMP:?}"
if ! command -v aws >/dev/null; then
    aws_tmp=$(mktemp -d "$RUNNER_TEMP/nt548-cli.XXXXXX")
    curl -fsSL --retry 2 https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o "$aws_tmp/cli.zip"
    if command -v unzip >/dev/null; then
        unzip -q "$aws_tmp/cli.zip" -d "$aws_tmp"
    else
        python3 -m zipfile -e "$aws_tmp/cli.zip" "$aws_tmp"
        chmod -R u+X "$aws_tmp/aws"
        chmod u+x "$aws_tmp/aws/install" "$aws_tmp/aws/dist/aws"
    fi
    "$aws_tmp/aws/install" --install-dir "$aws_tmp/cli" --bin-dir "$aws_tmp/bin" >/dev/null
    export PATH="$aws_tmp/bin:$PATH"
fi
aws --version
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=''
role_arn=$(aws sts get-caller-identity --query Arn --output text)
[[ "$role_arn" =~ ^arn:aws:sts::[0-9]{12}:assumed-role/LabRole/i-[a-f0-9]+$ ]] || {
    echo 'Expected the Academy EC2 LabRole instance profile.' >&2
    exit 1
}
echo "::add-mask::$(cut -d: -f5 <<< "$role_arn")"
echo 'PASS LabRole EC2 identity in us-east-1'
