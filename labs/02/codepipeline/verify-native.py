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
    output = actions["BuildAndTest"]["output"]["outputArtifacts"]
    require(len(output) == 1 and output[0]["name"] == "BuildOutput"
            and output[0]["s3location"]["bucket"] and output[0]["s3location"]["key"]
            and actions["Deploy"]["input"]["inputArtifacts"] == output, "Wrong build artifact")
    if failed:
        prior = failed[0]
        require(prior["stageName"] == "Deploy" and prior["status"] == "Failed"
                and prior["input"]["configuration"] == actions["Deploy"]["input"]["configuration"]
                and prior["input"]["inputArtifacts"] == output
                and datetime.fromisoformat(prior["lastUpdateTime"].replace("Z", "+00:00")) <=
                datetime.fromisoformat(actions["Deploy"]["startTime"].replace("Z", "+00:00")),
                "Unverified Deploy retry")
    src = actions["Source"]["input"]["configuration"]
    require(src["RepositoryName"] == base + "-source" and src["BranchName"] == "nt548/8d-devops",
            "Unexpected repository or branch")
    deploy = actions["Deploy"]["input"]["configuration"]
    require(deploy["StackName"] == base + "-app"
            and deploy["TemplatePath"] == "BuildOutput::packaged.yml"
            and deploy["TemplateConfiguration"] == "BuildOutput::parameters.json",
            "Unexpected deployment input")
    ref = actions["BuildAndTest"]["output"]["executionResult"]["externalExecutionId"]
    build = aws("codebuild", "batch-get-builds", "--ids", ref.split("/")[-1])["builds"][0]
    require(build["id"] == ref.split("/")[-1] and build["projectName"] == base + "-pipe-build"
            and build["buildStatus"] == "SUCCEEDED" and build["resolvedSourceVersion"] == revision,
            "Build source or result mismatch")
    logs = build["logs"]
    events = aws("logs", "get-log-events", "--log-group-name", logs["groupName"],
                 "--log-stream-name", logs["streamName"], "--start-from-head")["events"]
    checks = ["PASS cfn-lint", "PASS Taskcat cleanup", "PASS Taskcat"]
    require([e["message"].strip() for e in events if e["message"].strip() in checks] == checks,
            "Missing or ambiguous CodeBuild test output")
    stacks = aws("cloudformation", "list-stacks")["StackSummaries"]
    start = datetime.fromisoformat(build["startTime"].replace("Z", "+00:00"))
    end = datetime.fromisoformat(actions["Deploy"]["startTime"].replace("Z", "+00:00"))
    tests = [s for s in stacks if s["StackName"] == base + "-pipe-test"
             and datetime.fromisoformat(s["CreationTime"].replace("Z", "+00:00")) >= start]
    require(len(tests) == 1 and tests[0]["StackStatus"] == "DELETE_COMPLETE",
            "Expected one deleted test stack")
    # DeletionTime marks the request. Use the root event to prove completion.
    stack_id = tests[0]["StackId"]
    history = aws("cloudformation", "describe-stack-events", "--stack-name", stack_id)["StackEvents"]
    deleted = [datetime.fromisoformat(e["Timestamp"].replace("Z", "+00:00")) for e in history
               if e.get("PhysicalResourceId") == stack_id and e["ResourceStatus"] == "DELETE_COMPLETE"]
    first = datetime.fromisoformat((failed or [actions["Deploy"]])[0]["startTime"].replace("Z", "+00:00"))
    require(len(deleted) == 1 and start <= deleted[0] <= first <= end, "Test cleanup not confirmed before Deploy")
    root = aws("cloudformation", "describe-stacks", "--stack-name", base + "-app")["Stacks"][0]
    require(root["StackStatus"] == "CREATE_COMPLETE" and
            datetime.fromisoformat(root["CreationTime"].replace("Z", "+00:00")) >= end,
            "Expected a fresh target stack")
    children = aws("cloudformation", "list-stack-resources", "--stack-name",
                   root["StackId"])["StackResourceSummaries"]
    ready = sorted(s["LogicalResourceId"] for s in children
                   if s["ResourceType"] == "AWS::CloudFormation::Stack"
                   and s["ResourceStatus"] == "CREATE_COMPLETE")
    require(ready == ["Compute", "Network", "Security"], "Incomplete nested deployment")
    return {"sourceCommit": revision, "stages": {k: actions[k]["status"] for k in STAGES},
            "buildStarted": start.isoformat(), "checks": checks, "testStack": "DELETE_COMPLETE",
            "testDeleted": deleted[0].isoformat(), "deployStarted": end.isoformat(),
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
