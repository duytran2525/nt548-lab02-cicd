"""Cross-check the redacted Sydney run. Local files only, no AWS CLI or credentials."""

from datetime import datetime
from hashlib import sha256
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import subprocess

ROOT = Path(__file__).resolve().parents[3]
REGION = "ap-southeast-2"
REVISION = "4fc8130ba1af81a86eb5cfa7fb094362e431c18a"
FIRST_REVISION = "d61a6fe6cef3930557610dcce6c8498226b869ac"
OUTPUT_SHA = "5dddda62f0d6c8472e3a61dc41e51459838e6776ce8943c74d5f1f70504e2716"
NESTED = ("Compute", "Network", "Security")
STAGES = (
    ("Source", "CodeCommit", "CodeCommit"),
    ("BuildAndTest", "CfnLintAndTaskcat", "CodeBuild"),
    ("Deploy", "DeployCloudFormation", "CloudFormation"),
)
INVENTORY = set("""
    buckets buildProjects elasticIPs functions instances interfaces internetGateways
    keyPairs launchTemplates logGroups natGateways pipelines profiles repositories
    roles routeTables securityGroups subnets volumesInRegion vpcs
""".split())
SOURCES = (
    "labs/01/cloudformation/template.yml",
    "labs/01/cloudformation/modules/compute.yml",
    "labs/01/cloudformation/modules/network.yml",
    "labs/01/cloudformation/modules/security.yml",
    "labs/02/codepipeline/buildspec.yml",
    "labs/02/codepipeline/taskcat-config.py",
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def instant(value):
    # Python 3.10 cannot parse the AWS 'Z' suffix directly.
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(t.utcoffset() is not None, "Timestamp missing timezone")
    return t


def ordered(*times):
    return all(a <= b for a, b in zip(times, times[1:]))


def load_records():
    folder = ROOT / "labs/02/evidence/native"
    return {p.stem: json.loads(p.read_text(encoding="utf-8-sig")) for p in folder.glob("*.json")}


def check_run(run, index):
    success = index == 3
    require(run["region"] == REGION and run["revision"] == (REVISION if index > 1 else FIRST_REVISION),
            f"Run {index}: unexpected region or CodeCommit revision")
    require(re.fullmatch(r"[0-9a-f]{64}", run["executionSHA256"]), "Invalid execution fingerprint")
    require(run["status"] == ("Succeeded" if success else "Failed"), f"Run {index}: status")
    expected = ["Succeeded", "Succeeded", "Failed", "Succeeded"] if success else ["Succeeded", "Failed"]
    actions = run["actions"]
    require([a["status"] for a in actions] == expected, f"Run {index}: action results")
    clock = []
    for j, action in enumerate(actions):
        require((action["stage"], action["action"], action["provider"]) == STAGES[min(j, 2)],
                f"Run {index}: unexpected action or provider")
        clock.extend((instant(action["start"]), instant(action["end"])))
    require(ordered(*clock), f"Run {index}: reversed or overlapping stages")
    build = run["build"]
    status = "SUCCEEDED" if success else "FAILED"
    phases = [(p["phase"], p["status"]) for p in build["phases"]]
    require(build["status"] == status and build["image"] == "aws/codebuild/standard:7.0"
            and build["size"] == "BUILD_GENERAL1_SMALL", f"Run {index}: CodeBuild project")
    names = ("SUBMITTED QUEUED PROVISIONING DOWNLOAD_SOURCE INSTALL PRE_BUILD BUILD "
             "POST_BUILD UPLOAD_ARTIFACTS FINALIZING").split()
    require(phases == [(name, status if name == "BUILD" else "SUCCEEDED") for name in names]
            + [("COMPLETED", None)], f"Run {index}: inconsistent CodeBuild phases")
    messages = ["PASS cfn-lint", "version 0.9.58"]
    if success:
        messages.extend(("PASS Taskcat cleanup", "PASS Taskcat"))
    require([event["message"] for event in run["log"]] == messages, f"Run {index}: CodeBuild checks")
    require(ordered(clock[2], *(instant(e["time"]) for e in run["log"]), clock[3]),
            f"Run {index}: log outside BuildAndTest")
    return clock


def stack_events(timeline):
    require([s["stack"] for s in timeline] ==
            ["foundation", "pipeline", "test", "test", "test", "target", "target"], "Stack sequence")
    lifecycles = []
    nested = 0
    for i, stack in enumerate(timeline):
        states = ["CREATE_IN_PROGRESS", "CREATE_COMPLETE"]
        if i == 0:
            states += ["UPDATE_IN_PROGRESS", "UPDATE_COMPLETE_CLEANUP_IN_PROGRESS", "UPDATE_COMPLETE"] * 3
        elif i == 2:
            states += ["DELETE_IN_PROGRESS", "DELETE_FAILED"]
        elif i == 5:
            states = ["CREATE_IN_PROGRESS", "ROLLBACK_IN_PROGRESS", "ROLLBACK_COMPLETE"]
        states += ["DELETE_IN_PROGRESS", "DELETE_COMPLETE"]
        require([event["status"] for event in stack["events"]] == states, f"Stack {i+1}: lifecycle")
        times = [instant(e["time"]) for e in stack["events"]]
        require(ordered(*times), f"Stack {i+1}: event order")
        expected = dict.fromkeys(NESTED, "DELETE_COMPLETE") if i in (2, 3, 4, 6) else {}
        require(stack["nested"] == expected, f"Stack {i+1}: unexpected nested results")
        nested += len(stack["nested"])
        lifecycles.append(times)
    return lifecycles, nested


def validate(data, checks):
    runs = [data[f"attempt-{i}"] for i in (1, 2, 3)]
    first, second, last = runs
    a, b, c = [check_run(run, i) for i, run in enumerate(runs, 1)]
    require(len({r["executionSHA256"] for r in runs}) == 3, "Duplicate execution")
    expected_sources = {f: sha256((ROOT / f).read_bytes()).hexdigest() for f in SOURCES}
    require(second["codeCommitFiles"] == last["codeCommitFiles"] == expected_sources, "Six source files")
    # Only the buildspec changed. Historical SHA-256 checked against GitHub commit c439750.
    expected_sources["labs/02/codepipeline/buildspec.yml"] = (
        "4f309d3371afa04fda188d0b5ec311deace91794bf373a1996d02297c514379b")
    require(first["codeCommitFiles"] == expected_sources, "First source manifest")
    require(last["buildArtifact"] == {"sha256": OUTPUT_SHA, "files": ["packaged.yml", "parameters.json"]},
            "Recorded BuildOutput digest or file list")
    require(data["before-retry"] == dict(last, status="Failed", actions=last["actions"][:3]),
            "Deploy retry changed the execution, build or artifact")
    report = data["verified"]
    require(report["sourceCommit"] == REVISION and report["stages"] == dict.fromkeys(
        (stage[0] for stage in STAGES), "Succeeded") and report["deployRetries"] == 1, "Verified stages")
    require(report["checks"] == ["PASS cfn-lint", "PASS Taskcat cleanup", "PASS Taskcat"]
            and report["nested"] == list(NESTED) and report["targetStack"] == "CREATE_COMPLETE"
            and report["testStack"] == "DELETE_COMPLETE", "Verified stacks and log")
    times, children = stack_events(data["timeline"])
    base, pipe, t1, t2, t3, rollback, target = times
    require(ordered(base[1], pipe[0], pipe[1], a[0], a[-1], t1[-1], base[2], base[4], b[0],
                    b[-1], base[5], base[7], c[0]), "Run boundaries and updates")
    for i, (run, test, clock) in enumerate(zip(runs, [t1, t2, t3], [a, b, c]), 1):
        require(ordered(instant(run["log"][1]["time"]), test[0], test[1], test[2], clock[3]),
                f"Run {i}: Taskcat test not within the corresponding build")
    require(t2[-1] <= b[3] and t3[-1] == instant(report["testDeleted"])
            and ordered(c[2], instant(report["buildStarted"]), instant(last["log"][0]["time"]),
                        t3[0], t3[-1], instant(last["log"][2]["time"]), c[3]), "Test cleanup before Deploy")
    # CloudTrail records seconds. First attempt needed a second deletion request.
    errors = data["errors"]
    describe = ("DescribeStacks", "AccessDenied", False)
    require([(e["action"], e["error"], e.get("stackNameProvided")) for e in errors] ==
            [describe, ("DeleteParameter", "AccessDenied", None), describe, describe,
             ("DeleteParameter", "ParameterNotFound", None)] and all(e["role"] == "BuildRole" for e in errors),
            "BuildRole failure history")
    e1, e2, e3, e4, e5 = (instant(e["time"]) for e in errors)
    require(ordered(t1[1], e1, e2, t1[3], e3, t1[4], t2[1], e4, t2[2], e5, t2[-1]),
            "CloudTrail times inconsistent with the two failed builds")
    role = data["role-failure"]
    require((role["logicalResource"], role["status"], role["action"], role["resource"], role["targetService"])
            == ("Network", "CREATE_FAILED", "iam:PassRole", "DeployRole", "cloudformation.amazonaws.com"),
            "Unexpected Deploy failure")
    require(c[4] == instant(report["firstDeployStarted"]) and c[6] == instant(report["deployStarted"])
            and ordered(c[4], rollback[0], instant(role["time"]), rollback[1], rollback[2], c[5],
                        rollback[3], rollback[4], base[8], base[10], c[6], target[0], target[1], c[7]),
            "Rollback, IAM update and retry order")
    net, cleanup = data["network"], data["cleanup"]
    require(net["revision"] == cleanup["revision"] == REVISION and cleanup["region"] == REGION,
            "Network or inventory from another deployment")
    require(net["checks"] == list(checks) and len(checks) == 10
            and net["ec2Healthy"] == net["ssmOnline"] == 2, "Network, SSM and SSH")
    require(ordered(c[7], instant(net["checkedAt"]), pipe[-2], pipe[-1], target[-2], target[-1],
                    base[-2], base[-1], instant(cleanup["checkedAt"])), "Network checks or teardown order")
    require(cleanup["stacksDeleted"] == len(times) + children == 19 and cleanup["resourcesDeleted"] == 119,
            "Inventory totals")
    remaining = cleanup["remaining"]
    require(set(remaining) == INVENTORY and all(type(n) is int and n == 0 for n in remaining.values()),
            "Incomplete or nonempty final inventory")
    return (f"CodePipeline {REVISION[:12]}, 3/3 stages, 1 Deploy retry, "
            f"10/10 checks, {len(times)}+{children} stacks deleted")


def verify_history(data):
    """Use local blobs, not a checkout with possibly converted line endings."""
    commits = ("c439750768875cc8ab4f57b5bc50e77dcc46b602",
               "b5c062efec78861418fb27d76241f7df98bf7af6",
               "9b2c1dab9e3c5fa541f78eff43478d6771345360")
    for i, commit in enumerate(commits, 1):
        for path in SOURCES:
            blob = subprocess.run(["git", "cat-file", "blob", f"{commit}:{path}"], cwd=ROOT,
                                  env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL=""),
                                  capture_output=True)
            require(blob.returncode == 0, f"Missing {commit[:7]}:{path}. Use a clone with full PR history.")
            require(sha256(blob.stdout).hexdigest() == data[f"attempt-{i}"]["codeCommitFiles"][path],
                    f"Run {i}: wrong Git blob for {path}")
        print(f"PASS run {i}: 6/6 source files match Git {commit[:7]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git-history", action="store_true", help="Also compare the original three Git revisions")
    args = parser.parse_args()
    try:
        records = load_records()
        network = runpy.run_path(str(Path(__file__).with_name("verify-pipeline.py")))["NETWORK"]
        print("PASS", validate(records, ["PASS " + item for item in network]))
        if args.git_history:
            verify_history(records)
    except (KeyError, TypeError, ValueError, OSError, IndexError) as error:
        raise SystemExit(f"FAIL native evidence: {error}") from error
