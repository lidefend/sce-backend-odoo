#!/usr/bin/env python3
"""Unit coverage for the formal deployment architecture contract."""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from scripts.verify import deployment_architecture_contract as contract


class DeploymentArchitectureContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[2]
        cls.root = root
        cls.architecture_zh = (root / "docs/ops/deployment_architecture_v1.md").read_text(encoding="utf-8")
        cls.architecture_en = (root / "docs/ops/deployment_architecture_v1.en.md").read_text(encoding="utf-8")
        cls.topology = json.loads((root / "docs/ops/deployment_topology_v1.json").read_text(encoding="utf-8"))
        cls.gaps = json.loads((root / "docs/ops/deployment_gap_matrix_v1.json").read_text(encoding="utf-8"))

    def validate(self, topology=None, gaps=None, architecture_zh=None):
        return contract.validate_payloads(
            self.root,
            architecture_zh if architecture_zh is not None else self.architecture_zh,
            self.architecture_en,
            topology if topology is not None else copy.deepcopy(self.topology),
            gaps if gaps is not None else copy.deepcopy(self.gaps),
        )

    def test_current_payloads_pass(self) -> None:
        result = self.validate()
        self.assertGreater(result["p0_count"], 0)
        self.assertEqual(result["p0_count"] + result["p1_count"] + result["p2_count"], result["gap_count"])

    def test_platform_database_must_be_independent(self) -> None:
        topology = copy.deepcopy(self.topology)
        platform = next(item for item in topology["runtimes"] if item["kind"] == "platform_control")
        platform["database"]["independent"] = False
        with self.assertRaisesRegex(contract.ContractError, "platform control database must be independent"):
            self.validate(topology=topology)

    def test_tenant_filestore_cannot_be_shared(self) -> None:
        topology = copy.deepcopy(self.topology)
        tenant = next(item for item in topology["runtimes"] if item["kind"] == "tenant_template")
        tenant["storage"]["filestore"]["independent"] = False
        with self.assertRaisesRegex(contract.ContractError, "tenant storage filestore must be independent"):
            self.validate(topology=topology)

    def test_industry_runtime_database_is_forbidden(self) -> None:
        topology = copy.deepcopy(self.topology)
        topology["runtimes"].append({"kind": "industry_database"})
        with self.assertRaisesRegex(contract.ContractError, "industry_database runtime is forbidden"):
            self.validate(topology=topology)

    def test_frontend_must_not_bake_database_selection(self) -> None:
        topology = copy.deepcopy(self.topology)
        topology["release_artifacts"]["frontend"]["database_name_in_bundle_allowed"] = True
        with self.assertRaisesRegex(contract.ContractError, "frontend bundle must remain database-neutral"):
            self.validate(topology=topology)

    def test_duplicate_route_alias_is_rejected(self) -> None:
        topology = copy.deepcopy(self.topology)
        duplicate = copy.deepcopy(topology["routes"]["entries"][0])
        duplicate["namespace_id"] = "ns_duplicate"
        topology["routes"]["entries"].append(duplicate)
        with self.assertRaisesRegex(contract.ContractError, "route alias is duplicated"):
            self.validate(topology=topology)

    def test_client_database_hint_must_be_rejected(self) -> None:
        topology = copy.deepcopy(self.topology)
        topology["routes"]["client_database_hint"]["action"] = "interpret"
        with self.assertRaisesRegex(contract.ContractError, "client database hints must be rejected"):
            self.validate(topology=topology)

    def test_database_and_filestore_must_be_paired(self) -> None:
        topology = copy.deepcopy(self.topology)
        topology["backup_model"]["database_and_filestore_paired"] = False
        with self.assertRaisesRegex(contract.ContractError, "database and filestore backups must be paired"):
            self.validate(topology=topology)

    def test_duplicate_gap_id_is_rejected(self) -> None:
        gaps = copy.deepcopy(self.gaps)
        gaps["gaps"].append(copy.deepcopy(gaps["gaps"][0]))
        with self.assertRaisesRegex(contract.ContractError, "gap id is duplicated"):
            self.validate(gaps=gaps)

    def test_p0_must_block_first_release(self) -> None:
        gaps = copy.deepcopy(self.gaps)
        p0 = next(item for item in gaps["gaps"] if item["priority"] == "P0")
        p0["release_gate"] = "later"
        with self.assertRaisesRegex(contract.ContractError, "P0 must block first_production_release"):
            self.validate(gaps=gaps)

    def test_gap_invariant_must_exist(self) -> None:
        gaps = copy.deepcopy(self.gaps)
        gaps["gaps"][0]["target_invariant"] = "undeclared_invariant"
        with self.assertRaisesRegex(contract.ContractError, "target_invariant is undeclared"):
            self.validate(gaps=gaps)

    def test_missing_evidence_file_is_rejected(self) -> None:
        gaps = copy.deepcopy(self.gaps)
        gaps["gaps"][0]["current_evidence"].append("docs/ops/does-not-exist.md")
        with self.assertRaisesRegex(contract.ContractError, "current_evidence path is missing"):
            self.validate(gaps=gaps)

    def test_architecture_core_decision_is_required(self) -> None:
        with self.assertRaisesRegex(contract.ContractError, "Chinese architecture is missing marker"):
            self.validate(architecture_zh=self.architecture_zh.replace(
                "CLIENT_DATABASE_SELECTION_FORBIDDEN=true", ""
            ))


if __name__ == "__main__":
    unittest.main()
