"""Mirror the CloudFormation lab files to an authorized CodeCommit repository."""

import argparse
import base64
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--branch", default="nt548/8d-devops")
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]

    def call(*command, check=True):
        return subprocess.run(
            ["aws", "codecommit", *command, "--region", args.region, "--no-cli-pager", "--cli-binary-format", "base64", "--output", "json"],
            check=check, capture_output=True, text=True,
        )

    paths = [
        root / "labs/01/cloudformation/template.yml",
        *(root / "labs/01/cloudformation/modules" / f"{name}.yml"
          for name in ("compute", "network", "security")),
        root / "labs/02/codepipeline/buildspec.yml",
        root / "labs/02/codepipeline/taskcat-config.py",
    ]
    branch = call("get-branch", "--repository-name", args.repo, "--branch-name", args.branch, check=False)
    payload = {
        "repositoryName": args.repo,
        "branchName": args.branch,
        "commitMessage": "Update NT548 CloudFormation source and build specification",
        "putFiles": [
            {
                "filePath": path.relative_to(root).as_posix(),
                "fileContent": base64.b64encode(path.read_bytes()).decode("ascii"),
                "fileMode": "NORMAL",
            }
            for path in paths
        ],
    }
    if branch.returncode == 0:
        payload["parentCommitId"] = json.loads(branch.stdout)["branch"]["commitId"]
    elif "BranchDoesNotExistException" not in branch.stderr:
        raise SystemExit(branch.stderr.strip())

    with TemporaryDirectory() as tmp:
        request = Path(tmp) / "commit.json"
        request.write_text(json.dumps(payload), encoding="utf-8")
        push = call("create-commit", "--cli-input-json", f"file://{request.as_posix()}", check=False)
        if push.returncode:
            if "NoChangeException" in push.stderr or "SameFileContentException" in push.stderr:
                print("CodeCommit source already matches.")
                return
            raise SystemExit(push.stderr.strip())
        print(json.loads(push.stdout)["commitId"])


if __name__ == "__main__":
    main()
