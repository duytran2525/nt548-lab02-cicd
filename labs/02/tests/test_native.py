"""Offline checks for the personal CodePipeline evidence collector."""

from pathlib import Path
import runpy
import unittest

verify = runpy.run_path(str(Path(__file__).resolve().parents[1] / "codepipeline/verify-native.py"))["verify"]
BASE = "nt548-g4-1234abcd"
SHA = "a" * 40


class NativeEvidence(unittest.TestCase):
    def setUp(self):
        def action(stage, name, provider, **config):
            return {"pipelineExecutionId": "run", "stageName": stage, "actionName": name,
                    "status": "Succeeded", "input": {"actionTypeId": {"provider": provider},
                                                     "configuration": config}}

        src = action("Source", "CodeCommit", "CodeCommit", RepositoryName=BASE + "-source",
                     BranchName="nt548/8d-devops")
        build = action("BuildAndTest", "CfnLintAndTaskcat", "CodeBuild")
        build["output"] = {"executionResult": {"externalExecutionId": "build-id"}}
        deploy = action("Deploy", "DeployCloudFormation", "CloudFormation", StackName=BASE + "-app",
                        TemplatePath="BuildOutput::packaged.yml",
                        TemplateConfiguration="BuildOutput::parameters.json")
        deploy["startTime"] = "2026-01-01T01:30:00Z"
        self.actions = [deploy, build, src]
        self.build = {"projectName": BASE + "-pipe-build", "id": "build-id", "buildStatus": "SUCCEEDED",
                      "resolvedSourceVersion": SHA, "startTime": "2026-01-01T01:00:00Z",
                      "logs": {"groupName": "private", "streamName": "private"}}
        self.test_stack = {"StackName": BASE + "-pipe-test", "StackStatus": "DELETE_COMPLETE",
                           "CreationTime": "2026-01-01T01:10:00Z", "DeletionTime": "2026-01-01T01:20:00Z"}
        self.events = [{"message": m} for m in ("private", "PASS cfn-lint\n", "PASS Taskcat\n")]
        self.responses = {
            "get-pipeline-execution": {"pipelineExecution": {"pipelineExecutionId": "run",
                "status": "Succeeded", "artifactRevisions": [{"name": "SourceOutput", "revisionId": SHA}]}},
            "list-action-executions": {"actionExecutionDetails": self.actions},
            "batch-get-builds": {"builds": [self.build]},
            "get-log-events": {"events": self.events},
            "list-stacks": {"StackSummaries": [self.test_stack]},
            "describe-stacks": {"Stacks": [{"StackId": "private", "StackStatus": "CREATE_COMPLETE",
                                            "CreationTime": "2026-01-01T01:30:05Z"}]},
            "list-stack-resources": {"StackResourceSummaries": [
                {"LogicalResourceId": name, "ResourceType": "AWS::CloudFormation::Stack",
                 "ResourceStatus": "CREATE_COMPLETE"} for name in ("Network", "Security", "Compute")]},
        }

    def check(self):
        return verify(lambda service, op, *args: self.responses[op], BASE, "pipeline", "run", SHA)

    def test_allowlist(self):
        result = self.check()
        self.assertNotIn("private", str(result))
        self.assertNotIn(BASE, str(result))
        self.assertEqual(result["sourceCommit"], SHA)

    def test_wrong_source(self):
        self.build["resolvedSourceVersion"] = "b" * 40
        self.assertRaises(ValueError, self.check)

    def test_other_execution(self):
        self.actions[0]["pipelineExecutionId"] = "another"
        self.assertRaises(ValueError, self.check)

    def test_command_echo_is_not_a_pass(self):
        self.events[-1]["message"] = 'Running command echo "PASS Taskcat"'
        self.assertRaises(ValueError, self.check)

    def test_incomplete_cleanup(self):
        self.test_stack["StackStatus"] = "DELETE_FAILED"
        self.assertRaises(ValueError, self.check)

    def test_older_stack(self):
        self.test_stack["CreationTime"] = "2025-12-31T01:00:00Z"
        self.assertRaises(ValueError, self.check)

    def test_wrong_artifact(self):
        self.actions[0]["input"]["configuration"]["TemplatePath"] = "SourceOutput::template.yml"
        self.assertRaises(ValueError, self.check)


if __name__ == "__main__":
    unittest.main()
