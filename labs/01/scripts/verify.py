"""Verify real AWS resources created by either implementation."""

import argparse
import ipaddress
import json
import os
import re
import subprocess
from pathlib import Path


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--operator-cidr", required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--terraform-outputs", type=Path)
    source.add_argument("--stack")
    args = parser.parse_args()
    cidr = ipaddress.ip_network(args.operator_cidr)
    require(cidr.version == 4 and cidr.prefixlen == 32, "Expected an operator IPv4 /32")

    def aws(*command):
        result = subprocess.run(
            ["aws", *command, "--region", args.region, "--output", "json", "--no-cli-pager"],
            capture_output=True, text=True,
        )
        if result.returncode:
            raise SystemExit(result.stderr.strip() or f"AWS CLI failed during {command[0]} {command[1]}")
        return json.loads(result.stdout)

    if args.terraform_outputs:
        entries = json.loads(args.terraform_outputs.read_text(encoding="utf-8-sig"))
        outputs = {key: entry["value"] for key, entry in entries.items()}
    else:
        stack = aws("cloudformation", "describe-stacks", "--stack-name", args.stack)["Stacks"][0]
        outputs = {
            re.sub(r"(?<!^)(?=[A-Z])", "_", item["OutputKey"]).lower(): item["OutputValue"]
            for item in stack["Outputs"]
        }

    vpc_id = outputs["vpc_id"]
    public_subnet = outputs["public_subnet_id"]
    private_subnet = outputs["private_subnet_id"]
    public_group = outputs["public_security_group_id"]
    private_group = outputs["private_security_group_id"]

    vpc = aws("ec2", "describe-vpcs", "--vpc-ids", vpc_id)["Vpcs"][0]
    require(vpc["State"] == "available" and vpc["CidrBlock"] == "10.54.0.0/16", "VPC is incorrect")
    subnets = aws("ec2", "describe-subnets", "--subnet-ids", public_subnet, private_subnet)["Subnets"]
    require(all(s["VpcId"] == vpc_id and not s["MapPublicIpOnLaunch"] for s in subnets), "Incorrect subnet policy")
    require(
        {s["SubnetId"]: s["CidrBlock"] for s in subnets} == {
            public_subnet: "10.54.1.0/24", private_subnet: "10.54.2.0/24",
        },
        "Incorrect subnet CIDRs",
    )
    print("PASS VPC and public/private subnets")

    igw = aws("ec2", "describe-internet-gateways", "--internet-gateway-ids", outputs["internet_gateway_id"])["InternetGateways"][0]
    require(any(a["VpcId"] == vpc_id and a["State"] == "available" for a in igw["Attachments"]), "Internet gateway is not attached")
    nat = aws("ec2", "describe-nat-gateways", "--nat-gateway-ids", outputs["nat_gateway_id"])["NatGateways"][0]
    require(nat["State"] == "available" and nat["SubnetId"] == public_subnet, "NAT gateway is not available in the public subnet")
    nat_ip = nat["NatGatewayAddresses"][0]["PublicIp"]
    print("PASS attached internet gateway and public NAT with an Elastic IP")

    for scope, subnet, route_field, target in [
        ("public", public_subnet, "GatewayId", outputs["internet_gateway_id"]),
        ("private", private_subnet, "NatGatewayId", outputs["nat_gateway_id"]),
    ]:
        rt = aws("ec2", "describe-route-tables", "--route-table-ids", outputs[f"{scope}_route_table_id"])["RouteTables"][0]
        require(any(item.get("SubnetId") == subnet for item in rt["Associations"]), f"{scope} route table is not associated")
        routes = [route for route in rt["Routes"] if route.get("DestinationCidrBlock") == "0.0.0.0/0"]
        require(len(routes) == 1 and routes[0]["State"] == "active" and routes[0].get(route_field) == target, f"Invalid {scope} default route")
    print("PASS public route through IGW and private route through NAT")

    groups = aws("ec2", "describe-security-groups", "--group-ids", outputs["default_security_group_id"], public_group, private_group)["SecurityGroups"]
    require(all(group["VpcId"] == vpc_id for group in groups), "Unexpected security group VPC")
    by_id = {group["GroupId"]: group for group in groups}
    default = by_id[outputs["default_security_group_id"]]
    require(default["GroupName"] == "default" and not (default["IpPermissions"] or default["IpPermissionsEgress"]), "The VPC default group must have no ingress or egress")

    def check_ssh(group_id, cidrs, sources):
        ingress = by_id[group_id]["IpPermissions"]
        require(len(ingress) == 1, "Expected exactly one ingress permission per instance")
        rule = ingress[0]
        require((rule["IpProtocol"], rule["FromPort"], rule["ToPort"]) == ("tcp", 22, 22), "Unexpected ingress protocol or port")
        require({item["CidrIp"] for item in rule["IpRanges"]} == cidrs, "Unexpected SSH CIDR")
        require({item["GroupId"] for item in rule["UserIdGroupPairs"]} == sources, "Unexpected SSH source group")
        require(not (rule.get("Ipv6Ranges") or rule.get("PrefixListIds")), "Unexpected other SSH sources")

    check_ssh(public_group, {str(cidr)}, set())
    check_ssh(private_group, set(), {public_group})
    print("PASS default group locked down and SSH sources restricted")

    ids = [outputs["public_instance_id"], outputs["private_instance_id"]]
    reservations = aws("ec2", "describe-instances", "--instance-ids", *ids)["Reservations"]
    instances = {item["InstanceId"]: item for res in reservations for item in res["Instances"]}
    public, private = [instances[id_] for id_ in ids]
    for instance, subnet, group in [(public, public_subnet, public_group), (private, private_subnet, private_group)]:
        require(instance["State"]["Name"] == "running" and instance["SubnetId"] == subnet, "EC2 is not running in its expected subnet")
        require({entry["GroupId"] for entry in instance["SecurityGroups"]} == {group}, "Unexpected EC2 security group")
        require(instance["MetadataOptions"]["HttpTokens"] == "required", "Expected IMDSv2")
    require(public.get("PublicIpAddress") and not private.get("PublicIpAddress"), "Expected only the public instance to have a public IPv4")
    print("PASS EC2 placement, public/private IPv4 and IMDSv2")

    private_ip = str(ipaddress.IPv4Address(private["PrivateIpAddress"]))

    def run_ssm(instance, command):
        result = aws(
            "ssm", "send-command", "--instance-ids", instance, "--document-name", "AWS-RunShellScript",
            "--parameters", json.dumps({"commands": [command], "executionTimeout": ["20"]}),
        )
        invocation = ["--instance-id", instance, "--command-id", result["Command"]["CommandId"]]
        subprocess.run(["aws", "ssm", "wait", "command-executed", *invocation, "--region", args.region, "--no-cli-pager"], check=False)
        reply = aws("ssm", "get-command-invocation", *invocation)
        if reply["Status"] != "Success":
            raise SystemExit(f"SSM {reply['Status']}: {reply['StandardErrorContent'][:380]}")
        return reply["StandardOutputContent"].strip()

    ssh_command = f"timeout 10 python3 -c 'import socket; s=socket.create_connection((\"{private_ip}\", 22), 8); print(s.recv(128).decode().strip())'"
    require(run_ssm(ids[0], ssh_command).startswith("SSH-2.0-"), "Private SSH is not reachable from public EC2")
    print("PASS public instance reached the private SSH service")
    check_public_ip = "curl -fsS --max-time 10 https://checkip.amazonaws.com"
    require(run_ssm(ids[0], check_public_ip) == public["PublicIpAddress"], "Public instance egress did not use its public IPv4")
    print("PASS public HTTPS egress observed through its own IPv4")
    require(run_ssm(ids[1], check_public_ip) == nat_ip, "Private instance did not egress via the NAT Elastic IP")
    print("PASS private HTTPS egress observed through NAT")

    if os.getenv("LAB_OPERATOR_INSTANCE"):
        client = os.environ["LAB_OPERATOR_INSTANCE"]
        group = os.environ["LAB_OPERATOR_GROUP"]
        probe = aws("ec2", "describe-instances", "--instance-ids", client)["Reservations"][0]["Instances"][0]
        require(probe["VpcId"] != vpc_id and probe["PublicIpAddress"] == str(cidr.network_address),
                "Expected an external client matching the single allowed source IP")
        require([g["GroupId"] for g in probe["SecurityGroups"]] == [group], "Incorrect client security group")
        public_ip = str(ipaddress.IPv4Address(public["PublicIpAddress"]))
        trust = []
        for instance, addr in zip(ids, [public_ip, private_ip]):
            key = run_ssm(instance, "cat /etc/ssh/ssh_host_ed25519_key.pub").split()
            require(key[0] == "ssh-ed25519" and re.fullmatch(r"[A-Za-z0-9+/]+=*", key[1]), "Bad host key")
            trust.append(f"{addr} {key[0]} {key[1]}")
        # Permit this one destination on the disposable client's group only.
        rules = aws("ec2", "authorize-security-group-egress", "--group-id", group,
                    "--ip-permissions", json.dumps([{"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22,
                                                     "IpRanges": [{"CidrIp": public_ip + "/32"}]}]))
        try:
            setup = f"""set -eu
umask 077
cat > /run/nt548_hosts <<'KEYS'
{trust[0]}
{trust[1]}
KEYS
cat > /run/nt548_config <<'CONF'
Host public
    HostName {public_ip}
Host private
    HostName {private_ip}
    ProxyJump public
Host *
    User ec2-user
    UserKnownHostsFile /run/nt548_hosts
    IdentityFile /run/nt548_key
    BatchMode yes
    IdentitiesOnly yes
    StrictHostKeyChecking yes
    ConnectTimeout 8
CONF
"""
            for host in ("public", "private"):
                user = run_ssm(client, setup + f"ssh -F /run/nt548_config {host} whoami")
                require(user == "ec2-user", f"SSH login to {host} failed")
                print(f"PASS authenticated SSH login to {host}" + (" through public" if host == "private" else " from operator"))
        finally:
            subprocess.run(["aws", "ec2", "revoke-security-group-egress", "--group-id", group,
                            "--security-group-rule-ids", rules["SecurityGroupRules"][0]["SecurityGroupRuleId"],
                            "--region", args.region], stdout=subprocess.DEVNULL, check=True)


if __name__ == "__main__":
    main()
