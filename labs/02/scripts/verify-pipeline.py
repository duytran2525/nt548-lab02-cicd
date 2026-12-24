"""Check a downloaded nt548-cfn-evidence.txt locally, without access to AWS."""
import argparse
import re
from pathlib import Path

NETWORK = (
    "VPC and public/private subnets",
    "attached internet gateway and public NAT with an Elastic IP",
    "public route through IGW and private route through NAT",
    "default group locked down and SSH sources restricted",
    "EC2 placement, public/private IPv4 and IMDSv2",
    "public instance reached the private SSH service",
    "public HTTPS egress observed through its own IPv4",
    "private HTTPS egress observed through NAT",
    "authenticated SSH login to public from operator",
    "authenticated SSH login to private through public",
)


def check(lines):
    """Require a complete, ordered run and a matching package digest."""
    pending = iter(lines)

    def expect(pattern):
        line = next(pending, "")
        match = re.fullmatch(pattern, line)
        if not match:
            raise ValueError(f"Missing or out of order: {pattern}")
        return match

    git_sha = expect(r"GitHub ([0-9a-f]{40})")[1]
    revision = expect(r"CodeCommit nt548/8d-devops ([0-9a-f]{40})")[1]
    expect("PASS six files retrieved and matched byte for byte")
    expect("PASS cfn-lint root template and three nested stacks")
    expect("PASS removed temporary CodeCommit repository")
    digest = expect(r"Build SHA256 ([0-9a-f]{64})")[1]
    nonce = expect(r"Taskcat stack nt548-cfn-([0-9a-f]{16}) in us-east-1")[1]
    expect("PASS Taskcat CREATE_COMPLETE")
    deleted = "PASS deleted CloudFormation root and child stacks "
    expect(deleted + "nt548-cfn-" + nonce)
    if expect(r"Deploy SHA256 ([0-9a-f]{64})")[1] != digest:
        raise ValueError("Deployed package differs from the tested package")
    expect(f"Deploy stack nt548-cfn-deploy-{nonce} in us-east-1")
    expect("PASS independent CloudFormation deployment CREATE_COMPLETE")
    for test in NETWORK:
        expect("PASS " + re.escape(test))
    expect(deleted + "nt548-cfn-deploy-" + nonce)
    expect("PASS removed temporary S3 bucket")
    expect("PASS removed temporary SSH client and its security group")
    if any(pending):
        raise ValueError("Unexpected data after cleanup")
    return git_sha, revision, digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    try:
        github, source, package = check(args.evidence.read_text(encoding="utf-8-sig").splitlines())
    except (OSError, ValueError) as error:
        raise SystemExit(f"FAIL {error}") from error
    print(f"GitHub {github}\nCodeCommit {source}\nSHA256 {package}")
    print(f"PASS evidence matches both stages, {len(NETWORK)} network checks and cleanup")
