"""Check the submitted historical evidence locally. No network or cloud credentials."""
import importlib.util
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

# Validate the Sydney records separately from the Academy run.
native_spec = importlib.util.spec_from_file_location(
    "native_evidence", E.parent / "scripts/verify_native_evidence.py")
native = importlib.util.module_from_spec(native_spec)
native_spec.loader.exec_module(native)
try:
    print("PASS", native.validate(native.load_records(), checks))
except (KeyError, TypeError, ValueError, OSError, IndexError) as error:
    raise SystemExit(f"FAIL native evidence: {error}") from error

app = runs[46592394999]
check(app["head_sha"] == "345d2cd8fbd83eb2c205e8ff9924413795591201" and len(app["jobs"]) == 6, "application CI")
check(load("sonar/project_status.json")["projectStatus"]["status"] == "OK", "SonarQube gate")
measures = {m["metric"]: int(m["value"]) for m in load("sonar/component.json")["component"]["measures"]}
check(measures == {"bugs": 13, "code_smells": 10, "vulnerabilities": 1, "ncloc": 17317}, "SonarQube measures")
# The three limits start-sonar.sh gives the nt548-baseline gate.
BASELINE = {"bugs": "13", "vulnerabilities": "1", "code_smells": "10"}
# The local violation test ran with three extra conditions for new code.
EXTRA = {"violation-gate": {"new_coverage", "new_duplicated_lines_density", "new_violations"}}
for name, status, smells, failing in (("baseline-gate", "OK", "10", set()),
                                      ("violation-gate", "ERROR", "11", {"code_smells", "new_violations"})):
    gate = load(f"sonar/{name}.json")["projectStatus"]
    conditions = {c["metricKey"]: c for c in gate["conditions"]}
    check(set(conditions) == set(BASELINE) | EXTRA.get(name, set()), f"SonarQube {name} conditions")
    for metric, limit in BASELINE.items():
        c = conditions[metric]
        check(c["comparator"] == "GT" and c["errorThreshold"] == limit, f"SonarQube {name} {metric} limit")
    check({m for m, c in conditions.items() if c["status"] == "ERROR"} == failing, f"SonarQube {name} failing conditions")
    check(gate["status"] == status and conditions["code_smells"]["actualValue"] == smells, f"SonarQube {name}")
print("PASS 6 CI jobs and SonarQube snapshots.")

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
