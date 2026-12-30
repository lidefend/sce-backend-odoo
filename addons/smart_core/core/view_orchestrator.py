# -*- coding: utf-8 -*-
"""Runtime business view orchestration.

This service consumes existing business configuration contracts.  It does not
introduce a parallel profile/template model.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from .view_orchestration_contract import source_authority_contract
from .form_structure_authority import resolve_form_structure_governance, diagnose_structure_ownership, authenticated_form_role_key, structural_form_declarations, assert_role_form_permissions_only, role_form_structure_violations
from .form_configuration_compiler import compile_form_configuration, is_configured_surface
from .field_presentation_usage import assert_configuration_field_usage
from .lowcode_presentable_fields import LOWCODE_NON_PRESENTABLE_FIELD_NAMES


class ViewOrchestrator:
    SOURCE_KIND = "business_view_orchestration"
    SOURCE_AUTHORITIES = (
        "ui.business.config.contract",
        "ui.form.field.policy",
        "ui.tenant.extension.field",
        "odoo_native_view_parse_snapshot",
    )
    NO_BUSINESS_FACT_AUTHORITY = True

    def __init__(self, env):
        self.env = env

    def compose(
        self,
        contract: dict | None,
        *,
        model_name: str,
        view_type: str,
        action_id: int | None = None,
        view_id: int | None = None,
        role_key: str | None = None,
        ctx: dict | None = None,
    ) -> dict:
        out = deepcopy(contract or {})
        if not model_name or not view_type:
            return out
        normalized_view_type = "tree" if view_type == "list" else str(view_type or "").strip()
        prior_governance = out.get("governance") if isinstance(out.get("governance"), dict) else {}
        prior_view_governance = (
            prior_governance.get("view_orchestration")
            if isinstance(prior_governance.get("view_orchestration"), dict)
            else {}
        )
        prior_source_trace = out.get("source_trace") if isinstance(out.get("source_trace"), dict) else {}
        prior_view_trace = (
            prior_source_trace.get("view_orchestration")
            if isinstance(prior_source_trace.get("view_orchestration"), dict)
            else {}
        )
        applied_contracts = [
            deepcopy(item)
            for item in (
                prior_view_governance.get("business_config_contracts")
                or prior_view_trace.get("business_config_contracts")
                or []
            )
            if isinstance(item, dict)
        ]
        form_layout_overlay_applied = bool(
            prior_view_governance.get("form_layout_overlay")
            or prior_view_trace.get("form_layout_overlay")
        )
        semantic_entry_surface_applied = str(
            prior_view_governance.get("form_structure_authority")
            or prior_view_trace.get("form_structure_authority")
            or ""
        ).strip() == "entry_semantic_surface"
        native_semantic_surface_applied = bool(
            prior_view_governance.get("native_semantic_surface")
            or prior_view_trace.get("native_semantic_surface")
        )
        business_config_form_fields: set[str] = {
            str(item).strip()
            for item in (
                prior_view_governance.get("business_config_form_fields")
                or prior_view_trace.get("business_config_form_fields")
                or []
            )
            if str(item).strip()
        }
        if normalized_view_type == "form":
            role_key = authenticated_form_role_key(self.env)
        configs = []
        configured_surfaces = []
        structure_conflicts = []
        if "ui.business.config.contract" in self.env:
            configs = self.env["ui.business.config.contract"]._effective_view_orchestration_contracts(
                model_name,
                view_type=normalized_view_type,
                action_id=action_id,
                view_id=view_id,
                role_key=role_key,
            )
            if normalized_view_type == "form":
                structure_conflicts = diagnose_structure_ownership(
                    configs, model=model_name, action_id=action_id, view_id=view_id,
                )
            native_surface_selected = normalized_view_type == "form" and any(
                self._config_declares_native_semantic_surface(row, normalized_view_type, model_name)
                for row in configs
            )
            for config in configs:
                if normalized_view_type == "form" and is_configured_surface(config):
                    spec = ((config.contract_json.get("view_orchestration") or {}).get("views") or {}).get("form") or {}
                    if spec.get("node_patches"):
                        configured_surfaces.append(config)
                        applied_contracts.append({"id": int(config.id), "name": config.name, "version_no": int(config.version_no or 1),
                                                  "source_kind": str(getattr(config, "source_kind", "published"))})
                        continue
                    role_permissions = bool(getattr(config, "role_key", "")) and not role_form_structure_violations(config)
                    if any(key in spec for key in ("layout", "sections", "fields", "field_slots", "columns")) and native_surface_selected and not role_permissions:
                        raise ValueError("CONFIG_TARGET_BINDING_REQUIRED: %s" % config.name)
                declares_form_layout_overlay = (
                    normalized_view_type == "form"
                    and self._config_declares_layout_overlay(config, normalized_view_type, model_name)
                )
                declares_semantic_entry_surface = (
                    normalized_view_type == "form"
                    and self._config_declares_semantic_entry_surface(config, normalized_view_type, model_name)
                )
                declares_native_semantic_surface = (
                    normalized_view_type == "form"
                    and self._config_declares_native_semantic_surface(config, normalized_view_type, model_name)
                )
                if normalized_view_type == "form":
                    business_config_form_fields.update(self._config_declared_field_names(config, normalized_view_type, model_name))
                out = self._apply_business_config_contract(
                    out,
                    config,
                    normalized_view_type,
                    model_name,
                    preserve_native_members=bool(view_id),
                )
                # ``_effective_view_orchestration_contracts`` already selected
                # this row for the surface, so it governed the delivery even when
                # its rules restate the native structure and change nothing here.
                # The carrier is the authoritative "which published rows governed
                # this delivery" list; record every selected row exactly once so
                # a field-policy-only contract is attributed like a structural one.
                applied_row = {
                    "id": int(config.id),
                    "name": config.name,
                    "version_no": int(config.version_no or 1),
                    "status": str(getattr(config, "status", "") or ""),
                    "source_kind": str(getattr(config, "source_kind", "published") or "published"),
                }
                applied_contracts = [
                    row for row in applied_contracts
                    if int(row.get("id") or 0) != applied_row["id"]
                ]
                applied_contracts.append(applied_row)
                form_layout_overlay_applied = form_layout_overlay_applied or declares_form_layout_overlay
                semantic_entry_surface_applied = semantic_entry_surface_applied or declares_semantic_entry_surface
                native_semantic_surface_applied = native_semantic_surface_applied or declares_native_semantic_surface

        # Compatibility: legacy form field policy remains an orchestration input
        # until low-code writes into ui.business.config.contract directly.
        legacy_policy_applied = bool(
            prior_view_governance.get("legacy_field_policy_overlay")
            or prior_view_trace.get("legacy_field_policy_overlay")
        )
        if normalized_view_type == "form" and "ui.form.field.policy" in self.env:
            before = deepcopy(out)
            out = self.env["ui.form.field.policy"].apply_to_view_contract(
                out,
                model_name=model_name,
                view_type=normalized_view_type,
                action_id=action_id,
                view_id=view_id,
                excluded_field_names=business_config_form_fields,
                preserve_native_restrictions=True,
                # An explicit Odoo form view is the structural authority.  A
                # legacy field policy may annotate or hide parsed occurrences,
                # but it must not manufacture name-level nodes that have no
                # native locator/occurrence identity.
                allow_layout_append=(
                    not semantic_entry_surface_applied
                    and not native_semantic_surface_applied
                    and not bool(view_id)
                ),
            )
            legacy_policy_applied = legacy_policy_applied or out != before

        tenant_extension_fields = []
        if (
            normalized_view_type in {"form", "tree"}
            and "ui.tenant.extension.field" in self.env
        ):
            head = out.get("head") if isinstance(out.get("head"), dict) else {}
            contract_version = str(
                out.get("contract_version")
                or head.get("contract_version")
                or "v2"
            )
            tenant_extension_fields = self.env[
                "ui.tenant.extension.field"
            ].contract_for(
                model_name=model_name,
                view_type=normalized_view_type,
                action_id=int(action_id or 0),
                view_id=int(view_id or 0),
                product_contract_version=contract_version,
            )
            if tenant_extension_fields:
                out["tenant_extension_fields"] = tenant_extension_fields

        if configured_surfaces:
            fields_meta = self.env[model_name].fields_get() if model_name in self.env else {}
            out["layout"], out["configuration_provenance"] = compile_form_configuration(
                out.get("layout") or [], configured_surfaces, fields_meta=fields_meta,
            )
        governance = out.get("governance") if isinstance(out.get("governance"), dict) else {}
        governance["view_orchestration"] = {
            "applied": bool(applied_contracts or legacy_policy_applied or tenant_extension_fields),
            "owner_layer": self.SOURCE_KIND,
            "source_authority": source_authority_contract(),
            "business_config_contracts": applied_contracts,
            "legacy_field_policy_overlay": bool(legacy_policy_applied),
            "form_layout_overlay": bool(form_layout_overlay_applied),
            "form_structure_authority": (
                "native_authority" if native_semantic_surface_applied
                else "entry_semantic_surface" if semantic_entry_surface_applied
                else ""
            ),
            "form_presentation_mode": "task" if semantic_entry_surface_applied or native_semantic_surface_applied else "",
            "native_semantic_surface": bool(native_semantic_surface_applied),
            "business_config_form_fields": sorted(business_config_form_fields),
            "tenant_extension_field_count": len(tenant_extension_fields),
            "tenant_extension_source": (
                "ui.tenant.extension.field" if tenant_extension_fields else ""
            ),
        }
        out["governance"] = governance
        source_trace = out.get("source_trace") if isinstance(out.get("source_trace"), dict) else {}
        source_trace["view_orchestration"] = {
            "owner_layer": self.SOURCE_KIND,
            "model": model_name,
            "view_type": normalized_view_type,
            "action_id": int(action_id or 0),
            "view_id": int(view_id or 0),
            "business_config_contracts": applied_contracts,
            "legacy_field_policy_overlay": bool(legacy_policy_applied),
            "form_layout_overlay": bool(form_layout_overlay_applied),
            "form_structure_authority": (
                "native_authority" if native_semantic_surface_applied
                else "entry_semantic_surface" if semantic_entry_surface_applied
                else ""
            ),
            "form_presentation_mode": "task" if semantic_entry_surface_applied or native_semantic_surface_applied else "",
            "native_semantic_surface": bool(native_semantic_surface_applied),
            "business_config_form_fields": sorted(business_config_form_fields),
            "tenant_extension_field_count": len(tenant_extension_fields),
        }
        out["source_trace"] = source_trace
        if configured_surfaces:
            source_trace["view_orchestration"]["configuration_provenance"] = out["configuration_provenance"]
        if normalized_view_type == "form":
            resolved = resolve_form_structure_governance(
                {"views": {"form": out}, "governance": governance, "source_trace": source_trace},
                configs, view_type="form",
            )
            resolved["resolved_view_id"] = int(view_id or 0)
            resolved["resolved_action_id"] = int(action_id or 0)
            resolved["structure_diagnostics"] = structure_conflicts
            resolved["compatibility_dependencies"] = (
                ["legacy_configuration_structure_suppression"]
                if any(row["code"] == "LEGACY_STRUCTURE_SUPPRESSED_BY_NATIVE_VIEW" for row in structure_conflicts) else []
            )
            if native_semantic_surface_applied:
                # The resolved native view is the structural owner. Keep valid
                # semantic policies, but never export old configuration chapters
                # as a second structural projection.
                resolved.update(form_structure_authority="native_authority", configured_sections=[],
                                section_titles=[], field_groups={}, group_columns={}, form_columns=0)
            elif (semantic_entry_surface_applied and not form_layout_overlay_applied
                  and not structure_conflicts and not resolved["field_groups"]
                  and self._titles_only_on_native_body(configs, out.get("layout"))):
                # Titles annotate the task. Only explicit membership owns its sections.
                # Keep titles for provenance without creating a second field layout.
                for carrier in (governance["view_orchestration"], source_trace["view_orchestration"], resolved):
                    carrier["form_structure_authority"] = "native_authority"
            source_trace["view_orchestration"].update(authenticated_role_key=role_key, role_authority="identity_resolver")
            governance["view_orchestration"]["form_structure_projection"] = resolved
            governance["view_orchestration"]["structure_conflicts"] = structure_conflicts
        return out

    def _titles_only_on_native_body(self, configs, layout) -> bool:
        # Inspect original declarations before field filtering. An explicit empty
        # or unresolved field list must still fail task-section validation.
        if not configs or not isinstance(layout, list):
            return False
        for config in configs:
            spec = self._view_spec(config.contract_json, "form")
            if not isinstance(spec, dict) or not self._is_entry_semantic_surface(spec):
                return False
            if set(spec) - {"composition_mode", "compositionMode", "sections"}:
                return False
            sections = spec.get("sections")
            if not isinstance(sections, list) or not sections or not all(
                isinstance(row, dict) and set(row) == {"title"}
                and isinstance(row["title"], str) and row["title"].strip() for row in sections
            ):
                return False
        return bool(self._layout_field_names([
            node for node in layout if isinstance(node, dict) and node.get("type") == "sheet"
        ]))

    def _apply_business_config_contract(
        self,
        contract: dict,
        config,
        view_type: str,
        model_name: str,
        *,
        preserve_native_members: bool = False,
    ) -> dict:
        if view_type == "form":
            assert_role_form_permissions_only(config)
            preserve_native_members = preserve_native_members or bool(str(getattr(config, "role_key", "") or "").strip())
        payload = config.contract_json if isinstance(config.contract_json, dict) else {}
        spec = self._view_spec(payload, view_type)
        if not spec:
            return contract
        spec = self._sanitize_spec_field_refs(spec, model_name)
        if not spec:
            return contract
        out = deepcopy(contract or {})
        if view_type == "form":
            return self._apply_form_spec(
                out,
                spec,
                model_name,
                preserve_native_members=preserve_native_members,
                permission_only=bool(str(getattr(config, "role_key", "") or "").strip()),
            )
        if view_type in {"tree", "list"}:
            return self._apply_list_spec(out, spec)
        if view_type == "search":
            return self._apply_search_spec(out, spec)
        if view_type in {"pivot", "graph"}:
            return self._apply_analysis_spec(out, spec, view_type)
        return self._apply_generic_spec(out, spec, view_type)

    def _config_declares_layout_overlay(self, config, view_type: str, model_name: str) -> bool:
        payload = config.contract_json if isinstance(config.contract_json, dict) else {}
        spec = self._view_spec(payload, view_type)
        if not isinstance(spec, dict):
            return False
        spec = self._sanitize_spec_field_refs(spec, model_name)
        return isinstance(spec.get("layout"), list) and bool(spec.get("layout"))

    def _config_declares_semantic_entry_surface(self, config, view_type: str, model_name: str) -> bool:
        payload = config.contract_json if isinstance(config.contract_json, dict) else {}
        spec = self._view_spec(payload, view_type)
        if not isinstance(spec, dict):
            return False
        spec = self._sanitize_spec_field_refs(spec, model_name)
        return self._is_entry_semantic_surface(spec) and bool(spec.get("sections"))

    def _display_copy_field_names(self, model_name: str) -> set[str]:
        """Stored display copies declared by the business layer.

        A display copy is a stored computed projection of a canonical field
        (e.g. a list-column text mirror of ``note``).  Business models expose
        them through ``_display_copy_source_fields``; the shared layer only
        consumes the protocol and never imports business registries.
        """
        if model_name not in self.env:
            return set()
        resolver = getattr(self.env[model_name], "_display_copy_source_fields", None)
        if not callable(resolver):
            return set()
        try:
            declared = resolver()
        except Exception:
            return set()
        if not isinstance(declared, dict):
            return set()
        return {str(name).strip() for name in declared if str(name or "").strip()}

    def _config_declares_native_semantic_surface(self, config, view_type: str, model_name: str) -> bool:
        payload = config.contract_json if isinstance(config.contract_json, dict) else {}
        spec = self._view_spec(payload, view_type)
        if not isinstance(spec, dict) or not self._is_native_semantic_surface(spec):
            return False
        conflicts = list(structural_form_declarations(spec))
        if conflicts:
            raise ValueError(
                "NATIVE_SEMANTIC_SURFACE_STRUCTURE_CONFLICT: %s" % ",".join(sorted(conflicts))
            )
        if model_name in self.env:
            model_fields = set(getattr(self.env[model_name], "_fields", {}) or {})
            anchor_fields = {
                str(name or "").strip()
                for anchor in (spec.get("semantic_anchors") if isinstance(spec.get("semantic_anchors"), list) else [])
                if isinstance(anchor, dict)
                for name in (anchor.get("fields") if isinstance(anchor.get("fields"), list) else [])
                if str(name or "").strip()
            }
            unknown = sorted(name for name in anchor_fields if name not in model_fields)
            if unknown:
                raise ValueError(
                    "NATIVE_SEMANTIC_SURFACE_UNKNOWN_FIELD: %s" % ",".join(unknown)
                )
            # A stored display copy duplicates the presentation of its
            # canonical source field.  Anchors must declare the canonical
            # business fact, never its display mirror.
            display_copies = self._display_copy_field_names(model_name)
            duplicated = sorted(name for name in anchor_fields if name in display_copies)
            if duplicated:
                raise ValueError(
                    "NATIVE_SEMANTIC_SURFACE_DISPLAY_COPY: %s" % ",".join(duplicated)
                )
        return True

    def _config_declared_field_names(self, config, view_type: str, model_name: str) -> set[str]:
        payload = config.contract_json if isinstance(config.contract_json, dict) else {}
        spec = self._view_spec(payload, view_type)
        if not isinstance(spec, dict):
            return set()
        spec = self._sanitize_spec_field_refs(spec, model_name)
        rows = spec.get("fields") if isinstance(spec.get("fields"), list) else []
        names = set()
        for row in rows:
            if isinstance(row, str):
                field_name = row.strip()
            elif isinstance(row, dict):
                field_name = str(row.get("name") or row.get("field") or row.get("field_name") or "").strip()
            else:
                field_name = ""
            if field_name:
                names.add(field_name)
        return names

    def _view_spec(self, payload: dict, view_type: str) -> dict:
        orchestration = payload.get("view_orchestration") if isinstance(payload.get("view_orchestration"), dict) else {}
        views = orchestration.get("views") if isinstance(orchestration.get("views"), dict) else {}
        spec = views.get(view_type)
        if not isinstance(spec, dict) and view_type == "tree":
            spec = views.get("list")
        if isinstance(spec, dict):
            return spec
        legacy_layout = payload.get("layout") if isinstance(payload.get("layout"), dict) else {}
        legacy_spec = legacy_layout.get(view_type)
        return {"fields": legacy_spec} if isinstance(legacy_spec, list) else {}

    def _sanitize_spec_field_refs(self, spec: dict, model_name: str) -> dict:
        if model_name not in self.env:
            return spec
        model_fields = set(getattr(self.env[model_name], "_fields", {}) or {})
        if not model_fields:
            return spec
        out = deepcopy(spec)

        def simple_field(value) -> str:
            if not isinstance(value, str):
                return ""
            candidate = value.strip()
            if not candidate or "." in candidate or "(" in candidate or ")" in candidate or " " in candidate:
                return ""
            if not candidate.replace("_", "").isalnum():
                return ""
            return candidate

        def row_field(row) -> str:
            if isinstance(row, str):
                return simple_field(row)
            if not isinstance(row, dict):
                return ""
            for key in ("field", "name", "field_name"):
                if row.get(key):
                    return simple_field(row.get(key))
            return ""

        def row_known(row) -> bool:
            name = row_field(row)
            return bool(name and name in model_fields)

        def filter_field_rows(key: str) -> None:
            rows = out.get(key)
            if isinstance(rows, list):
                out[key] = [row for row in rows if row_known(row)]

        def filter_optional_field_rows(key: str) -> None:
            rows = out.get(key)
            if not isinstance(rows, list):
                return
            filtered = []
            for row in rows:
                if isinstance(row, str):
                    if row_known(row):
                        filtered.append(row)
                elif isinstance(row, dict):
                    field_name = simple_field(row.get("field"))
                    if field_name and field_name not in model_fields:
                        continue
                    filtered.append(row)
            out[key] = filtered

        def sanitize_slot_dict(key: str) -> None:
            value = out.get(key)
            if not isinstance(value, dict):
                return
            clean = {}
            for slot_key, slot_value in value.items():
                if isinstance(slot_value, str):
                    field_name = simple_field(slot_value)
                    if field_name and field_name in model_fields:
                        clean[slot_key] = slot_value
                elif isinstance(slot_value, list):
                    items = []
                    for item in slot_value:
                        if isinstance(item, str):
                            field_name = simple_field(item)
                            if field_name and field_name in model_fields:
                                items.append(item)
                        elif isinstance(item, dict):
                            field_name = row_field(item)
                            if not field_name or field_name in model_fields:
                                items.append(item)
                    if items:
                        clean[slot_key] = items
                elif isinstance(slot_value, dict):
                    field_name = row_field(slot_value)
                    if not field_name or field_name in model_fields:
                        clean[slot_key] = slot_value
            out[key] = clean

        def sanitize_layout_nodes(nodes) -> list:
            if not isinstance(nodes, list):
                return []
            clean = []
            for item in nodes:
                if not isinstance(item, dict):
                    continue
                row = deepcopy(item)
                node_type = str(row.get("type") or "").strip().lower()
                if node_type == "field" and not row_known(row):
                    continue
                for child_key in ("children", "pages", "tabs", "nodes", "items"):
                    children = row.get(child_key)
                    if isinstance(children, list):
                        row[child_key] = sanitize_layout_nodes(children)
                clean.append(row)
            return clean

        for key in ("fields", "columns", "measures", "dimensions"):
            filter_field_rows(key)
        for key in ("filters", "group_by", "groupBys"):
            filter_optional_field_rows(key)
        for key in (
            "slots",
            "date_slots",
            "resource_slots",
            "color_slots",
            "dependency_slots",
            "activity_type_slots",
            "deadline_slots",
            "assignee_slots",
            "metric_slots",
            "chart_slots",
        ):
            sanitize_slot_dict(key)
        default_group_by = simple_field(out.get("default_group_by"))
        if default_group_by and default_group_by not in model_fields:
            out.pop("default_group_by", None)
        if isinstance(out.get("layout"), list):
            out["layout"] = sanitize_layout_nodes(out.get("layout"))
        return out

    def _apply_form_spec(
        self,
        contract: dict,
        spec: dict,
        model_name: str,
        *,
        preserve_native_members: bool = False,
        permission_only: bool = False,
    ) -> dict:
        assert_configuration_field_usage(spec, self.env[model_name]._fields if model_name in self.env else {})
        native_layout = deepcopy(contract.get("layout"))
        self._apply_view_options(contract, spec, scalar_keys=("title",), dict_keys=("defaults", "context", "domain"))
        semantic_surface = self._is_entry_semantic_surface(spec) or self._is_native_semantic_surface(spec)
        if (
            isinstance(spec.get("layout"), list)
            and not semantic_surface
            and not preserve_native_members
        ):
            contract["layout"] = deepcopy(spec.get("layout") or [])
        rows = self._normalized_rows(spec.get("fields") or spec.get("field_slots"))
        if rows:
            fields_meta = self.env[model_name].fields_get() if model_name in self.env else {}
            # Stored display copies mirror a canonical field's presentation.
            # They stay available to list projections and the API, but must
            # never be appended into the form body by the union completion
            # below, otherwise the same business fact renders twice.
            display_copies = self._display_copy_field_names(model_name)
            # A configuration is an editing surface, so it may still carry a
            # field the platform already declared non-presentable (the mail
            # counters and other tracking plumbing).  The platform declares
            # those names once, in the core, and this union consumes that
            # declaration instead of guessing from a model name or a field
            # suffix.  The native structure stays authoritative for everything
            # an arch already carries: this filter only stops the union from
            # appending a plumbing field the business body never presented.
            effective = {
                row["name"]: row
                for row in rows
                if row.get("name") in fields_meta
                and row["name"] not in display_copies
                and row["name"] not in LOWCODE_NON_PRESENTABLE_FIELD_NAMES
            }
            if effective:
                hidden = {name for name, row in effective.items() if row.get("visible") is False}
                if semantic_surface:
                    # An entry semantic surface is a sparse product annotation
                    # over the effective Odoo view.  It must never replace the
                    # parsed native tree or manufacture missing field nodes.
                    contract["layout"] = deepcopy(native_layout) if isinstance(native_layout, list) else []
                layout = contract.get("layout")
                if isinstance(layout, list):
                    contract["layout"] = self._apply_node_field_rules(layout, effective, hidden, preserve_hidden_nodes=permission_only)
                    if not semantic_surface and not preserve_native_members:
                        self._sort_form_field_nodes(contract["layout"], effective)
                        self._append_missing_form_fields(contract["layout"], effective, fields_meta)
                field_modifiers = contract.get("field_modifiers")
                if isinstance(field_modifiers, dict) and not permission_only:
                    for name in hidden:
                        field_modifiers.pop(name, None)
                    contract["field_modifiers"] = field_modifiers
        if not preserve_native_members:
            self._apply_action_slots(contract, spec, default_key="header_buttons")
        return contract

    def _merge_semantic_surface_with_native_subordinates(
        self,
        semantic_layout: list[dict[str, Any]],
        native_layout: Any,
        *,
        configured_fields: set[str],
        fields_meta: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """Retain native subordinate capabilities without a second root form.

        Product sections own the primary task sequence.  Native header,
        button-box, notebook and chatter containers remain authoritative for
        actions, relations and collaboration.  Unconfigured x2many facts are
        retained in one subordinate relation group.
        """
        subordinate_types = {"header", "statusbar", "button_box", "notebook", "attachment", "chatter"}
        preserved: list[dict[str, Any]] = []
        relation_fields: list[dict[str, Any]] = []
        seen_relations: set[str] = set()

        def prune_subordinate(node: dict[str, Any], *, preserve_functional_fields: bool = False) -> dict[str, Any] | None:
            row = deepcopy(node)
            node_type = str(row.get("type") or row.get("kind") or "").strip().lower()
            preserve_functional_fields = preserve_functional_fields or node_type in {"header", "statusbar", "button_box"}
            if node_type == "field":
                name = str(row.get("name") or row.get("field") or "").strip()
                return None if name and name in configured_fields and not preserve_functional_fields else row
            child_keys = ("children", "pages", "tabs", "nodes", "items")
            had_children = False
            for key in child_keys:
                children = row.get(key)
                if not isinstance(children, list):
                    continue
                had_children = True
                row[key] = [
                    cleaned
                    for child in children
                    if isinstance(child, dict)
                    for cleaned in [prune_subordinate(child, preserve_functional_fields=preserve_functional_fields)]
                    if cleaned is not None
                ]
            if node_type in {"notebook", "page", "group", "sheet"} and had_children:
                if not any(row.get(key) for key in child_keys if isinstance(row.get(key), list)):
                    return None
            return row

        def visit(nodes: Any) -> None:
            for item in nodes if isinstance(nodes, list) else []:
                if not isinstance(item, dict):
                    continue
                node_type = str(item.get("type") or item.get("kind") or "").strip().lower()
                if node_type in subordinate_types:
                    cleaned = prune_subordinate(item)
                    if cleaned is not None:
                        preserved.append(cleaned)
                    continue
                if node_type == "field":
                    name = str(item.get("name") or item.get("field") or "").strip()
                    field_type = str((fields_meta.get(name) or {}).get("type") or "").strip()
                    if name and name not in configured_fields and name not in seen_relations and field_type in {"one2many", "many2many"}:
                        seen_relations.add(name)
                        relation_fields.append(deepcopy(item))
                    continue
                for key in ("children", "pages", "tabs", "nodes", "items"):
                    visit(item.get(key))

        visit(native_layout)
        if relation_fields:
            preserved.append({
                "type": "group",
                "name": "native_subordinate_relations",
                "string": "关联明细",
                "label": "关联明细",
                "collapsible": True,
                "collapsed_by_default": True,
                "children": relation_fields,
                "sourceAuthority": {
                    "kind": "odoo_native_view_subordinate_structure",
                    "projection_only": True,
                    "no_business_fact_authority": True,
                },
            })
        return [*preserved[:1], *semantic_layout, *preserved[1:]] if preserved and str(preserved[0].get("type") or "").lower() == "header" else [*semantic_layout, *preserved]

    def _native_relation_field_names(self, nodes: Any, fields_meta: dict[str, Any]) -> set[str]:
        relation_names: set[str] = set()
        for item in nodes if isinstance(nodes, list) else []:
            if not isinstance(item, dict):
                continue
            node_type = str(item.get("type") or item.get("kind") or "").strip().lower()
            if node_type == "field":
                name = str(item.get("name") or item.get("field") or "").strip()
                field_type = str((fields_meta.get(name) or {}).get("type") or "").strip()
                if name and field_type in {"one2many", "many2many"}:
                    relation_names.add(name)
            for key in ("children", "pages", "tabs", "nodes", "items"):
                relation_names.update(self._native_relation_field_names(item.get(key), fields_meta))
        return relation_names

    def _prune_layout_fields(self, nodes: Any, excluded_fields: set[str]) -> list[dict[str, Any]]:
        cleaned: list[dict[str, Any]] = []
        for item in nodes if isinstance(nodes, list) else []:
            if not isinstance(item, dict):
                continue
            row = deepcopy(item)
            node_type = str(row.get("type") or row.get("kind") or "").strip().lower()
            if node_type == "field":
                name = str(row.get("name") or row.get("field") or "").strip()
                if name in excluded_fields:
                    continue
            child_keys = ("children", "pages", "tabs", "nodes", "items")
            had_children = False
            for key in child_keys:
                children = row.get(key)
                if isinstance(children, list):
                    had_children = True
                    row[key] = self._prune_layout_fields(children, excluded_fields)
            if node_type in {"notebook", "page", "group", "sheet"} and had_children:
                if not any(row.get(key) for key in child_keys if isinstance(row.get(key), list)):
                    continue
            cleaned.append(row)
        return cleaned

    def _layout_field_names(self, nodes: Any) -> set[str]:
        names: set[str] = set()
        for item in nodes if isinstance(nodes, list) else []:
            if not isinstance(item, dict):
                continue
            node_type = str(item.get("type") or item.get("kind") or "").strip().lower()
            if node_type == "field":
                name = str(item.get("name") or item.get("field") or "").strip()
                if name:
                    names.add(name)
            for key in ("children", "pages", "tabs", "nodes", "items"):
                names.update(self._layout_field_names(item.get(key)))
        return names

    def _is_entry_semantic_surface(self, spec: dict) -> bool:
        mode = str(spec.get("composition_mode") or spec.get("compositionMode") or "").strip()
        return mode in {"entry_semantic_surface", "semantic_entry_surface"}

    def _is_native_semantic_surface(self, spec: dict) -> bool:
        mode = str(spec.get("composition_mode") or spec.get("compositionMode") or "").strip()
        return mode in {"native_semantic_surface", "semantic_native_surface"}

    def _entry_semantic_surface_layout(self, effective: dict[str, dict[str, Any]], spec: dict, fields_meta: dict) -> list:
        sections = spec.get("sections") if isinstance(spec.get("sections"), list) else []
        emitted: set[str] = set()
        layout: list[dict[str, Any]] = []

        def section_fields(section: dict) -> list[str]:
            declared = [
                str(name or "").strip()
                for name in (section.get("fields") if isinstance(section.get("fields"), list) else [])
                if str(name or "").strip()
            ]
            if declared:
                return [name for name in declared if name in effective and effective[name].get("visible") is not False]
            title = str(section.get("title") or section.get("label") or section.get("name") or "").strip()
            return [
                name
                for name, row in sorted(effective.items(), key=lambda item: (item[1].get("sequence") or 100, item[0]))
                if row.get("visible") is not False and str(row.get("group_title") or "").strip() == title
            ]

        for section in sorted(
            [row for row in sections if isinstance(row, dict)],
            key=lambda row: (int(row.get("sequence") or 100), str(row.get("title") or row.get("label") or row.get("name") or "")),
        ):
            title = str(section.get("title") or section.get("label") or section.get("name") or "").strip()
            names = [name for name in section_fields(section) if name not in emitted]
            if not title or not names:
                continue
            emitted.update(names)
            layout.append({
                "type": "group",
                "string": title,
                "label": title,
                **({"columns": section.get("columns")} if section.get("columns") else {}),
                "children": [self._form_field_node(name, effective[name], fields_meta) for name in names],
            })

        remaining = [
            name
            for name, row in sorted(effective.items(), key=lambda item: (item[1].get("sequence") or 100, item[0]))
            if row.get("visible") is not False and name not in emitted
        ]
        if remaining:
            layout.append({
                "type": "group",
                "string": "业务配置字段",
                "label": "业务配置字段",
                "children": [self._form_field_node(name, effective[name], fields_meta) for name in remaining],
            })
        return layout

    def _apply_list_spec(self, contract: dict, spec: dict) -> dict:
        self._apply_view_options(
            contract,
            spec,
            scalar_keys=("order", "default_order", "page_size"),
            list_keys=("row_classes",),
            dict_keys=("defaults", "context", "domain"),
        )
        rows = self._normalized_rows(spec.get("columns") or spec.get("fields"))
        if not rows:
            return contract
        visible_names = [row["name"] for row in rows if row.get("visible") is not False]
        if visible_names:
            existing = contract.get("columns")
            if isinstance(existing, list):
                existing_names = [self._column_name(row) for row in existing]
                tail = [name for name in existing_names if name and name not in set(row["name"] for row in rows)]
                contract["columns"] = visible_names + tail
            else:
                contract["columns"] = visible_names
        schema = contract.get("columns_schema")
        if isinstance(schema, list):
            by_name = {self._column_name(row): dict(row) for row in schema if self._column_name(row)}
            hidden_names = {row["name"] for row in rows if row.get("visible") is False}
            ordered = []
            for row in rows:
                if row.get("visible") is False:
                    continue
                col = by_name.get(row["name"], {"name": row["name"]})
                self._apply_column_display_policy(col, row)
                ordered.append(col)
            used = {self._column_name(row) for row in ordered}
            ordered.extend(
                dict(row)
                for row in schema
                if self._column_name(row) not in used and self._column_name(row) not in hidden_names
            )
            contract["columns_schema"] = ordered
        self._apply_action_slots(contract, spec, default_key="row_actions")
        return contract

    def _apply_search_spec(self, contract: dict, spec: dict) -> dict:
        search = contract.get("search") if isinstance(contract.get("search"), dict) else {}
        self._apply_view_options(search, spec, dict_keys=("defaults", "context", "domain"))
        filters = spec.get("filters")
        group_by = spec.get("group_by") or spec.get("groupBys")
        if isinstance(filters, list):
            search["filters"] = self._ordered_search_filters(filters)
        if isinstance(group_by, list):
            search["group_by"] = self._ordered_display_rows(group_by, field_key="field")
        self._apply_action_slots(search, spec, default_key="actions")
        contract["search"] = search
        return contract

    def _apply_analysis_spec(self, contract: dict, spec: dict, view_type: str) -> dict:
        key = "pivot" if view_type == "pivot" else "graph"
        node = contract.get(key) if isinstance(contract.get(key), dict) else {}
        self._apply_view_options(
            node,
            spec,
            scalar_keys=("order", "type", "measure", "dimension"),
            dict_keys=("context", "domain"),
        )
        for target_key in ("measures", "dimensions"):
            value = spec.get(target_key)
            if isinstance(value, list):
                node[target_key] = self._ordered_display_rows(value)
        for target_key in ("defaults", "chart_policy"):
            value = spec.get(target_key)
            if isinstance(value, dict):
                node[target_key] = deepcopy(value)
        self._apply_action_slots(node, spec, default_key="actions")
        contract[key] = node
        return contract

    def _apply_generic_spec(self, contract: dict, spec: dict, view_type: str) -> dict:
        node = contract.get(view_type) if isinstance(contract.get(view_type), dict) else {}
        self._apply_view_options(
            node,
            spec,
            scalar_keys=("title", "default_group_by", "page_size", "quick_create"),
            list_keys=("cards", "kpis", "row_classes"),
            dict_keys=("defaults", "context", "domain"),
        )
        for key in (
            "slots",
            "date_slots",
            "resource_slots",
            "color_slots",
            "dependency_slots",
            "activity_type_slots",
            "deadline_slots",
            "assignee_slots",
            "metric_slots",
            "chart_slots",
            "navigation_slots",
        ):
            value = spec.get(key)
            if isinstance(value, dict):
                node[key] = deepcopy(value)
        rows = self._normalized_rows(spec.get("fields"))
        if rows:
            effective = {row["name"]: row for row in rows}
            hidden = {name for name, row in effective.items() if row.get("visible") is False}
            node["fields"] = [self._display_row(row) for row in rows if row.get("visible") is not False]
            for key in (
                "slots",
                "date_slots",
                "resource_slots",
                "color_slots",
                "dependency_slots",
                "activity_type_slots",
                "deadline_slots",
                "assignee_slots",
                "metric_slots",
                "chart_slots",
            ):
                if isinstance(node.get(key), dict):
                    node[key] = self._order_slot_fields(node[key], effective, hidden)
        for key in ("actions", "quick_actions"):
            value = spec.get(key)
            if isinstance(value, list):
                node[key] = self._ordered_display_rows(value, field_key="field")
        for key in ("cards", "kpis"):
            value = node.get(key)
            if isinstance(value, list):
                node[key] = self._ordered_display_rows(value, field_key="field")
        if node:
            contract[view_type] = node
            for key in (
                "fields",
                "slots",
                "actions",
                "quick_actions",
                "cards",
                "kpis",
                "kanban_profile",
                "date_slots",
                "resource_slots",
                "color_slots",
                "dependency_slots",
                "activity_type_slots",
                "deadline_slots",
                "assignee_slots",
                "metric_slots",
                "chart_slots",
                "navigation_slots",
            ):
                if key in node:
                    contract[key] = deepcopy(node[key])
        return contract

    def _apply_view_options(
        self,
        node: dict,
        spec: dict,
        *,
        scalar_keys: tuple[str, ...] = (),
        list_keys: tuple[str, ...] = (),
        dict_keys: tuple[str, ...] = (),
    ) -> None:
        for key in scalar_keys:
            value = spec.get(key)
            if isinstance(value, (str, int, float, bool)) and value != "":
                node[key] = value
        for key in list_keys:
            value = spec.get(key)
            if isinstance(value, list):
                node[key] = deepcopy(value)
        for key in dict_keys:
            value = spec.get(key)
            if isinstance(value, dict):
                node[key] = deepcopy(value)

    def _apply_action_slots(self, node: dict, spec: dict, *, default_key: str) -> None:
        actions = spec.get("actions")
        if isinstance(actions, list):
            node[default_key] = [dict(row) for row in actions if isinstance(row, dict)]
        action_slots = spec.get("action_slots")
        if isinstance(action_slots, dict):
            for key, value in action_slots.items():
                if isinstance(value, list):
                    node[str(key)] = [dict(row) for row in value if isinstance(row, dict)]

    def _normalized_rows(self, rows: Any) -> list[dict[str, Any]]:
        if not isinstance(rows, list):
            return []
        normalized = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or row.get("field") or row.get("field_name") or "").strip()
            if not name:
                continue
            visible = row.get("visible")
            if isinstance(visible, str):
                visible = visible.strip().lower() not in {"0", "false", "no", "hide", "hidden"}
            normalized.append({
                "name": name,
                "label": str(row.get("label") or row.get("string") or row.get("display_label") or "").strip(),
                "visible": visible if isinstance(visible, bool) else None,
                "sequence": int(row.get("sequence") or row.get("order") or 100),
                "readonly": self._optional_bool(row.get("readonly")),
                "required": self._optional_bool(row.get("required")),
                "help": str(row.get("help") or "").strip(),
                "widget": str(row.get("widget") or "").strip(),
                "width": str(row.get("width") or "").strip(),
                "class": str(row.get("class") or row.get("className") or "").strip(),
                "group_title": str(row.get("group_title") or row.get("groupTitle") or "").strip(),
            })
        return sorted(normalized, key=lambda item: (item["sequence"], item["name"]))

    def _optional_bool(self, raw: Any):
        if isinstance(raw, bool):
            return raw
        if isinstance(raw, str):
            value = raw.strip().lower()
            if value in {"1", "true", "yes", "on", "required", "readonly"}:
                return True
            if value in {"0", "false", "no", "off"}:
                return False
        return None

    def _ordered_display_rows(self, rows: Any, *, field_key: str = "name") -> list:
        if not isinstance(rows, list):
            return []
        normalized = []
        for index, row in enumerate(rows):
            if isinstance(row, str):
                name = row.strip()
                if name:
                    normalized.append({
                        "_raw_string": True,
                        "name": name,
                        field_key: name,
                        "sequence": 100 + index,
                    })
                continue
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or row.get("field") or row.get("field_name") or "").strip()
            if not name and field_key != "name":
                name = str(row.get(field_key) or "").strip()
            if not name and not row.get("label") and not row.get("string"):
                continue
            out = dict(row)
            if name:
                out["name"] = str(out.get("name") or name).strip()
                out[field_key] = str(out.get(field_key) or name).strip()
            out["sequence"] = int(out.get("sequence") or out.get("order") or 100 + index)
            normalized.append(out)
        normalized.sort(key=lambda item: (int(item.get("sequence") or 100), str(item.get("name") or item.get(field_key) or "")))
        return [self._display_row(row) for row in normalized if row.get("visible") is not False]

    def _ordered_search_filters(self, rows: Any) -> list:
        filters = self._ordered_display_rows(rows, field_key="field")
        out = []
        for row in filters:
            if not isinstance(row, dict):
                continue
            key = str(row.get("key") or row.get("name") or row.get("field") or "").strip()
            if key:
                row["key"] = key
                row.setdefault("name", key)
            out.append(row)
        return out

    def _display_row(self, row: dict) -> dict | str:
        name = str(row.get("name") or row.get("field") or row.get("field_name") or "").strip()
        if row.get("_raw_string"):
            return name
        out = {
            key: value
            for key, value in row.items()
            if key not in {"_raw_string"} and value not in (None, "")
        }
        label = str(out.get("label") or out.get("string") or out.get("display_label") or "").strip()
        if label:
            out["label"] = label
            out.setdefault("string", label)
        if name:
            out["name"] = name
        return out

    def _order_slot_fields(self, slots: dict, effective: dict[str, dict[str, Any]], hidden: set[str]) -> dict:
        ordered = {}

        def field_name(value) -> str:
            if isinstance(value, str):
                return value.strip()
            if isinstance(value, dict):
                return str(value.get("name") or value.get("field") or value.get("field_name") or "").strip()
            return ""

        def sort_key(value) -> tuple[int, str]:
            name = field_name(value)
            if name in effective:
                return int(effective[name].get("sequence") or 100), name
            return 10000, name

        for key, value in slots.items():
            if isinstance(value, str):
                if value.strip() not in hidden:
                    ordered[key] = value
            elif isinstance(value, list):
                clean = [item for item in value if field_name(item) not in hidden]
                ordered[key] = sorted(clean, key=sort_key)
            elif isinstance(value, dict):
                name = field_name(value)
                if not name or name not in hidden:
                    ordered[key] = value
        return ordered

    def _apply_field_display_policy(self, node: dict, policy: dict) -> None:
        label = policy.get("label")
        if label:
            node["string"] = label
            node["label"] = label
        field_info = node.get("fieldInfo") if isinstance(node.get("fieldInfo"), dict) else {}
        native_restrictions = {
            key: any(carrier.get(key) not in (None, False, 0, "", "0", "false", "False", [], {})
                     for carrier in (node, field_info,
                                     node.get("attributes") or {}, node.get("modifiers") or {})
                     if isinstance(carrier, dict))
            for key in ("readonly", "required")
        }
        for key in ("readonly", "required"):
            if isinstance(policy.get(key), bool) and (policy[key] or not native_restrictions[key]):
                node[key] = bool(policy[key])
        for key in ("help", "widget", "class"):
            if policy.get(key):
                node[key] = policy[key]
        field_info = node.get("fieldInfo")
        if isinstance(field_info, dict):
            if label:
                field_info["label"] = label
                field_info["string"] = label
            for key in ("readonly", "required"):
                if isinstance(policy.get(key), bool) and (policy[key] or not native_restrictions[key]):
                    field_info[key] = bool(policy[key])
            for key in ("help", "widget"):
                if policy.get(key):
                    field_info[key] = policy[key]

    def _apply_column_display_policy(self, col: dict, policy: dict) -> None:
        if policy.get("visible") is True:
            col["optional"] = "show"
        label = policy.get("label")
        if label:
            col["label"] = label
            col["string"] = label
        for key in ("readonly", "required"):
            if isinstance(policy.get(key), bool):
                col[key] = bool(policy[key])
        for key in ("help", "widget", "width", "class"):
            if policy.get(key):
                col[key] = policy[key]

    def _apply_node_field_rules(self, nodes: list, effective: dict[str, dict[str, Any]], hidden: set[str], *, preserve_hidden_nodes: bool = False) -> list:
        result = []
        for raw in nodes:
            if not isinstance(raw, dict):
                continue
            node = dict(raw)
            if str(node.get("type") or "").strip().lower() == "field":
                name = str(node.get("name") or "").strip()
                if name in hidden:
                    if not preserve_hidden_nodes:
                        continue
                    node["visible"] = False
                    node["invisible"] = True
                    node["modifiers"] = {**(node.get("modifiers") or {}), "invisible": True}
                if name in effective:
                    self._apply_field_display_policy(node, effective[name])
            for child_key in ("children", "pages", "tabs", "nodes", "items"):
                children = node.get(child_key)
                if isinstance(children, list):
                    node[child_key] = self._apply_node_field_rules(children, effective, hidden, preserve_hidden_nodes=preserve_hidden_nodes)
            result.append(node)
        return result

    def _sort_form_field_nodes(self, nodes: list, effective: dict[str, dict[str, Any]]) -> None:
        for node in nodes:
            if not isinstance(node, dict):
                continue
            for child_key in ("children", "pages", "tabs", "nodes", "items"):
                children = node.get(child_key)
                if isinstance(children, list):
                    self._sort_form_field_nodes(children, effective)
        nodes.sort(key=lambda node: self._node_sort_key(node, effective))

    def _append_missing_form_fields(self, layout: list, effective: dict[str, dict[str, Any]], fields_meta: dict) -> None:
        existing = set()

        def collect(nodes: list) -> None:
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                if str(node.get("type") or "").strip().lower() == "field":
                    name = str(node.get("name") or "").strip()
                    if name:
                        existing.add(name)
                for key in ("children", "pages", "tabs", "nodes", "items"):
                    children = node.get(key)
                    if isinstance(children, list):
                        collect(children)

        collect(layout)
        missing = [name for name, row in effective.items() if row.get("visible") is not False and name not in existing]
        if not missing:
            return
        target = self._find_sheet(layout)
        parent = target.setdefault("children", []) if target is not None else layout
        grouped: dict[str, list[str]] = {}
        for name in missing:
            group_title = str(effective[name].get("group_title") or "").strip()
            grouped.setdefault(group_title, []).append(name)

        for group_title, names in grouped.items():
            names = sorted(names, key=lambda value: (effective[value].get("sequence") or 100, value))
            group = self._find_group_by_title(parent, group_title) if group_title else None
            if group is None:
                group = {
                    "type": "group",
                    "name": self._missing_fields_group_name(group_title),
                    **({"string": group_title, "label": group_title} if group_title else {}),
                    "children": [],
                }
                parent.append(group)
            children = group.setdefault("children", [])
            if not isinstance(children, list):
                children = []
                group["children"] = children
            children.extend(self._form_field_node(name, effective[name], fields_meta) for name in names)

    def _form_field_node(self, name: str, row: dict[str, Any], fields_meta: dict) -> dict:
        label = row.get("label") or fields_meta.get(name, {}).get("string") or name
        return {
            "type": "field",
            "name": name,
            "fieldInfo": {
                "name": name,
                "label": label,
                "type": fields_meta.get(name, {}).get("type") or "char",
            },
            **({"string": row["label"], "label": row["label"]} if row.get("label") else {}),
            **({"readonly": bool(row["readonly"])} if isinstance(row.get("readonly"), bool) else {}),
            **({"required": bool(row["required"])} if isinstance(row.get("required"), bool) else {}),
            **({"help": row["help"]} if row.get("help") else {}),
            **({"widget": row["widget"]} if row.get("widget") else {}),
            **({"class": row["class"]} if row.get("class") else {}),
        }

    def _missing_fields_group_name(self, group_title: str) -> str:
        if not group_title:
            return "business_config_orchestration_fields"
        suffix = "".join(char.lower() if char.isalnum() else "_" for char in group_title).strip("_")
        return f"business_config_orchestration_{suffix or 'fields'}"

    def _find_group_by_title(self, nodes: list, group_title: str) -> dict | None:
        target = str(group_title or "").strip()
        if not target:
            return None
        for node in nodes:
            if not isinstance(node, dict):
                continue
            node_type = str(node.get("type") or "").strip().lower()
            title = str(node.get("string") or node.get("label") or node.get("title") or "").strip()
            if node_type == "group" and title == target:
                return node
            for key in ("children", "pages", "tabs", "nodes", "items"):
                children = node.get(key)
                if isinstance(children, list):
                    found = self._find_group_by_title(children, target)
                    if found is not None:
                        return found
        return None

    def _find_sheet(self, nodes: list) -> dict | None:
        for node in nodes:
            if not isinstance(node, dict):
                continue
            if str(node.get("type") or "").strip().lower() == "sheet":
                return node
            for key in ("children", "pages", "tabs", "nodes", "items"):
                children = node.get(key)
                if isinstance(children, list):
                    found = self._find_sheet(children)
                    if found is not None:
                        return found
        return None

    def _node_sort_key(self, node: dict, effective: dict[str, dict[str, Any]]) -> tuple[int, str]:
        if isinstance(node, dict) and str(node.get("type") or "").strip().lower() == "field":
            name = str(node.get("name") or "").strip()
            if name in effective:
                return int(effective[name].get("sequence") or 100), name
        return 10000, str(node.get("name") or node.get("type") or "")

    def _column_name(self, row: Any) -> str:
        if isinstance(row, str):
            return row
        if isinstance(row, dict):
            return str(row.get("name") or row.get("field") or "").strip()
        return ""
