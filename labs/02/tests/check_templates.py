"""Inspect the CloudFormation and CodeBuild contracts offline. PyYAML comes with cfn-lint."""

import json
from pathlib import Path
import unittest

import yaml

FOLDER = Path(__file__).resolve().parents[1] / "codepipeline"


class TemplateLoader(yaml.SafeLoader):
    pass


def intrinsic(loader, name, node):
    if isinstance(node, yaml.ScalarNode):
        return {name: loader.construct_scalar(node)}
    return {name: loader.construct_sequence(node)}


TemplateLoader.add_multi_constructor("!", intrinsic)


def template(name):
    return yaml.load((FOLDER / name).read_text(encoding="utf-8"), Loader=TemplateLoader)


BASE = template("personal.yml")
PIPE = template("pipeline.yml")
SPEC = template("buildspec.yml")
RES = BASE["Resources"]
INFRA = "../../01/cloudformation/"
ROOT = template(INFRA + "template.yml")
NET, SECURITY, COMPUTE = (template(f"{INFRA}modules/{name}.yml")["Resources"]
                         for name in ("network", "security", "compute"))


class Contracts(unittest.TestCase):
    def test_default_routes_and_gateway_placement(self):
        self.assertEqual(NET["NatGateway"]["Properties"], {
            "AllocationId": {"GetAtt": "NatAddress.AllocationId"}, "SubnetId": {"Ref": "PublicSubnet"}})
        self.assertEqual(NET["AttachInternetGateway"]["Properties"],
                         {"InternetGatewayId": {"Ref": "InternetGateway"}, "VpcId": {"Ref": "Vpc"}})
        for side, key, gateway in (("Public", "GatewayId", "InternetGateway"),
                                   ("Private", "NatGatewayId", "NatGateway")):
            self.assertEqual(NET[side + "Default"]["Properties"], {
                "RouteTableId": {"Ref": side + "Table"}, "DestinationCidrBlock": "0.0.0.0/0",
                key: {"Ref": gateway}})
            self.assertEqual(NET[side + "Association"]["Properties"], {
                "RouteTableId": {"Ref": side + "Table"}, "SubnetId": {"Ref": side + "Subnet"}})

    def test_ssh_sources_and_default_group(self):
        for params in (PIPE["Parameters"], ROOT["Parameters"]):
            self.assertRegex("192.0.2.1/32", params["OperatorCidr"]["AllowedPattern"])
            self.assertNotRegex("0.0.0.0/0", params["OperatorCidr"]["AllowedPattern"])
        for name, key, source in (("PublicGroup", "CidrIp", "OperatorCidr"),
                                  ("PrivateGroup", "SourceSecurityGroupId", "PublicGroup")):
            group = SECURITY[name]["Properties"]
            rule, = group["SecurityGroupIngress"]
            self.assertEqual({k: v for k, v in rule.items() if k != "Description"},
                             {"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22, key: {"Ref": source}})
        policy = SECURITY["DefaultGroupPolicy"]["Properties"]
        self.assertEqual(policy["GroupId"], {"Ref": "DefaultGroupId"})
        self.assertEqual(policy["ServiceToken"], {"GetAtt": "RestrictDefaultGroup.Arn"})

    def test_nested_compute_and_instance_isolation(self):
        nested = ROOT["Resources"]
        self.assertEqual(set(nested), {"Network", "Security", "Compute"})
        params = nested["Compute"]["Properties"]["Parameters"]
        config = COMPUTE["Ec2Settings"]["Properties"]["LaunchTemplateData"]
        self.assertEqual(config["MetadataOptions"]["HttpTokens"], "required")
        self.assertEqual(config["IamInstanceProfile"]["Name"], {"Ref": "InstanceProfile"})
        for side in ("Public", "Private"):
            subnet, group = side + "SubnetId", side + "SecurityGroupId"
            self.assertEqual(params[subnet], {"GetAtt": "Network.Outputs." + subnet})
            self.assertEqual(params[group], {"GetAtt": "Security.Outputs." + group})
            ec2 = COMPUTE["Instance" + side]["Properties"]
            self.assertEqual(ec2["LaunchTemplate"]["LaunchTemplateId"], {"Ref": "Ec2Settings"})
            interface, = ec2["NetworkInterfaces"]
            self.assertEqual(interface["SubnetId"], {"Ref": subnet})
            self.assertEqual(interface["GroupSet"], [{"Ref": group}])
            self.assertIs(interface["AssociatePublicIpAddress"], side == "Public")

    def test_inventory_count_matches_template_structure(self):
        per_run = sum(map(len, (ROOT["Resources"], NET, SECURITY, COMPUTE)))
        evidence = FOLDER.parent / "evidence/native"
        timeline = json.loads((evidence / "timeline.json").read_text(encoding="utf-8"))
        cleanup = json.loads((evidence / "cleanup.json").read_text(encoding="utf-8"))
        failure = json.loads((evidence / "role-failure.json").read_text(encoding="utf-8"))
        self.assertIn(failure["logicalResource"], ROOT["Resources"])
        # A failed Network logical resource counts once, not as a created child stack.
        full = sum(bool(stack["nested"]) for stack in timeline)
        estimate = len(BASE["Resources"]) + len(PIPE["Resources"]) + full * per_run + 1
        self.assertEqual(estimate, cleanup["resourcesDeleted"])

    def test_parameters_and_roles(self):
        self.assertEqual(set(BASE["Outputs"]) | {"OperatorPublicKey", "OperatorCidr", "RepositoryBranch"},
                         set(PIPE["Parameters"]))
        expected = {"PipelineRole": "codepipeline", "BuildRole": "codebuild", "DeployRole": "cloudformation",
                    "DefaultGroupRole": "lambda", "InstanceRole": "ec2"}
        for name, service in expected.items():
            trust = RES[name]["Properties"]["AssumeRolePolicyDocument"]["Statement"]
            self.assertEqual(len(trust), 1)
            self.assertEqual(trust[0]["Principal"], {"Service": service + ".amazonaws.com"})
            self.assertEqual(trust[0]["Action"], "sts:AssumeRole")
        self.assertEqual(RES["Profile"]["Properties"]["Roles"], [{"Ref": "InstanceRole"}])

    def test_pass_role_is_scoped(self):
        actual = []
        for resource in RES.values():
            p = resource["Properties"]
            policies = p.get("Policies", []) + ([p] if "PolicyDocument" in p else [])
            for policy in policies:
                for stmt in policy["PolicyDocument"]["Statement"]:
                    actions = stmt["Action"]
                    if "iam:PassRole" in actions:
                        self.assertEqual(stmt["Effect"], "Allow")
                        self.assertEqual(set(stmt["Resource"]), {"GetAtt"})
                        actual.append((stmt["Resource"]["GetAtt"],
                                       stmt["Condition"]["StringEquals"]["iam:PassedToService"]))
        self.assertCountEqual(actual, [("DeployRole.Arn", "cloudformation.amazonaws.com")] * 2 +
                              [("InstanceRole.Arn", "ec2.amazonaws.com"), ("DefaultGroupRole.Arn", "lambda.amazonaws.com")])
        self.assertEqual(RES["DeployNested"]["Properties"]["Roles"], [{"Ref": "DeployRole"}])

    def test_stage_chain(self):
        p = PIPE["Resources"]["Pipeline"]["Properties"]
        self.assertEqual(p["PipelineType"], "V1")
        self.assertEqual(p["RoleArn"], {"Ref": "PipelineRoleArn"})
        self.assertEqual(PIPE["Parameters"]["RepositoryBranch"]["Default"], "nt548/8d-devops")
        self.assertEqual([s["Name"] for s in p["Stages"]], ["Source", "BuildAndTest", "Deploy"])
        self.assertTrue(all(len(s["Actions"]) == 1 for s in p["Stages"]))
        source, build, deploy = actions = [s["Actions"][0] for s in p["Stages"]]
        self.assertEqual([a["ActionTypeId"]["Provider"] for a in actions],
                         ["CodeCommit", "CodeBuild", "CloudFormation"])
        self.assertEqual(source["Configuration"]["PollForSourceChanges"], "true")
        for left, right, name in [(source, build, "SourceOutput"), (build, deploy, "BuildOutput")]:
            self.assertEqual(left["OutputArtifacts"], [{"Name": name}])
            self.assertEqual(right["InputArtifacts"], left["OutputArtifacts"])
        conf = deploy["Configuration"]
        self.assertEqual(conf["ActionMode"], "CREATE_UPDATE")
        self.assertEqual(conf["RoleArn"], {"Ref": "DeployRoleArn"})
        self.assertEqual(conf["StackName"], {"Ref": "TargetStackName"})
        self.assertEqual(SPEC["artifacts"]["files"], ["packaged.yml", "parameters.json"])
        self.assertEqual([conf["TemplatePath"], conf["TemplateConfiguration"]],
                         ["BuildOutput::" + f for f in SPEC["artifacts"]["files"]])

    def test_private_storage_and_build(self):
        bucket = RES["Artifacts"]["Properties"]
        self.assertEqual(bucket["PublicAccessBlockConfiguration"], {
            "BlockPublicAcls": True, "BlockPublicPolicy": True,
            "IgnorePublicAcls": True, "RestrictPublicBuckets": True,
        })
        self.assertEqual(bucket["BucketEncryption"]["ServerSideEncryptionConfiguration"][0]
                         ["ServerSideEncryptionByDefault"]["SSEAlgorithm"], "AES256")
        project = PIPE["Resources"]["Build"]["Properties"]
        self.assertEqual(project["ServiceRole"], {"Ref": "BuildRoleArn"})
        self.assertEqual(project["Source"]["BuildSpec"], "labs/02/codepipeline/buildspec.yml")
        self.assertEqual(project["Source"]["Type"], project["Artifacts"]["Type"])
        self.assertEqual(project["Source"]["Type"], "CODEPIPELINE")
        phases = SPEC["phases"]
        self.assertIn("taskcat==0.9.58", phases["install"]["commands"][0])
        self.assertIn("cfn-lint -t", phases["pre_build"]["commands"][0])
        self.assertIn("taskcat test run --no-delete", phases["build"]["commands"][0])


if __name__ == "__main__":
    unittest.main()
