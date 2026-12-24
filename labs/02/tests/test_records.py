"""Reject contradictory evidence without changing any submitted file."""

from copy import deepcopy
from pathlib import Path
import runpy
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
evidence = runpy.run_path(str(SCRIPTS / "verify_native_evidence.py"))
network = runpy.run_path(str(SCRIPTS / "verify-pipeline.py"))["NETWORK"]
CHECKS = ["PASS " + name for name in network]


class SydneyEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = evidence["load_records"]()

    def setUp(self):
        self.data = deepcopy(self.original)

    def reject(self, fragment):
        with self.assertRaisesRegex(ValueError, fragment):
            evidence["validate"](self.data, CHECKS)

    def test_original_records(self):
        self.assertIn("7+12 stacks", evidence["validate"](self.data, CHECKS))

    def test_different_second_commit(self):
        self.data["attempt-2"]["revision"] = "0" * 40
        self.reject("revision")

    def test_different_region(self):
        self.data["attempt-3"]["region"] = "us-east-1"
        self.reject("region")

    def test_source_before_retry(self):
        self.data["before-retry"]["revision"] = "0" * 40
        self.reject("retry")

    def test_changed_archive_in_both_snapshots(self):
        for name in ("before-retry", "attempt-3"):
            self.data[name]["buildArtifact"]["sha256"] = "f" * 64
        self.reject("BuildOutput")

    def test_bad_role(self):
        self.data["role-failure"]["action"] = "iam:GetRole"
        self.reject("Deploy failure")

    def test_missing_error_history(self):
        self.data["errors"].clear()
        self.reject("failure history")

    def test_create_failed(self):
        self.data["timeline"][-1]["events"][1]["status"] = "CREATE_FAILED"
        self.reject("lifecycle")

    def test_incomplete_inventory(self):
        del self.data["cleanup"]["remaining"]["securityGroups"]
        self.reject("inventory")

    def test_time_after_teardown_started(self):
        self.data["network"]["checkedAt"] = "2026-12-24T12:56:00Z"
        self.reject("teardown order")

    def test_wrong_provider(self):
        self.data["attempt-2"]["actions"][1]["provider"] = "Other"
        self.reject("provider")

    def test_missing_nested_stack(self):
        del self.data["timeline"][2]["nested"]["Network"]
        self.reject("nested")

    def test_rollback_order(self):
        self.data["timeline"][5]["events"][4]["time"] = "2026-12-24T12:46:40Z"
        self.reject("retry order")

    def test_incorrect_terminal_build_phase(self):
        self.data["attempt-1"]["build"]["phases"][6]["status"] = "SUCCEEDED"
        self.reject("phases")

    def test_wrong_time_zone(self):
        self.data["attempt-3"]["log"][0]["time"] = "2026-12-24T12:36:51+07:00"
        self.reject("outside BuildAndTest")

    def test_missing_ssh_login(self):
        self.data["network"]["checks"].pop()
        self.reject("SSH")


if __name__ == "__main__":
    unittest.main()
