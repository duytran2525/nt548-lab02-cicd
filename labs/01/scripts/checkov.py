"""Enforce the relevant SSH, IMDSv2, and EBS checks on the lab Terraform."""

from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
CHECKS = "CKV_AWS_24,CKV_AWS_79,CKV_AWS_8"


def main():
    command = [
        "docker", "run", "--rm", "-v", f"{ROOT / 'terraform'}:/infra:ro",
        "bridgecrew/checkov:3.2.495", "--framework", "terraform", "-d", "/infra",
        "--check", CHECKS, "--download-external-modules", "false",
    ]
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
