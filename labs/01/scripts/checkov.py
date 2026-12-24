"""Check the lab Terraform with Checkov. Every skipped policy needs a reason here."""

from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
SKIPS = {
    "CKV_AWS_126": "Detailed monitoring costs extra. The lab network lives for a few minutes.",
    "CKV_AWS_135": "t3 instances are EBS optimized by default.",
    "CKV_AWS_394": "The lab uses the first available zone of the chosen region.",
    "CKV2_AWS_5": "False positive: the groups are attached to the instances in another module.",
    "CKV2_AWS_11": "Flow logs need a log group and an IAM role, which this short-lived lab leaves out.",
    "CKV2_AWS_12": "False positive: the security module empties the default group. modules.tftest.hcl checks it.",
}


def main():
    command = [
        "docker", "run", "--rm", "-v", f"{ROOT / 'terraform'}:/infra:ro",
        "bridgecrew/checkov:3.2.495", "--framework", "terraform", "-d", "/infra",
        "--skip-check", ",".join(SKIPS), "--compact", "--quiet",
        "--download-external-modules", "false",
    ]
    for policy, reason in SKIPS.items():
        print(f"Skipped {policy}: {reason}")
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
