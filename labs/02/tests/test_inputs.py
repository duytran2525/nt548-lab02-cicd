"""Exercise the two source preparation scripts without AWS, keys or network calls."""

import base64
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
from subprocess import CompletedProcess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "labs/02/codepipeline"
REGION = "ap-southeast-2"


class SourceInputs(unittest.TestCase):
    def test_publish_only_the_six_inputs(self):
        sent = []

        def fake(command, **kwargs):
            self.assertEqual(command[:2], ["aws", "codecommit"])
            self.assertEqual(command[command.index("--region") + 1], REGION)
            if command[2] == "get-branch":
                return CompletedProcess(command, 1, "", "BranchDoesNotExistException")
            self.assertEqual(command[2], "create-commit")
            path = Path(command[command.index("--cli-input-json") + 1].removeprefix("file://"))
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(payload["branchName"], "nt548/8d-devops")
            self.assertEqual(payload["repositoryName"], "fixture")
            self.assertNotIn("parentCommitId", payload)
            for f in payload["putFiles"]:
                sent.append(f["filePath"])
                self.assertEqual(base64.b64decode(f["fileContent"]), (ROOT / sent[-1]).read_bytes())
            return CompletedProcess(command, 0, json.dumps({"commitId": "a" * 40}), "")

        args = ["publish-source.py", "--repo", "fixture", "--region", REGION]
        with patch("subprocess.run", side_effect=fake), patch.object(sys, "argv", args), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            runpy.run_path(str(SCRIPTS / args[0]), run_name="__main__")
        self.assertEqual(out.getvalue().strip(), "a" * 40)
        self.assertCountEqual(sent, runpy.run_path(str(ROOT / "labs/02/scripts/verify_native_evidence.py"))["SOURCES"])

    def test_taskcat_and_deploy_share_parameters(self):
        env = dict(AWS_DEFAULT_REGION=REGION, LAB_ARTIFACT_BUCKET="fixture",
                   LAB_INSTANCE_PROFILE="profile", LAB_LAMBDA_ROLE_NAME="lambda",
                   LAB_TASKCAT_STACK="nt548-g4-00000000-pipe-test",
                   LAB_OPERATOR_CIDR="192.0.2.1/32", LAB_OPERATOR_PUBLIC_KEY="fixture")
        with TemporaryDirectory() as tmp, patch.dict(os.environ, env, clear=True), \
                patch.object(sys, "argv", ["taskcat-config.py", tmp]):
            runpy.run_path(str(SCRIPTS / "taskcat-config.py"), run_name="__main__")
            config = json.loads((Path(tmp) / ".taskcat.yml").read_text(encoding="utf-8"))
            deploy = json.loads((Path(tmp) / "parameters.json").read_text(encoding="utf-8"))
        test = config["tests"]["network"]
        self.assertEqual(config["project"]["regions"], [REGION])
        self.assertEqual(config["project"]["s3_bucket"], "fixture")
        self.assertEqual(test["stack_name"], env["LAB_TASKCAT_STACK"])
        self.assertEqual(test["template"], "packaged.yml")
        self.assertEqual(test["parameters"], deploy["Parameters"])
        self.assertEqual(test["parameters"], dict(OperatorCidr="192.0.2.1/32", OperatorPublicKey="fixture",
                                                  InstanceProfile="profile", LambdaRoleName="lambda"))


if __name__ == "__main__":
    unittest.main()
