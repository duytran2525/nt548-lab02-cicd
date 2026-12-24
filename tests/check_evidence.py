"""Check the submitted historical evidence locally. No network or cloud credentials."""
import json
from datetime import datetime
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "labs/02/evidence"


def check(condition, message):
    if not condition:
        raise SystemExit("FAIL " + message)


def load(name):
    return json.loads((E / name).read_text(encoding="utf-8-sig"))


runs = {int(r["id"]): r for r in load("runs.json")}
for rid, info in runs.items():
    check(info["conclusion"] == "success" and info["jobs"] and
          all(j["conclusion"] == "success" for j in info["jobs"]), f"Run {rid}")
    check(info["html_url"].endswith("/" + str(rid)), f"Run URL {rid}")

checks = (
    "PASS VPC and public/private subnets",
    "PASS attached internet gateway and public NAT with an Elastic IP",
    "PASS public route through IGW and private route through NAT",
    "PASS default group locked down and SSH sources restricted",
    "PASS EC2 placement, public/private IPv4 and IMDSv2",
    "PASS public instance reached the private SSH service",
    "PASS public HTTPS egress observed through its own IPv4",
    "PASS private HTTPS egress observed through NAT",
    "PASS authenticated SSH login to public from operator",
    "PASS authenticated SSH login to private through public",
)


def result(file, run_id):
    data = load(file + ".json")
    check(data["url"] == runs[run_id]["html_url"], file + " run mismatch")
    check(data["headSha"] == runs[run_id]["head_sha"], file + " revision mismatch")
    check(data["conclusion"] == "success", file + " result")
    return data["checks"]


tf = result("terraform", 49240801353)
cf = result("cloudformation", 49241362669)
for engine, log in [("Terraform", tf), ("CloudFormation", cf)]:
    for row in checks:
        check(log.count(row) == 1, engine + " / " + row)
    check(log.index(checks[0]) < log.index(checks[-1]), engine + " order")
    check("PASS removed temporary SSH client and its security group" in log, "operator cleanup")
    print(f"PASS {engine} {len(checks)}/{len(checks)} network checks")
for line in ("Passed checks: 8, Failed checks: 0, Skipped checks: 0",
             "Apply complete! Resources: 23 added, 0 changed, 0 destroyed.",
             "Apply complete! Resources: 0 added, 0 changed, 23 destroyed.",
             "PASS no managed Terraform resources left in this state"):
    check(line in tf, line)
for line in ("PASS Taskcat CREATE_COMPLETE", "PASS deleted CloudFormation root and child stacks",
             "PASS removed temporary S3 bucket", "PASS removed temporary CodeCommit repository"):
    check(line in cf, line)
audit = result("preflight", 49243316978)
for key in ("Remaining lab instances", "Remaining lab VPCs", "Active or deleting NAT gateways",
            "EIPs allocated", "Active test stacks", "Temporary template buckets"):
    check(key + " 0" in audit, key)
print("PASS Checkov 8/8, Terraform 23 created & destroyed, Taskcat and post-run inventory")

import importlib.util

spec = importlib.util.spec_from_file_location("pipeline", E.parent / "scripts/verify-pipeline.py")
pipeline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pipeline)
lines = (E / "nt548-cfn-evidence.txt").read_text(encoding="utf-8-sig").splitlines()
sha, revision, digest = pipeline.check(lines)
check(result("pipeline", 49256605586) == lines, "pipeline logs disagree")
check(runs[49256605586]["head_sha"] == sha, "pipeline source")
inventory = load("pipeline.json")["audit"]
check(inventory["url"] == runs[49256854488]["html_url"], "final inventory")
for item in ("Remaining lab instances 0", "Remaining lab VPCs 0", "Active test stacks 0",
             "UNAVAILABLE codebuild list-projects AccessDeniedException"):
    check(item in inventory["checks"], item)
print(f"PASS Academy pipeline, revision {revision[:10]}, package {digest[:12]}")

# Native AWS run uses a separate CodeCommit repository and an isolated lifecycle.
native = load("native/verified.json")
execution = load("native/attempt-3.json")
network = load("native/network.json")
cleanup = load("native/cleanup.json")
timeline = load("native/timeline.json")
rev = native["sourceCommit"]
check(execution["revision"] == network["revision"] == cleanup["revision"] == rev, "native source")
check(execution["status"] == "Succeeded" and execution["build"]["status"] == "SUCCEEDED", "native build")
stages = [("Source", "CodeCommit"), ("BuildAndTest", "CodeBuild"), ("Deploy", "CloudFormation")]
actions = [a for a in execution["actions"] if a["status"] == "Succeeded"]
before = load("native/before-retry.json")
check(before["status"] == "Failed" and before["executionSHA256"] == execution["executionSHA256"] and
      before["buildArtifact"] == execution["buildArtifact"] and before["actions"] == execution["actions"][:3] and
      before["actions"][-1]["status"] == "Failed" and before["actions"][-1]["stage"] == "Deploy" and
      len(execution["actions"]) == 4 and native["deployRetries"] == 1, "Deploy retry")
check([(a["stage"], a["provider"]) for a in actions] == stages and
      all(a["status"] == native["stages"][a["stage"]] == "Succeeded" for a in actions), "native stages")
check([x["message"] for x in execution["log"] if x["message"].startswith("PASS ")] ==
      native["checks"] == ["PASS cfn-lint", "PASS Taskcat cleanup", "PASS Taskcat"], "CodeBuild checks")
check(execution["buildArtifact"]["files"] == ["packaged.yml", "parameters.json"], "BuildOutput")
sources = ["labs/01/cloudformation/template.yml", "labs/02/codepipeline/buildspec.yml",
           "labs/02/codepipeline/taskcat-config.py"]
sources += [f"labs/01/cloudformation/modules/{x}.yml" for x in ("compute", "network", "security")]
check({f: sha256((ROOT / f).read_bytes()).hexdigest() for f in sources} == execution["codeCommitFiles"],
      "six submitted files differ from CodeCommit")
attempts = [load(f"native/attempt-{i}.json") for i in (1, 2)] + [execution]
check(len({run["executionSHA256"] for run in attempts}) == 3, "distinct executions")
for failed in attempts[:2]:
    check(failed["status"] == "Failed" and [(a["stage"], a["status"]) for a in failed["actions"]] ==
          [("Source", "Succeeded"), ("BuildAndTest", "Failed")], "Deploy blocked after failed test")
check(attempts[1]["codeCommitFiles"] == execution["codeCommitFiles"], "source after IAM change")
check(native["testStack"] == "DELETE_COMPLETE" and native["targetStack"] == "CREATE_COMPLETE" and
      native["nested"] == ["Compute", "Network", "Security"], "native stack state")
check([row["stack"] for row in timeline] == ["foundation", "pipeline", "test", "test", "test", "target", "target"],
      "CloudFormation timeline")
dt = datetime.fromisoformat
for run, stack in zip(attempts, timeline[2:5]):
    check(dt(run["actions"][1]["start"]) <= dt(stack["events"][0]["time"]) <= dt(run["actions"][1]["end"]),
          "test outside expected build")
check(dt(native["buildStarted"]) <= dt(native["testDeleted"]) == dt(timeline[4]["events"][-1]["time"]) <=
      dt(native["firstDeployStarted"]) == dt(before["actions"][-1]["start"]) <= dt(timeline[5]["events"][0]["time"]) <=
      dt(timeline[5]["events"][-1]["time"]) <= dt(native["deployStarted"]) == dt(actions[2]["start"]) <=
      dt(timeline[6]["events"][0]["time"]) <=
      dt(actions[2]["end"]) <= dt(network["checkedAt"]) <= dt(timeline[6]["events"][-1]["time"]) <=
      dt(cleanup["checkedAt"]), "cleanup/deploy order")
check(network["checks"] == list(checks) and network["ssmOnline"] == network["ec2Healthy"] == 2, "live SSH and network")
for row in timeline:
    check(row["events"][-1]["status"] == "DELETE_COMPLETE", "root teardown")
    if row is timeline[5]:
        check(not row["nested"] and "ROLLBACK_COMPLETE" in [e["status"] for e in row["events"]], "rollback")
    elif row["stack"] in ("test", "target"):
        check(row["nested"] == dict.fromkeys(native["nested"], "DELETE_COMPLETE"), "nested teardown")
remaining = cleanup["remaining"]
check(cleanup["stacksDeleted"] == 19 and
      {"instances", "volumesInRegion", "natGateways", "elasticIPs", "vpcs", "roles", "profiles", "pipelines",
       "repositories", "buckets", "functions", "buildProjects", "logGroups"} <= remaining.keys() and
      all(n == 0 for n in remaining.values()), "AWS inventory")
print(f"PASS CodePipeline {rev[:12]}, 3/3 stages, 10/10 live checks, 19 stacks deleted")

app = runs[46592394999]
check(app["head_sha"] == "345d2cd8fbd83eb2c205e8ff9924413795591201" and len(app["jobs"]) == 6, "application CI")
check(load("sonar/project_status.json")["projectStatus"]["status"] == "OK", "SonarQube gate")
measures = {m["metric"]: int(m["value"]) for m in load("sonar/component.json")["component"]["measures"]}
check(measures == {"bugs": 13, "code_smells": 10, "vulnerabilities": 1, "ncloc": 17317}, "SonarQube measures")
print("PASS 6 CI jobs and SonarQube snapshot.")

summary = load("app-ci.json")
check(summary["source"] == app["html_url"] and summary["commit"] == app["head_sha"], "CI source")
tests = summary["jest"]
check(tests["passed"] == 1446 and tests["skipped"] == 22 and
      tests["passed"] + tests["skipped"] == tests["total"], "Jest totals")
check(summary["compose_report_id_match"], "different report after restart")
check([s["durationMs"] for s in summary["smoke"]] == [175, 115, 127] and
      all(s["status"] == "passed" for s in summary["smoke"]), "smoke checks")
check(summary["argo"]["sync"] == "Synced" and summary["argo"]["health"] == "Healthy" and
      summary["postgres"]["status"] == "Bound", "Argo CD / PostgreSQL")
print("PASS Jest totals, Compose restart, K3s, PVC and Argo CD summary")

trivy = load("trivy-summary.json")
check(trivy["filter"] == "vuln, CRITICAL, ignore-unfixed" and
      set(trivy["images"]) == {"backend", "frontend", "model"} and
      all(x["results"] > 0 and x["listed_vulnerabilities"] == 0 for x in trivy["images"].values()),
      "runtime scan summary")
positive = load("model/accepted/metrics.json")
negative = load("model/rejected/metrics.json")
check(positive["dataset_sha256"] == negative["dataset_sha256"], "model datasets")
check(positive["threshold"] == negative["threshold"] == 0.70, "model thresholds")
check(positive["passed"] and positive["f1_macro"] == 1 and not negative["passed"] and
      negative["f1_macro"] < negative["threshold"] and "model_version" not in negative, "model decisions")
check(all(s["modelVersion"] == positive["model_version"] for s in summary["smoke"]), "deployed model")
print("PASS three filtered Trivy reports and model gate decisions")
