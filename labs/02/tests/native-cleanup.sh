#!/usr/bin/env bash
# Exercise the real CodeBuild shell block without AWS credentials or network.
set -euo pipefail
cd "$(dirname "$0")/../../.."
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
sed -n '/^        set -eu$/,/^        echo "PASS Taskcat"$/s/^        //p' labs/02/codepipeline/buildspec.yml > "$dir/build.sh"
grep -q '^taskcat test run --no-delete --minimal-output' "$dir/build.sh"
export LAB_TASKCAT_STACK=nt548-g4-00000000-pipe-test LAB_ARTIFACT_BUCKET=fixture
export stack_id_mock="arn:aws:cloudformation:ap-southeast-2:fixture:stack/$LAB_TASKCAT_STACK/fixture"
export calls="$dir/calls"
for scenario in pass test-failure wrong-stack rollback delete-failure wait-failure; do
    mkdir "$dir/$scenario"
    : > "$calls"
    set +e
    (
        set -e
        cd "$dir/$scenario"
        # Never fall through to the installed CLI or submit a real stack.
        python() { return 0; }
        taskcat() { [[ "$scenario" != test-failure ]]; }
        aws() {
            [[ "$1" == cloudformation ]] || exit 91
            case "$2" in
                package) ;;
                describe-stacks)
                    case "$6" in
                        'Stacks[0].StackId')
                            [[ "$4" == "$LAB_TASKCAT_STACK" ]] || exit 92
                            if [[ "$scenario" == wrong-stack ]]; then echo unrelated; else echo "$stack_id_mock"; fi ;;
                        'Stacks[0].StackStatus')
                            [[ "$4" == "$stack_id_mock" ]] || exit 93
                            if [[ "$scenario" == rollback ]]; then echo ROLLBACK_COMPLETE; else echo CREATE_COMPLETE; fi ;;
                        *) exit 94 ;;
                    esac ;;
                delete-stack)
                    [[ "$4" == "$stack_id_mock" ]] || exit 95
                    echo delete >> "$calls"
                    [[ "$scenario" != delete-failure ]] ;;
                wait)
                    [[ "$3" == stack-delete-complete && "$5" == "$stack_id_mock" ]] || exit 96
                    echo wait >> "$calls"
                    [[ "$scenario" != wait-failure ]] ;;
                *) exit 97 ;;
            esac
        }
        source ../build.sh
    ) > "$dir/out" 2>&1
    rc=$?
    set -e
    if [[ "$scenario" == pass ]]; then
        [[ "$rc" == 0 ]]
        grep -qx 'PASS Taskcat' "$dir/out"
    else
        [[ "$rc" != 0 ]]
        ! grep -qx 'PASS Taskcat' "$dir/out" || exit 98
    fi
    case "$scenario" in
        wrong-stack) [[ ! -s "$calls" ]] ;;
        delete-failure) [[ "$(cat "$calls")" == delete ]] ;;
        *) [[ "$(cat "$calls")" == $'delete\nwait' ]] ;;
    esac
    echo "PASS CodeBuild fixture $scenario"
done
