#!/usr/bin/env bash
set -euo pipefail
umask 077
temp=$(mktemp -d "$RUNNER_TEMP/lab-cfn.XXXXXX")
echo "LAB_CFN_WORK=$temp" >> "$GITHUB_ENV"
evidence="$RUNNER_TEMP/nt548-cfn-evidence.txt"
echo "GitHub $GITHUB_SHA" | tee "$evidence"
python3 -m venv --without-pip "$temp/venv"
source "$temp/venv/bin/activate"
(
    cd "$temp"
    curl -fsSL --retry 2 https://files.pythonhosted.org/packages/b7/3f/945ef7ab14dc4f9d7f40288d2df998d1837ee0888ec3659c813487572faa/pip-25.2-py3-none-any.whl -o pip.whl
    echo '6d67a2b4e7f14d8b31b8b52648866fa717f45a1eb70e83002f4331d07e953717  pip.whl' | sha256sum -c -
    PYTHONPATH="$temp/pip.whl" python -m pip install -q --ignore-installed --disable-pip-version-check --no-cache-dir \
      'pip==25.2' 'cfn-lint>=1.30,<2' 'taskcat==0.9.58' 'setuptools<81'
    python -m pip check
    python -c 'from importlib.metadata import version; print("Taskcat", version("taskcat"), "cfn-lint", version("cfn-lint"))'
    taskcat test run --help >/dev/null
)
source_repo="nt548-lab-cfn-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
source_branch='nt548/8d-devops'
aws codecommit create-repository --repository-name "$source_repo" \
    --repository-description 'Temporary NT548 lab templates only' >/dev/null
cleanup_source() {
    aws codecommit delete-repository --repository-name "$source_repo" --query repositoryId --output text | grep -Eq '^[a-f0-9-]+$'
    echo 'PASS removed temporary CodeCommit repository' | tee -a "$evidence"
}
trap cleanup_source EXIT
revision=$(python labs/02/codepipeline/publish-source.py --repo "$source_repo" --branch "$source_branch")
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]
echo "CodeCommit $source_branch $revision" | tee -a "$evidence"
for file in labs/01/cloudformation/template.yml labs/01/cloudformation/modules/*.yml \
            labs/02/codepipeline/{buildspec.yml,taskcat-config.py}; do
    mkdir -p "$temp/source/$(dirname "$file")"
    aws codecommit get-file --repository-name "$source_repo" --commit-specifier "$revision" \
        --file-path "$file" --query fileContent --output text | base64 -d > "$temp/source/$file"
    cmp "$file" "$temp/source/$file"
done
echo 'PASS six files retrieved and matched byte for byte' | tee -a "$evidence"
cd "$temp/source"
cfn-lint -t labs/01/cloudformation/template.yml labs/01/cloudformation/modules/*.yml
echo 'PASS cfn-lint root template and three nested stacks' | tee -a "$evidence"
