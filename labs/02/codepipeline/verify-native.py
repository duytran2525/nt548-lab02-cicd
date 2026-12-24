"""Read one completed personal pipeline execution. Only emit allowlisted fields."""

import argparse
from datetime import datetime
import json
import re
import subprocess
import sys

STAGES = {
    "Source": ("CodeCommit", "CodeCommit"),
    "BuildAndTest": ("CfnLintAndTaskcat", "CodeBuild"),
    "Deploy": ("DeployCloudFormation", "CloudFormation"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def timestamp(value):
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise ValueError("Invalid AWS timestamp") from None
    require(when.utcoffset() is not None, "AWS timestamp is missing a timezone")
    return when


def log_checks(aws, logs, checks):
    # CloudWatch can return an empty page before the end of a completed build.
    token = None
    seen = set()
    found = []
    while True:
        page = aws("logs", "get-log-events", "--log-group-name", logs["groupName"],
                   "--log-stream-name", logs["streamName"], "--start-from-head",
                   *(("--next-token", token) if token else ()))
        found.extend(e["message"].strip() for e in page["events"] if e["message"].strip() in checks)
        next_token = page.get("nextForwardToken")
        if not next_token or next_token == token:
            return found
        require(next_token not in seen, "CloudWatch pagination loop")
        seen.add(next_token)
        token = next_token


def link_artifact(producer, consumer, name):
    artifacts = producer["output"]["outputArtifacts"]
    require(len(artifacts) == 1 and artifacts[0]["name"] == name
            and artifacts[0]["s3location"]["bucket"] and artifacts[0]["s3location"]["key"]
            and artifacts == consumer["input"]["inputArtifacts"], "Wrong " + name + " artifact")
    return artifacts


def verify(aws, base, pipeline, execution, revision):
    require(re.fullmatch(r"nt548-g4-[a-f0-9]{8}", base), "Invalid lab prefix")
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Invalid source SHA")
    run = aws("codepipeline", "get-pipeline-execution", "--pipeline-name", pipeline,
              "--pipeline-execution-id", execution)["pipelineExecution"]
    require(run["pipelineExecutionId"] == execution and run["status"] == "Succeeded",
            "Execution did not succeed")
    sources = [(a["name"], a["revisionId"]) for a in run["artifactRevisions"]]
    require(sources == [("SourceOutput", revision)], "Unexpected source revision")
    rows = aws("codepipeline", "list-action-executions", "--pipeline-name", pipeline,
               "--filter", f"pipelineExecutionId={execution}")["actionExecutionDetails"]
    require(len(rows) in (3, 4) and {a["stageName"] for a in rows} == STAGES.keys(),
            "Expected three stages and at most one Deploy retry")
    actions = {a["stageName"]: a for a in rows if a["status"] == "Succeeded"}
    failed = [a for a in rows if a["status"] != "Succeeded"]
    require(actions.keys() == STAGES.keys() and len(failed) == len(rows) - 3,
            "Expected one success per stage")
    for a in rows:
        name, provider = STAGES[a["stageName"]]
        require(a["pipelineExecutionId"] == execution and a["actionName"] == name
                and a["input"]["actionTypeId"]["provider"] == provider, "Wrong execution or provider")
        require(timestamp(a["startTime"]) <= timestamp(a["lastUpdateTime"]), "Reversed action times")
    source, test, release = (actions[stage] for stage in STAGES)
    require(timestamp(source["lastUpdateTime"]) <= timestamp(test["startTime"]), "Source incomplete")
    link_artifact(source, test, "SourceOutput")
    output = link_artifact(test, release, "BuildOutput")
    if failed:
        prior = failed[0]
        require(prior["stageName"] == "Deploy" and prior["status"] == "Failed"
                and prior["input"]["configuration"] == actions["Deploy"]["input"]["configuration"]
                and prior["input"]["inputArtifacts"] == output
                and timestamp(prior["lastUpdateTime"]) <= timestamp(release["startTime"]),
                "Unverified Deploy retry")
    src = actions["Source"]["input"]["configuration"]
    require(src["RepositoryName"] == base + "-source" and src["BranchName"] == "nt548/8d-devops",
            "Unexpected repository or branch")
    deploy = actions["Deploy"]["input"]["configuration"]
    require(deploy["StackName"] == base + "-app" and deploy["ActionMode"] == "CREATE_UPDATE"
            and deploy["TemplatePath"] == "BuildOutput::packaged.yml"
            and deploy["TemplateConfiguration"] == "BuildOutput::parameters.json",
            "Unexpected deployment input")
    ref = actions["BuildAndTest"]["output"]["executionResult"]["externalExecutionId"]
    build = aws("codebuild", "batch-get-builds", "--ids", ref.split("/")[-1])["builds"][0]
    require(build["id"] == ref.split("/")[-1] and build["projectName"] == base + "-pipe-build"
            and build["buildStatus"] == "SUCCEEDED" and build["resolvedSourceVersion"] == revision,
            "Build source or result mismatch")
    logs = build["logs"]
    checks = ["PASS cfn-lint", "PASS Taskcat cleanup", "PASS Taskcat"]
    require(log_checks(aws, logs, checks) == checks,
            "Missing or ambiguous CodeBuild test output")
    stacks = aws("cloudformation", "list-stacks")["StackSummaries"]
    start, build_end = timestamp(build["startTime"]), timestamp(build["endTime"])
    first = timestamp((failed or [release])[0]["startTime"])
    deploy_start = timestamp(release["startTime"])
    require(timestamp(test["startTime"]) <= start <= build_end <= timestamp(test["lastUpdateTime"]) <= first,
            "Build times inconsistent with actions")
    tests = [s for s in stacks if s["StackName"] == base + "-pipe-test"
             and start <= timestamp(s["CreationTime"]) <= build_end]
    require(len(tests) == 1 and tests[0]["StackStatus"] == "DELETE_COMPLETE",
            "Expected one deleted test stack")
    # DeletionTime marks the request. Use the root event to prove completion.
    stack_id = tests[0]["StackId"]
    history = aws("cloudformation", "describe-stack-events", "--stack-name", stack_id)["StackEvents"]

    def root_events(status):
        return [timestamp(e["Timestamp"]) for e in history
                if e.get("PhysicalResourceId") == stack_id and e["ResourceStatus"] == status]

    created = root_events("CREATE_COMPLETE")
    deleted = root_events("DELETE_COMPLETE")
    require(len(created) == len(deleted) == 1 and timestamp(tests[0]["CreationTime"])
            <= created[0] <= deleted[0] <= build_end, "Test creation or cleanup not confirmed in build")
    root = aws("cloudformation", "describe-stacks", "--stack-name", base + "-app")["Stacks"][0]
    require(root["StackStatus"] == "CREATE_COMPLETE" and
            deploy_start <= timestamp(root["CreationTime"]) <= timestamp(release["lastUpdateTime"]),
            "Expected a fresh target stack")
    children = aws("cloudformation", "list-stack-resources", "--stack-name",
                   root["StackId"])["StackResourceSummaries"]
    nested = [s for s in children if s["ResourceType"] == "AWS::CloudFormation::Stack"]
    ready = sorted(s["LogicalResourceId"] for s in nested)
    require(ready == ["Compute", "Network", "Security"]
            and all(s["ResourceStatus"] == "CREATE_COMPLETE" for s in nested), "Incomplete nested deployment")
    return {"sourceCommit": revision, "stages": {k: actions[k]["status"] for k in STAGES},
            "buildStarted": start.isoformat(), "checks": checks, "testStack": "DELETE_COMPLETE",
            "testDeleted": deleted[0].isoformat(), "deployStarted": deploy_start.isoformat(),
            "deployRetries": len(failed), "firstDeployStarted": first.isoformat(),
            "targetStack": "CREATE_COMPLETE", "nested": ready}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "pipeline", "execution", "revision", "region"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()

    def aws(*command):
        result = subprocess.run(["aws", *command, "--region", args.region, "--no-cli-pager",
                                 "--output", "json"], capture_output=True)
        require(result.returncode == 0, f"Read failed: {command[0]} {command[1]}")
        return json.loads(result.stdout)

    try:
        report = verify(aws, args.base, args.pipeline, args.execution, args.revision)
    except (ValueError, KeyError, IndexError, TypeError) as error:
        sys.exit(str(error) if type(error) is ValueError else "Incomplete AWS response")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
