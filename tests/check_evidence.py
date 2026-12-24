"""Check the submitted historical evidence locally. No network or cloud credentials."""
import json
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
print(f"PASS alternative pipeline only, revision {revision[:10]}, package {digest[:12]}")
app = runs[46592394999]
check(app["head_sha"] == "345d2cd8fbd83eb2c205e8ff9924413795591201" and len(app["jobs"]) == 6, "application CI")
check(load("sonar/project_status.json")["projectStatus"]["status"] == "OK", "SonarQube gate")
measures = {m["metric"]: int(m["value"]) for m in load("sonar/component.json")["component"]["measures"]}
check(measures == {"bugs": 13, "code_smells": 10, "vulnerabilities": 1, "ncloc": 17317}, "SonarQube measures")
print("PASS 6 CI jobs and SonarQube snapshot. CodeBuild/CodePipeline execution remains unverified.")
