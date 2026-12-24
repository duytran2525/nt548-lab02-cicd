#!/usr/bin/env bash
# Offline failure tests. The script under test receives only local stand-ins for AWS and Taskcat.
set -euo pipefail
cd "$(dirname "$0")/../../.."
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
export AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1 GITHUB_RUN_ID=fixture
export LAB_CFN_MODE=cloudformation-pipeline LAB_OPERATOR_INSTANCE=test-client
export LAB_OPERATOR_CIDR=192.0.2.1/32 LAB_OPERATOR_PUBLIC_KEY='ssh-ed25519 test'
export AWS_EC2_METADATA_DISABLED=true AWS_ENDPOINT_URL=http://127.0.0.1:1
export AWS_ACCESS_KEY_ID=fixture AWS_SECRET_ACCESS_KEY=fixture
export PATH="$root/bin:$PATH"
mkdir "$root/bin"
cat > "$root/bin/aws" <<'MOCK'
#!/usr/bin/env bash
set -eu
echo "$1 $2" >> "$RUNNER_TEMP/calls"
case "$1 $2" in
    's3api create-bucket'|'s3api put-public-access-block'|'s3 rb'|'cloudformation wait'|'cloudformation delete-stack') ;;
    'cloudformation package') printf 'Resources: {}\n' > build/packaged.yml ;;
    'cloudformation describe-stacks') echo CREATE_COMPLETE ;;
    'cloudformation describe-stack-events') ;;
    's3 cp')
        mkdir -p "$4"
        for n in 1 2 3; do echo "$n" > "$4/$n.template"; done
        if [[ "$CASE" == nested-change && -e "$RUNNER_TEMP/tested" ]]; then
            echo 'unexpected revision' >> "$4/2.template"
        fi
        ;;
    *) echo "Unexpected call $1 $2" >&2; exit 91 ;;
esac
MOCK
cat > "$root/bin/taskcat" <<'MOCK'
#!/usr/bin/env bash
set -eu
touch "$RUNNER_TEMP/tested"
case "$CASE" in
    test-failure) echo 'Synthetic Taskcat failure' >&2; exit 31 ;;
    params-change) echo ' ' >> parameters.json ;;
    root-change) echo '# changed' >> packaged.yml ;;
esac
MOCK
chmod +x "$root/bin/aws" "$root/bin/taskcat"
[[ $(command -v aws) == "$root/bin/aws" && $(command -v taskcat) == "$root/bin/taskcat" ]]
for CASE in test-failure root-change params-change nested-change; do
    export CASE RUNNER_TEMP="$root/$CASE" LAB_CFN_WORK="$root/$CASE/work"
    mkdir -p "$LAB_CFN_WORK/venv/bin" "$LAB_CFN_WORK/source/labs/02/codepipeline"
    touch "$LAB_CFN_WORK/venv/bin/activate"
    cp labs/02/codepipeline/taskcat-config.py "$LAB_CFN_WORK/source/labs/02/codepipeline/"
    if bash labs/02/scripts/academy-cloudformation.sh > "$RUNNER_TEMP/log" 2>&1; then
        echo "Unexpected success for $CASE" >&2
        exit 1
    fi
    expected='Package changed after testing. Deployment blocked.'
    if [[ "$CASE" == test-failure ]]; then expected='Synthetic Taskcat failure'; fi
    grep -Fq "$expected" "$RUNNER_TEMP/log" || { cat "$RUNNER_TEMP/log"; exit 1; }
    grep -qx 'cloudformation delete-stack' "$RUNNER_TEMP/calls"
    grep -qx 's3 rb' "$RUNNER_TEMP/calls"
    if grep -Eq '^cloudformation (create-stack|deploy)$' "$RUNNER_TEMP/calls"; then exit 1; fi
    echo "PASS offline $CASE prevented deployment and triggered cleanup"
done
