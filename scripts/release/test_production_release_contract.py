#!/usr/bin/env python3
from __future__ import annotations

import atexit
import hashlib
import importlib.util
import json
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("production_db_contract", ROOT / "scripts/release/production_db_contract.py")
assert SPEC and SPEC.loader
contract = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(contract)

RELEASE_IDENTITY_TMP = tempfile.TemporaryDirectory()
atexit.register(RELEASE_IDENTITY_TMP.cleanup)
RELEASE_IDENTITY_ROOT = Path(RELEASE_IDENTITY_TMP.name)


def workflow_job_needs(workflow_text: str, job: str) -> list[str]:
    """Parse the ``needs`` list of one workflow job without a YAML dependency.

    Supports the inline (``needs: [a, b]``) and block (``needs:`` followed by
    ``- a``) forms, so the assertion tracks the declared dependency set instead
    of pinning one literal line whose ordering or length drifts.
    """
    lines = workflow_text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if re.fullmatch(rf"\s{{2}}{re.escape(job)}:\s*", line):
            start = index
            break
    if start is None:
        raise AssertionError(f"workflow job not found: {job}")
    needs: list[str] = []
    collecting_block = False
    for line in lines[start + 1 :]:
        if not line.strip():
            continue
        if len(line) - len(line.lstrip()) <= 2:
            break
        stripped = line.strip()
        if collecting_block:
            if not stripped.startswith("- "):
                break
            needs.append(stripped[2:].strip().strip("'\""))
            continue
        inline = re.fullmatch(r"needs:\s*\[(.*)\]", stripped)
        if inline:
            return [
                item.strip().strip("'\"")
                for item in inline.group(1).split(",")
                if item.strip()
            ]
        if stripped == "needs:":
            collecting_block = True
    if not needs:
        raise AssertionError(f"workflow job {job} declares no needs")
    return needs


def formal_env(db: str = "sc_migration_rehearsal") -> dict[str, str]:
    source_sha = "a" * 40
    image_digest = "sha256:" + "b" * 64
    manifest = RELEASE_IDENTITY_ROOT / f"{db}-product-release-manifest.json"
    checksum = RELEASE_IDENTITY_ROOT / f"{db}-product-release-manifest.sha256"
    manifest.write_text(
        json.dumps(
            {
                "schema_version": "product_release_manifest.v3",
                "repository": "lidefend/sce-backend-odoo",
                "branch": "main",
                "source_sha": source_sha,
                "oci_revision": source_sha,
                "container_source_revision": source_sha,
                "image_digest": image_digest,
                "registry_repository": "ghcr.io/lidefend/sce-product",
                "registry_refs": [f"ghcr.io/lidefend/sce-product@{image_digest}"] * 2,
                "local_image_id": "sha256:" + "1" * 64,
                "archive_config_digest": "sha256:" + "2" * 64,
                "archive_reload_image_id": "sha256:" + "3" * 64,
                "archive_sha256": "c" * 64,
                "baseline_checksum": "d" * 64,
                "scan": {
                    "status": "completed",
                    "source_sha": source_sha,
                    "image_digest": image_digest,
                    "counts": {
                        "CRITICAL": 0,
                        "HIGH": 0,
                        "MEDIUM": 1,
                        "LOW": 2,
                        "SECRET": 0
                    },
                    "policy": {"result": "pass"}
                }
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    checksum.write_text(
        f"{hashlib.sha256(manifest.read_bytes()).hexdigest()}  {manifest.name}\n",
        encoding="utf-8",
    )
    env = {
        "TARGET_DB": db,
        "SC_ENVIRONMENT": "migration_rehearsal" if db == "sc_migration_rehearsal" else "production",
        "SC_DEPLOYMENT_ROLE": contract.database_target_role(db),
        "SC_FILESTORE_SCOPE": db,
        "SC_ALLOW_DEMO_DATA": "0",
        "SC_SOURCE_REVISION": source_sha,
        "EXPECTED_RELEASE_SHA": source_sha,
        "EXPECTED_IMAGE_DIGEST": image_digest,
        "RELEASE_MANIFEST_PATH": str(manifest),
        "RELEASE_MANIFEST_CHECKSUM_PATH": str(checksum),
        "TARGET_MODULE": "smart_construction_core",
        "PLATFORM_RELEASE_DB": db,
    }
    if contract.database_target_role(db) == "tenant":
        env["SC_PLATFORM_CONTROL_DB"] = "sc_platform_control"
    if contract.TENANT_DATABASE.fullmatch(db):
        env["SC_TENANT_ID"] = "ten_acme"
    for key, suffix in {
        "SC_DATABASE_VOLUME": "postgres", "SC_REDIS_VOLUME": "redis", "SC_FILESTORE_VOLUME": "filestore",
        "SC_SESSION_VOLUME": "sessions", "SC_TMP_VOLUME": "tmp", "SC_LOG_VOLUME": "logs",
    }.items():
        env[key] = f"sce-{db}-{suffix}"
    return env


class DatabaseGuardTests(unittest.TestCase):
    def test_runtime_accepts_rehearsal(self): contract.validate("runtime", formal_env())
    def test_missing_database_fails_closed(self):
        with self.assertRaises(contract.ContractError): contract.validate("runtime", {})
    def test_sc_prod_is_always_forbidden(self):
        with self.assertRaises(contract.ContractError): contract.validate("upgrade", formal_env("sc_prod"))
    def test_postgres_is_forbidden(self):
        with self.assertRaises(contract.ContractError): contract.validate("init", formal_env("postgres"))
    def test_arbitrary_database_is_forbidden(self):
        with self.assertRaises(contract.ContractError): contract.validate("runtime", formal_env("other_database"))
    def test_named_tenant_database_is_admitted(self):
        contract.validate("runtime", formal_env("sc_tenant_acme_prod"))
    def test_named_tenant_requires_stable_tenant_id(self):
        env = formal_env("sc_tenant_acme_prod"); env.pop("SC_TENANT_ID")
        with self.assertRaisesRegex(contract.ContractError, "SC_TENANT_ID"):
            contract.validate("runtime", env)
    def test_platform_control_database_is_admitted(self):
        contract.validate("runtime", formal_env("sc_platform_control"))
    def test_deployment_role_must_match_database(self):
        env = formal_env("sc_tenant_acme_prod"); env["SC_DEPLOYMENT_ROLE"] = "platform_control"
        with self.assertRaisesRegex(contract.ContractError, "SC_DEPLOYMENT_ROLE"):
            contract.validate("runtime", env)
    def test_production_init_requires_confirmation(self):
        with self.assertRaises(contract.ContractError): contract.validate("init", formal_env("sc_production"))
    def test_production_upgrade_requires_confirmation(self):
        with self.assertRaises(contract.ContractError): contract.validate("upgrade", formal_env("sc_production"))
    def test_production_upgrade_accepts_exact_confirmation(self):
        env = formal_env("sc_production"); env["SC_PRODUCTION_CHANGE_APPROVED"] = contract.PRODUCTION_CONFIRMATION
        contract.validate("upgrade", env)
    def test_platform_configuration_is_a_guarded_mutation(self):
        env = formal_env("sc_production")
        with self.assertRaises(contract.ContractError): contract.validate("configure-platform", env)
        env["SC_PRODUCTION_CHANGE_APPROVED"] = contract.PRODUCTION_CONFIRMATION
        contract.validate("configure-platform", env)
    def test_release_sha_must_match_image(self):
        env = formal_env(); env["EXPECTED_RELEASE_SHA"] = "b" * 40
        with self.assertRaises(contract.ContractError): contract.validate("upgrade", env)
    def test_release_manifest_is_required_for_mutation(self):
        env = formal_env(); env.pop("RELEASE_MANIFEST_PATH")
        with self.assertRaises(contract.ContractError): contract.validate("upgrade", env)
    def test_release_manifest_source_must_match(self):
        env = formal_env()
        manifest = Path(env["RELEASE_MANIFEST_PATH"])
        payload = json.loads(manifest.read_text())
        payload["source_sha"] = "b" * 40
        manifest.write_text(json.dumps(payload) + "\n")
        checksum = Path(env["RELEASE_MANIFEST_CHECKSUM_PATH"])
        checksum.write_text(f"{hashlib.sha256(manifest.read_bytes()).hexdigest()}  {manifest.name}\n")
        with self.assertRaises(contract.ContractError): contract.validate("upgrade", env)
    def test_release_manifest_checksum_must_match(self):
        env = formal_env()
        Path(env["RELEASE_MANIFEST_CHECKSUM_PATH"]).write_text(f"{'0' * 64}  manifest.json\n")
        with self.assertRaises(contract.ContractError): contract.validate("upgrade", env)
    def test_production_rejects_demo_flag(self):
        env = formal_env("sc_production"); env["SC_ALLOW_DEMO_DATA"] = "1"
        with self.assertRaises(contract.ContractError): contract.validate("runtime", env)
    def test_production_rejects_fixture_module(self):
        env = formal_env("sc_production"); env["SC_PRODUCTION_CHANGE_APPROVED"] = contract.PRODUCTION_CONFIRMATION; env["TARGET_MODULE"] = "customer_fixture"
        with self.assertRaises(contract.ContractError): contract.validate("install", env)
    def test_filestore_scope_must_match_database(self):
        env = formal_env(); env["SC_FILESTORE_SCOPE"] = "sc_production"
        with self.assertRaises(contract.ContractError): contract.validate("runtime", env)
    def test_filestore_volumes_are_isolated(self):
        env = formal_env(); env["SC_FILESTORE_VOLUME"] = "sce-sc_production-filestore"
        with self.assertRaises(contract.ContractError): contract.validate("runtime", env)
    def test_effective_release_database_is_required_explicitly(self):
        env = formal_env(); env.pop("PLATFORM_RELEASE_DB")
        with self.assertRaises(contract.ContractError): contract.validate("runtime", env)
    def test_effective_release_database_must_match_business_database(self):
        env = formal_env(); env["PLATFORM_RELEASE_DB"] = "sc_platform_core"
        with self.assertRaises(contract.ContractError): contract.validate("runtime", env)
    def test_new_and_legacy_release_database_names_must_agree(self):
        env = formal_env(); env["TENANT_EFFECTIVE_RELEASE_DB"] = "sc_tenant_other_prod"
        with self.assertRaisesRegex(contract.ContractError, "must agree"):
            contract.validate("runtime", env)
    def test_platform_control_database_is_required_for_tenant(self):
        env = formal_env("sc_production"); env.pop("SC_PLATFORM_CONTROL_DB")
        with self.assertRaisesRegex(contract.ContractError, "SC_PLATFORM_CONTROL_DB"):
            contract.validate("runtime", env)
    def test_platform_control_database_must_be_independent(self):
        env = formal_env("sc_production"); env["SC_PLATFORM_CONTROL_DB"] = env["TARGET_DB"]
        with self.assertRaisesRegex(contract.ContractError, "independent"):
            contract.validate("runtime", env)
    def test_platform_control_database_must_use_formal_identity(self):
        env = formal_env("sc_production"); env["SC_PLATFORM_CONTROL_DB"] = "sc_platform_core"
        with self.assertRaisesRegex(contract.ContractError, "sc_platform_control"):
            contract.validate("runtime", env)


class StaticContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dockerfile = (ROOT / "Dockerfile.production-candidate").read_text()
        cls.frontend_dockerfile = (
            ROOT / "Dockerfile.production-frontend-builder"
        ).read_text()
        cls.frontend_runtime_dockerfile = (
            ROOT / "Dockerfile.production-frontend"
        ).read_text()
        cls.requirements = (ROOT / "requirements-odoo.txt").read_text()
        cls.frontend_entrypoint = (
            ROOT / "scripts/render_nginx_conf.sh"
        ).read_text()
        cls.entrypoint = (ROOT / "scripts/release/production_odoo_entrypoint.sh").read_text()
        cls.manager = (ROOT / "scripts/release/production_db_manage.sh").read_text()
        cls.compose = (ROOT / "docker-compose.production-candidate.yml").read_text()
        cls.nginx_candidate = (
            ROOT / "config/nginx/conf.d/production-candidate.conf"
        ).read_text()
        cls.acceptance = (ROOT / "scripts/release/production_contract_image_acceptance.sh").read_text()
        cls.release_make = (ROOT / "make/release.mk").read_text()
        cls.identity = (ROOT / "scripts/release/release_source_identity.py").read_text()
        cls.first_fresh_cleanup = (
            ROOT / "scripts/release/production_first_fresh_cleanup.py"
        ).read_text()
        cls.admin_harden = (
            ROOT / "scripts/release/production_admin_harden.py"
        ).read_text()
        cls.user_password_reset = (
            ROOT / "scripts/ops/production_user_password_reset.py"
        ).read_text()
        cls.user_password_reset_runtime = (
            ROOT / "scripts/ops/production_user_password_reset_runtime.py"
        ).read_text()
        cls.admin_identity_baseline = (
            ROOT / "scripts/release/production_admin_identity_baseline.py"
        ).read_text()
        cls.user_activation_readiness = (
            ROOT / "scripts/release/production_user_activation_readiness.py"
        ).read_text()
        cls.user_activation_predeploy = (
            ROOT / "scripts/release/production_user_activation_predeploy.py"
        ).read_text()
        cls.formal_module_install = (
            ROOT / "scripts/release/production_formal_module_install.py"
        ).read_text()
        cls.production_command_policy = (
            ROOT / "docs/ops/prod_command_policy.md"
        ).read_text()
        cls.promotion_config_preflight = (
            ROOT / "scripts/ops/production_promotion_config_preflight.py"
        ).read_text()
        cls.promotion_config_contract = json.loads(
            (
                ROOT
                / "scripts/ops/production_promotion_config_contract_v1.json"
            ).read_text()
        )
        cls.professional_quality_workflow = (
            ROOT / ".github/workflows/professional_quality_gate.yml"
        ).read_text()

    def assert_python310_production_tool_registered(self, tool):
        workflow = self.professional_quality_workflow
        self.assertIn("python310_runtime_compatibility:", workflow)
        self.assertIn('python-version: "3.10"', workflow)
        self.assertIn(
            "SELECTED_TOOLS: ${{ needs.professional_authorization.outputs.python310_tools }}",
            workflow,
        )
        self.assertIn(
            "FULL_AUDIT: ${{ needs.professional_authorization.outputs.candidate_requested }}",
            workflow,
        )
        full_audit = re.search(r'SELECTED_TOOLS="([^"]+)"', workflow)
        self.assertIsNotNone(full_audit)
        self.assertIn(tool, full_audit.group(1).split())
        allowlist = re.search(r'case "\$\{tool\}" in\s+([^)]+)\)', workflow)
        self.assertIsNotNone(allowlist)
        self.assertIn(tool, allowlist.group(1).strip().split("|"))
        self.assertIn('python -m py_compile "scripts/release/${tool}.py"', workflow)
        self.assertIn('python "scripts/release/test_${tool}.py"', workflow)
        if tool == "production_admin_identity_baseline":
            self.assertIn("ENV=prod is required", workflow)

    def test_base_image_has_digest(self): self.assertRegex(self.dockerfile.splitlines()[0], r"^FROM odoo:17\.0@sha256:[0-9a-f]{64}$")
    def test_no_distribution_upgrade(self): self.assertNotRegex(self.dockerfile, r"apt(?:-get)?\s+(?:dist-upgrade|full-upgrade|upgrade)")
    def test_runtime_dependency_uses_pyjwt_security_release(self):
        self.assertIn("PyJWT==2.14.0", self.requirements)
    def test_runtime_security_packages_are_upgraded_explicitly(self):
        parts = self.dockerfile.split(
            "apt-get install -y --no-install-recommends --only-upgrade", 1
        )
        self.assertEqual(len(parts), 2)
        install_block = parts[1].split("&&", 1)[0]
        for package in (
            "apt",
            "libapt-pkg6.0",
            "libbrotli1",
            "libc-bin",
            "libc6",
            "libssl-dev",
            "libssl3",
            "openssl",
        ):
            self.assertRegex(
                install_block, rf"(?m)^\s*{re.escape(package)}\s*\\$"
            )
    def test_frontend_runtime_uses_digest_pinned_alpine_nginx(self):
        self.assertRegex(
            self.frontend_runtime_dockerfile,
            r"(?m)^ARG NGINX_BASE_IMAGE=nginx:alpine@sha256:[0-9a-f]{64}$",
        )
        self.assertIn("FROM ${NGINX_BASE_IMAGE}", self.frontend_runtime_dockerfile)
        self.assertIn(
            "apk upgrade --no-cache busybox busybox-binsh ssl_client",
            self.frontend_runtime_dockerfile,
        )
        self.assertNotIn("apt-get", self.frontend_runtime_dockerfile)
    def test_frontend_entrypoint_is_posix_shell_compatible(self):
        self.assertTrue(self.frontend_entrypoint.startswith("#!/bin/sh\n"))
        self.assertNotIn("bash", self.frontend_entrypoint)
        self.assertNotIn("pipefail", self.frontend_entrypoint)
    def test_frontend_entrypoint_binds_proxy_database_and_conditional_secret(self):
        self.assertIn("$ODOO_DB", self.frontend_entrypoint)
        self.assertIn(
            'ODOO_DB must be injected per deployment',
            self.frontend_entrypoint,
        )
        self.assertIn(
            "if grep -Fq '${SC_ENTRY_SHARED_SECRET}' \"$template\"",
            self.frontend_entrypoint,
        )
        self.assertIn("$SC_ENTRY_SHARED_SECRET", self.frontend_entrypoint)
    def test_candidate_build_uses_stable_dependency_cache_layers(self):
        dependency_copy = self.frontend_dockerfile.index(
            "COPY frontend/package.json frontend/pnpm-lock.yaml"
        )
        dependency_install = self.frontend_dockerfile.index(
            "pnpm install --frozen-lockfile"
        )
        source_copy = self.frontend_dockerfile.index("COPY frontend/ ./")
        self.assertLess(dependency_copy, dependency_install)
        self.assertLess(dependency_install, source_copy)
        self.assertIn("id=sce-frontend-pnpm-store", self.frontend_dockerfile)
        self.assertIn("id=sce-frontend-apt-lists", self.frontend_dockerfile)
        self.assertIn("id=sce-runtime-pip-cache", self.dockerfile)
        self.assertNotIn("sce-frontend-", self.dockerfile)
    def test_empty_addon_directories_created(self):
        for path in ("/mnt/customer-addons", "/mnt/test-addons", "/mnt/source-addons"): self.assertIn(path, self.dockerfile)
    def test_candidate_image_ships_module_owned_menu_source(self):
        self.assertIn("COPY addons/", self.dockerfile)
        self.assertNotIn("COPY scripts/verify/baselines/formal_business_product_menu_policy", self.dockerfile)
        for name in ("product_menu_source.json", "formal_business_product_menu_policy_v1.json", "formal_business_product_menu_policy_v1.json.sha256"):
            self.assertTrue((ROOT / "addons/smart_construction_core/data" / name).is_file())
    def test_approved_tax_certificate_initialization_remains_formal_and_non_legacy(self):
        for token in (
            "TAX_CERTIFICATE_INITIALIZATION PASS",
            "sc.tax.certificate.registration",
            "action_sc_tax_certificate_registration_user",
            "menu_sc_tax_certificate_registration_user",
            "sc.legacy.payment.residual.fact",
        ):
            self.assertIn(token, self.acceptance)
        self.assertNotIn("CREATE MODEL sc.legacy.payment.residual.fact", self.acceptance)
    def test_runtime_storage_avoids_base_image_volume(self):
        self.assertIn("/opt/sce-runtime/filestore", self.dockerfile)
        self.assertNotIn("/var/lib/odoo/filestore", self.dockerfile)
    def test_normal_entrypoint_never_mutates_database(self):
        for token in ("CREATE DATABASE", "DROP DATABASE", "createdb", "-i base", " -u ", "restore"): self.assertNotIn(token, self.entrypoint)
    def test_normal_entrypoint_uses_read_only_session(self): self.assertIn("default_transaction_read_only=on", self.entrypoint)
    def test_health_path_is_read_only(self):
        self.assertIn("preflight|health) readonly_probe", self.manager)
        self.assertIn("base is not installed", self.manager)
    def test_compose_images_are_digest_pinned(self): self.assertEqual(len(re.findall(r"image: .*@sha256:[0-9a-f]{64}", self.compose)), 2)
    def test_application_services_require_digest_addressed_refs(self):
        self.assertIn("ODOO_IMAGE_REF with image@sha256 digest is required", self.compose)
        self.assertIn("FRONTEND_IMAGE_REF with image@sha256 digest is required", self.compose)
        self.assertNotIn("NGINX_IMAGE_REF", self.compose)
        self.assertNotIn("image: ${CANDIDATE_IMAGE", self.compose)
        self.assertIn("PRODUCTION_COMPOSE_PROJECT:?PRODUCTION_COMPOSE_PROJECT is required", self.compose)

    def test_compose_contract_admits_two_independent_image_identities(self):
        preflight = self.release_make.split(
            "release.production.compose.preflight:", 1
        )[1].split("\n\n", 1)[0]
        for token in (
            "--odoo-image-ref",
            "--frontend-image-ref",
            "--expected-odoo-digest",
            "--expected-frontend-digest",
            "FRONTEND_IMAGE_REF is required",
            "EXPECTED_FRONTEND_IMAGE_DIGEST is required",
        ):
            self.assertIn(token, preflight)
        self.assertNotIn("--nginx-image-ref", preflight)
        self.assertNotIn("--expected-digest", preflight)
        identity_preflight = self.release_make.split(
            "release.production.identity.preflight:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("FRONTEND_IMAGE_REF is required", identity_preflight)
        self.assertIn("EXPECTED_FRONTEND_IMAGE_DIGEST is required", identity_preflight)
        self.assertIn('--frontend-image "$(FRONTEND_IMAGE_REF)"', identity_preflight)
        self.assertIn("--expected-frontend-image-digest", identity_preflight)

    def test_runtime_receives_frontend_build_identity(self):
        self.assertIn(
            'FRONTEND_BUILD_SHA256="${FRONTEND_BUILD_SHA256}"',
            self.frontend_runtime_dockerfile,
        )
        self.assertIn(".build-sha256", self.frontend_runtime_dockerfile)
        self.assertNotIn("FRONTEND_BUILD_SHA256", self.dockerfile)
        self.assertNotIn("/usr/share/nginx", self.dockerfile)
        self.assertIn(
            "FRONTEND_BUILD_SHA256: ${FRONTEND_BUILD_SHA256:?FRONTEND_BUILD_SHA256 is required}",
            self.compose,
        )

    def test_frontend_fingerprint_label_uses_io_sce_namespace(self):
        self.assertIn(
            'io.sce.frontend.sha256="${FRONTEND_BUILD_SHA256}"',
            self.frontend_runtime_dockerfile,
        )
        self.assertNotIn("com.sce.frontend.sha256", self.frontend_runtime_dockerfile)

    def test_frontend_digest_is_forwarded_from_compose_to_runtime_contract(self):
        self.assertIn(
            "${FRONTEND_IMAGE_REF:?FRONTEND_IMAGE_REF with image@sha256 digest is required}",
            self.compose,
        )
        self.assertIn(
            "EXPECTED_FRONTEND_IMAGE_DIGEST: "
            "${EXPECTED_FRONTEND_IMAGE_DIGEST:?EXPECTED_FRONTEND_IMAGE_DIGEST is required}",
            self.compose,
        )
        preflight = self.release_make.split(
            "release.production.compose.preflight:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("EXPECTED_FRONTEND_IMAGE_DIGEST is required", preflight)
        self.assertIn("scripts/release/production_compose_contract.py", preflight)
        self.assertIn("--expected-frontend-digest", preflight)
        self.assertIn('--frontend-image-ref "$(FRONTEND_IMAGE_REF)"', preflight)

    def test_decoupling_document_matches_runtime_contract(self):
        document = (
            ROOT / "docs/ops/frontend_static_image_decoupling_20261018.md"
        ).read_text()
        self.assertIn("io.sce.frontend.sha256", document)
        self.assertNotIn("com.sce.frontend.sha256", document)
        self.assertIn("release.production.compose.preflight", document)
        self.assertIn("production_compose_contract", document)
        self.assertIn("EXPECTED_FRONTEND_IMAGE_DIGEST", document)

    def test_decoupling_document_records_build_landing_and_fingerprint_conventions(self):
        document = (
            ROOT / "docs/ops/frontend_static_image_decoupling_20261018.md"
        ).read_text()
        self.assertIn("--output type=local,dest=", document)
        self.assertNotIn("builder 导出目录是", document)
        self.assertIn(
            "cp -a /tmp/frontend-dist/. frontend/apps/web/dist-production-candidate/",
            document,
        )
        for marker in ("F1（CI 规范口径）", "脚本变体", "契约镜像验收变体", "互不可比"):
            self.assertIn(marker, document)
        self.assertIn("scripts/release/immutable_candidate_build.sh", document)
        self.assertIn(
            "scripts/release/production_contract_image_acceptance.sh", document
        )
        self.assertIn(".gitignore:87", document)
        self.assertIn("陈旧", document)
        self.assertIn("自身不带版本标识", document)
        self.assertIn("SOURCE_SHA=<pinned-sha>", document)

    def test_candidate_edge_health_is_json_and_drives_container_health(self):
        self.assertIn("location = /healthz", self.nginx_candidate)
        self.assertIn('default_type application/json', self.nginx_candidate)
        self.assertIn('return 200 \'{"status":"ok","service":"sce-web"}', self.nginx_candidate)
        nginx_service = self.compose.split("\n  nginx:\n", 1)[1]
        self.assertIn("http://127.0.0.1/healthz", nginx_service)
        healthcheck = nginx_service.replace('\\"', '"')
        self.assertIn("curl -fsS http://127.0.0.1/healthz", healthcheck)
        self.assertIn('"status":"ok"', healthcheck)
        self.assertNotIn('test: ["CMD-SHELL", "nginx -t"]', nginx_service)

    def test_promotion_config_preflight_is_read_only_and_fail_closed(self):
        target = self.release_make.split(
            "release.production.promotion.config.preflight:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("guard.prod.readonly", target.splitlines()[0])
        self.assertIn("--run-http", target)
        self.assertNotIn("docker compose", target)
        self.assertNotIn("docker run", target)
        self.assertIn(
            "release.production.promotion.config.preflight",
            self.production_command_policy,
        )
        self.assertIn(
            "PREDEPLOY_CONFIG_NOT_READY", self.promotion_config_preflight
        )
        self.assertNotIn("docker compose", self.promotion_config_preflight)
        self.assertEqual(
            self.promotion_config_contract["schema_version"],
            "production_promotion_config_contract.v1",
        )
        required = {
            item["key"]
            for item in self.promotion_config_contract["required_fields"]
        }
        self.assertTrue(
            {
                "SC_BOOTSTRAP_LOGIN",
                "FORMAL_ACCEPTANCE_PASSWORD",
                "ACCEPTANCE_BASE_URL",
                "DB_NAME",
                "ACCEPTANCE_PACKAGE_DIGEST",
                "DEPLOYMENT_IMAGE_REF",
            }.issubset(required)
        )
    def test_compose_does_not_default_target_database(self): self.assertIn("TARGET_DB:?TARGET_DB is required", self.compose)
    def test_compose_disables_demo(self): self.assertIn('SC_ALLOW_DEMO_DATA: "0"', self.compose)
    def test_compose_requires_explicit_platform_control_and_release_identity(self):
        self.assertIn(
            "SC_DEPLOYMENT_ROLE:?SC_DEPLOYMENT_ROLE is required",
            self.compose,
        )
        self.assertIn(
            "SC_PLATFORM_CONTROL_DB:?SC_PLATFORM_CONTROL_DB is required",
            self.compose,
        )
        self.assertIn(
            "TENANT_EFFECTIVE_RELEASE_DB: ${TARGET_DB:?TARGET_DB is required}",
            self.compose,
        )
        self.assertIn(
            "PLATFORM_RELEASE_DB: ${TARGET_DB:?TARGET_DB is required}",
            self.compose,
        )
    def test_candidate_source_sha_has_no_hardcoded_default(self):
        self.assertIn("SOURCE_SHA ?=", self.release_make)
        self.assertNotRegex(
            self.release_make,
            r"(?m)^CANDIDATE_SOURCE_SHA\s*\?=",
        )
        self.assertNotIn("c93e40c5e2613c0b9389492f185365c1d498e7d2", self.release_make)
        self.assertIn("SOURCE_SHA is required", self.release_make)
    def test_formal_repository_identity_is_exact(self):
        self.assertIn('EXPECTED_REPOSITORY = "lidefend/sce-backend-odoo"', self.identity)
        self.assertIn('EXPECTED_REMOTE_URL = "https://github.com/lidefend/sce-backend-odoo.git"', self.identity)
    def test_compose_mounts_release_manifest_for_fail_closed_validation(self):
        self.assertIn("RELEASE_MANIFEST_PATH:?RELEASE_MANIFEST_PATH is required", self.compose)
        self.assertIn("RELEASE_MANIFEST_CHECKSUM_PATH:?RELEASE_MANIFEST_CHECKSUM_PATH is required", self.compose)
        self.assertIn("EXPECTED_IMAGE_DIGEST:?EXPECTED_IMAGE_DIGEST is required", self.compose)
    def test_compose_binds_odoo_to_loopback(self): self.assertIn('127.0.0.1:${CANDIDATE_ODOO_PORT', self.compose)
    def test_odoo_config_disables_database_manager(self): self.assertIn("list_db = False", (ROOT / "config/odoo.conf.template").read_text())
    def test_odoo_database_endpoint_is_explicit(self):
        config = (ROOT / "config/odoo.conf.template").read_text()
        self.assertIn("db_host = ${DB_HOST}", config)
        self.assertIn("db_port = ${DB_PORT}", config)
    def test_isolated_acceptance_is_make_wrapped(self):
        release_make = (ROOT / "make/release.mk").read_text()
        self.assertIn("release.production.contract.image.acceptance:", release_make)
        self.assertIn("production_contract_image_acceptance.sh", release_make)
    def test_draft_pr_uses_governed_make_entry(self):
        codex_make = (ROOT / "make/codex.mk").read_text()
        self.assertIn("PR_DRAFT ?= 0", codex_make)
        self.assertIn('1) draft_arg="--draft"', codex_make)
        self.assertIn("PR_DRAFT must be 0 or 1", codex_make)
        self.assertIn("pr.ready: guard.prod.forbid", codex_make)
        self.assertIn("live PR head does not match EXPECTED_HEAD", codex_make)
        self.assertIn('gh pr ready "$$PR"', codex_make)
    def test_init_cleanup_is_not_exposed_as_general_management_action(self):
        actions = self.manager.split('case "$ACTION" in', 1)[1].split(") ;;", 1)[0]
        self.assertNotIn("drop", actions)
        helper = (ROOT / "scripts/release/production_db_init.py").read_text()
        self.assertIn("cleanup_created", helper)
        self.assertIn('validate("init", active_env)', helper)

    def test_production_identity_preflight_is_not_forbidden_in_production(self):
        target = self.release_make.split(
            "release.production.identity.preflight:", 1
        )[1].split("\n\n", 1)[0]
        self.assertNotIn("guard.prod.forbid", target)

    def test_production_mutations_keep_danger_guard(self):
        for name in (
            "release.production.infrastructure.up",
            "release.production.runtime.up",
            "release.production.db.init",
            "release.production.module.install",
            "release.production.module.upgrade",
            "release.production.platform.configure",
            "release.production.platform.snapshot.initialize",
            "release.production.admin.harden",
            "release.production.admin_identity.baseline",
            "release.production.formal_modules.install_missing",
        ):
            declaration = self.release_make.split(f"{name}:", 1)[1].splitlines()[0]
            self.assertIn("guard.prod.danger", declaration)

    def test_module_management_preserves_configured_customer_addons(self):
        for action in ("install", "upgrade"):
            target = self.release_make.split(
                f"release.production.module.{action}:", 1
            )[1].split("\n\n", 1)[0]
            self.assertIn(
                "$(PRODUCTION_CONTRACT_COMPOSE) "
                "$(if $(strip $(SC_CUSTOMER_ADDONS_ROOT)),"
                "-f docker-compose.production-customer.yml)",
                target,
            )
            self.assertIn(
                f"production-db-manage odoo {action}",
                target,
            )

    def test_first_fresh_cleanup_is_fixed_scope_and_confirmation_guarded(self):
        self.assertIn(
            "CONFIRM_FRESH_PRODUCTION_DEPLOY=YES_DELETE_OLD_PROJECT_DATA is required",
            self.release_make,
        )
        self.assertIn("OLD_CONTAINERS = {", self.first_fresh_cleanup)
        self.assertIn("OLD_NETWORKS = {", self.first_fresh_cleanup)
        self.assertIn("OLD_VOLUMES = {", self.first_fresh_cleanup)
        self.assertNotIn("system prune", self.first_fresh_cleanup)
        self.assertNotIn("volume prune", self.first_fresh_cleanup)

    def test_admin_harden_is_exact_scope_and_confirmation_guarded(self):
        target = self.release_make.split(
            "release.production.admin.harden:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("guard.prod.danger", target.splitlines()[0])
        self.assertIn(
            "CONFIRM_ADMIN_HARDEN=YES_HARDEN_FRESH_PRODUCTION_ADMIN is required",
            target,
        )
        self.assertIn("-e SC_BOOTSTRAP_ADMIN_PASSWORD", target)
        self.assertNotIn("FORMAL_ACCEPTANCE_PASSWORD", target)
        self.assertNotIn("ADMIN_PASSWD", target)
        self.assertIn('TARGET_LOGIN = "admin"', self.admin_harden)
        self.assertIn('TARGET_DATABASE = "sc_production"', self.admin_harden)
        self.assertIn('target.write({"password": password})', self.admin_harden)
        self.assertNotIn(".execute(", self.admin_harden)

    def test_user_password_reset_is_interactive_orm_only_and_exact_scope(self):
        target = self.release_make.split(
            "ops.user.password-reset:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("guard.prod.danger", target.splitlines()[0])
        self.assertIn('DB=sc_production is required', target)
        self.assertIn('test -t 0 -a -t 1', target)
        self.assertIn("production_user_password_reset_runtime.py", target)
        self.assertNotIn("$(PRODUCTION_CONTRACT_COMPOSE)", target)
        self.assertNotIn("PASSWORD=", target)
        self.assertIn("prompt: Callable[..., str] = getpass.getpass", self.user_password_reset)
        self.assertNotIn("stream=", self.user_password_reset)
        self.assertIn('target.write({"password": password})', self.user_password_reset)
        self.assertNotIn(".execute(", self.user_password_reset)
        self.assertNotIn('add_argument("--password', self.user_password_reset)
        self.assertIn("os.execvpe", self.user_password_reset_runtime)
        self.assertNotIn('add_argument("--password', self.user_password_reset_runtime)
        self.assertIn("ops.user.password-reset", self.production_command_policy)

        verify_target = self.release_make.split(
            "ops.user.password-verify:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("guard.prod.danger", verify_target.splitlines()[0])
        self.assertIn('DB=sc_production is required', verify_target)
        self.assertIn('test -t 0 -a -t 1', verify_target)
        self.assertIn("--mode verify", verify_target)
        self.assertNotIn("target.write", verify_target)
        self.assertNotIn("PASSWORD=", verify_target)
        self.assertIn("ops.user.password-verify", self.production_command_policy)

    def test_admin_identity_baseline_is_canonical_and_confirmation_guarded(self):
        target = self.release_make.split(
            "release.production.admin_identity.baseline:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("guard.prod.danger", target.splitlines()[0])
        self.assertIn(
            "CONFIRM_ADMIN_IDENTITY_BASELINE="
            "YES_APPLY_FRESH_PRODUCTION_ADMIN_IDENTITY_BASELINE is required",
            target,
        )
        self.assertIn(
            "release.production.admin_identity.baseline",
            self.production_command_policy,
        )
        self.assertIn(
            'CANONICAL_ROLE_XMLIDS = ("smart_core.group_smart_core_admin",)',
            self.admin_identity_baseline,
        )
        self.assertIn(
            'EXPECTED_CURRENT_EVIDENCE = "no_authoritative_role"',
            self.admin_identity_baseline,
        )
        self.assertIn(
            'target.write(',
            self.admin_identity_baseline,
        )
        self.assertIn(
            '"groups_id"',
            self.admin_identity_baseline,
        )
        self.assertEqual(
            self.admin_identity_baseline.count("odoo_env.cr.execute("),
            2,
        )
        self.assertIn(
            'odoo_env.cr.execute("SET TRANSACTION READ ONLY")',
            self.admin_identity_baseline,
        )
        self.assertIn(
            'odoo_env.cr.execute("SHOW transaction_read_only")',
            self.admin_identity_baseline,
        )
        self.assertIn(
            '"planned_write_model": PLANNED_WRITE_MODEL',
            self.admin_identity_baseline,
        )
        self.assertIn(
            '"planned_relation_append_count": append_count',
            self.admin_identity_baseline,
        )
        self.assertIn(
            '"observed_after_dry_run"',
            self.admin_identity_baseline,
        )
        self.assertIn(
            '"fingerprints"',
            self.admin_identity_baseline,
        )
        for contract in (
            "ADMIN_IDENTITY_RUN_ID",
            "ADMIN_IDENTITY_TOOL_SOURCE_SHA",
            "ADMIN_IDENTITY_DEPLOYED_PATH",
        ):
            self.assertIn(contract, target)
            self.assertIn(contract, self.admin_identity_baseline)
        self.assertIn(
            'EVIDENCE_SCHEMA_VERSION = "admin-identity-baseline-evidence-v3"',
            self.admin_identity_baseline,
        )
        self.assertIn(
            'DEPLOYMENT_METADATA_NAME = "deployment-tool-metadata.json"',
            self.admin_identity_baseline,
        )
        self.assertIn(
            '"coverage": "canonical-json-excluding-integrity"',
            self.admin_identity_baseline,
        )
        self.assertIn(
            '$(ADMIN_IDENTITY_DEPLOYED_PATH):$(ADMIN_IDENTITY_DEPLOYED_PATH):ro',
            target,
        )
        self.assertNotIn("base.group_system", self.admin_identity_baseline)
        self.assertNotIn("group_sc_super_admin", self.admin_identity_baseline)
        self.assertIn(
            "ADMIN_IDENTITY_BASELINE_MODE ?= dry-run",
            self.release_make,
        )

    def test_admin_identity_tool_has_a_python310_ci_runtime_gate(self):
        self.assertNotIn("from datetime import UTC", self.admin_identity_baseline)
        self.assertIn(
            "from datetime import datetime, timezone",
            self.admin_identity_baseline,
        )
        self.assertIn(
            "datetime.now(timezone.utc)",
            self.admin_identity_baseline,
        )
        self.assert_python310_production_tool_registered(
            "production_admin_identity_baseline"
        )
        needs = workflow_job_needs(
            self.professional_quality_workflow, "professional_quality_gate"
        )
        self.assertIn("professional_authorization", needs)
        self.assertIn("python310_runtime_compatibility", needs)

    def test_user_activation_readiness_is_readonly_redacted_and_make_wrapped(self):
        target = self.release_make.split(
            "release.production.user_activation.readiness:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("guard.prod.readonly", target.splitlines()[0])
        self.assertIn("release.production.compose.preflight", target.splitlines()[0])
        self.assertIn("PROD_READONLY_VERIFY=1", target)
        self.assertNotIn("PROD_DANGER", target)
        self.assertIn(
            "release.production.user_activation.readiness",
            self.production_command_policy,
        )
        self.assertIn(
            'odoo_env.cr.execute("SET TRANSACTION READ ONLY")',
            self.user_activation_readiness,
        )
        self.assertIn('"identity_values_recorded": False', self.user_activation_readiness)
        self.assertIn('"database_write_statement_count": 0', self.user_activation_readiness)
        for forbidden in (".sudo().create(", ".sudo().write(", "odoo_env.cr.commit("):
            self.assertNotIn(forbidden, self.user_activation_readiness)
        self.assert_python310_production_tool_registered(
            "production_user_activation_readiness"
        )

    def test_user_activation_predeploy_has_separate_plan_apply_verify_guards(self):
        for mode, guard in (
            ("plan", "guard.prod.readonly"),
            ("apply", "guard.prod.danger"),
            ("verify", "guard.prod.readonly"),
        ):
            target = self.release_make.split(
                f"release.production.user_activation.predeploy.{mode}:", 1
            )[1].split("\n\n", 1)[0]
            self.assertIn(guard, target.splitlines()[0])
        for target in (
            "release.production.user_activation.predeploy.plan",
            "release.production.user_activation.predeploy.apply",
            "release.production.user_activation.predeploy.verify",
        ):
            self.assertIn(target, self.production_command_policy)
        for contract in (
            'CONFIRMATION = "YES_APPLY_PRODUCTION_USER_ACTIVATION_PREDEPLOY_BASELINE"',
            'TARGET_DATABASE = "sc_production"',
            'APPROVED_FORMAL_USERS = 62',
            'TECHNICALLY_ELIGIBLE_USERS_TOTAL = 76',
            'TENANT_PARAMETER = "sc.runtime.tenant_key"',
            'ENVIRONMENT_PARAMETER = "sc.runtime.environment_type"',
            'odoo_env.cr.execute("SET TRANSACTION READ ONLY")',
            'config.set_param(TENANT_PARAMETER, tenant_key)',
            'config.set_param(ENVIRONMENT_PARAMETER, TARGET_ENVIRONMENT)',
            'target.write({"groups_id": [(4, group.id)]})',
        ):
            self.assertIn(contract, self.user_activation_predeploy)
        for forbidden in (
            'write({"login"',
            'write({"password"',
            'cr.execute("UPDATE',
            'cr.execute("INSERT',
            'cr.execute("DELETE',
        ):
            self.assertNotIn(forbidden, self.user_activation_predeploy)
        self.assert_python310_production_tool_registered(
            "production_user_activation_predeploy"
        )

    def test_public_signup_close_is_single_parameter_cas_and_make_guarded(self):
        helper = (ROOT / "scripts/release/production_public_signup_close.py").read_text()
        for mode, guard in (("plan", "guard.prod.readonly"), ("apply", "guard.prod.danger"), ("verify", "guard.prod.readonly")):
            target = self.release_make.split(
                f"release.production.public_signup.close.{mode}:", 1
            )[1].split("\n\n", 1)[0]
            self.assertIn(guard, target.splitlines()[0])
            self.assertIn(f"release.production.public_signup.close.{mode}", self.production_command_policy)
        for contract in (
            'PARAMETER = "auth_signup.invitation_scope"',
            'CURRENT_VALUE = "b2c"',
            'TARGET_VALUE = "b2b"',
            'CONFIRMATION = "YES_CLOSE_PRODUCTION_PUBLIC_SIGNUP_ONCE"',
            "params.set_param(PARAMETER, TARGET_VALUE)",
            'method="GET"',
            "status not in {403, 404}",
        ):
            self.assertIn(contract, helper)
        self.assertEqual(helper.count("params.set_param("), 1)
        for forbidden in ('write({"login"', 'write({"password"', 'cr.execute("UPDATE', 'cr.execute("INSERT', 'cr.execute("DELETE'):
            self.assertNotIn(forbidden, helper)
        self.assert_python310_production_tool_registered(
            "production_public_signup_close"
        )

    def test_formal_module_closure_has_a_dedicated_production_contract(self):
        target = self.release_make.split(
            "release.production.formal_modules.install_missing:", 1
        )[1].split("\n\n", 1)[0]
        self.assertIn("guard.prod.danger", target.splitlines()[0])
        self.assertIn(
            "CONFIRM_FORMAL_MODULE_INSTALL=YES_INSTALL_MISSING_FORMAL_MODULES is required",
            target,
        )
        self.assertIn(
            "production_formal_module_install.py execute",
            target,
        )
        self.assertNotIn("TARGET_MODULE=", target)
        self.assertIn(
            "release.production.formal_modules.install_missing",
            self.production_command_policy,
        )
        self.assertIn(
            'CONFIRMATION = "YES_INSTALL_MISSING_FORMAL_MODULES"',
            self.formal_module_install,
        )
        self.assertIn(
            'BACKUP_CONFIG_PATH = Path("/etc/scems/production-backup.env")',
            self.formal_module_install,
        )
        self.assertIn(
            'BACKUP_ROOT = "/data/backups/sc_production"',
            self.formal_module_install,
        )
        self.assertIn(
            "process environment backup override is forbidden",
            self.formal_module_install,
        )
        backup_template = (
            ROOT / "deploy/production-backup/production-backup.env.example"
        ).read_text()
        self.assertIn(
            "BACKUP_ROOT=/data/backups/sc_production", backup_template
        )
        self.assertNotIn("sce-sc-production-", backup_template)
        backup_source = (
            ROOT / "scripts/release/production_colocated_backup.py"
        ).read_text()
        for token in (
            'CHECKSUM_FILE = "SHA256SUMS"',
            "previous_umask = os.umask(0o077)",
            "temporary_directory.chmod(0o700)",
            "path.chmod(0o600)",
            "require_artifact_contract=True",
            "os.rename(temporary_directory, final_directory)",
            "pg_restore\", \"-l",
        ):
            self.assertIn(token, backup_source)
        self.assertLess(
            backup_source.index("_write_checksums(temporary_directory)"),
            backup_source.index(
                "os.rename(temporary_directory, final_directory)"
            ),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
