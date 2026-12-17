# -*- coding: utf-8 -*-
from __future__ import annotations

from ast import literal_eval
from types import SimpleNamespace

from odoo import api, models

from .approval_reviewer_guard import _company_group_reviewers


class ScApprovalConfigurationDiagnostic(models.AbstractModel):
    _name = "sc.approval.configuration.diagnostic"
    _description = "企业审批配置只读诊断"

    @api.model
    def _role_sources_by_scope(self, Policy, company, runtime_cache=None):
        cache_key = ("role_sources", company.id)
        if runtime_cache is not None and cache_key in runtime_cache:
            return runtime_cache[cache_key]
        groups = {
            scope_key: Policy._group_for_approval_scope(scope_key)
            for scope_key in Policy.APPROVAL_SCOPE_GROUP_XMLIDS
        }
        sources = {scope_key: [] for scope_key in groups}
        roles = self.env["sc.business.role"].sudo().with_context(
            active_test=False,
        ).search([
            ("company_id", "=", company.id),
            ("state", "=", "enabled"),
        ], order="sequence, id")
        for role in roles:
            version = role.current_version_id
            snapshot = version.authority_snapshot if version else {}
            xmlids = set()
            for key in (
                "group_xmlids",
                "identity_group_xmlids",
                "capability_group_xmlids",
            ):
                xmlids.update(snapshot.get(key) or [])
            roots = self.env["res.groups"].sudo().browse()
            for xmlid in sorted(xmlids):
                root = self.env.ref(xmlid, raise_if_not_found=False)
                if root:
                    roots |= root
            if not roots:
                continue
            closure = roots | roots.trans_implied_ids
            for scope_key, group in groups.items():
                if not group or group not in closure:
                    continue
                sources[scope_key].append({
                    "role_code": str(role.code or ""),
                    "label": str(role.name or role.code or ""),
                })
        if runtime_cache is not None:
            runtime_cache[cache_key] = sources
        return sources

    @api.model
    def _scope_facts(self, Policy, company, runtime_cache=None):
        cache_key = ("scope_facts", company.id)
        if runtime_cache is not None and cache_key in runtime_cache:
            return runtime_cache[cache_key]
        role_sources_by_scope = self._role_sources_by_scope(
            Policy,
            company,
            runtime_cache,
        )
        facts = []
        for scope_key, group_xmlid in sorted(
            Policy.APPROVAL_SCOPE_GROUP_XMLIDS.items()
        ):
            group = Policy._group_for_approval_scope(scope_key)
            company_users = _company_group_reviewers(group, company)
            dynamic = scope_key == "project_manager"
            facts.append({
                "scope_key": scope_key,
                "scope_label": Policy.APPROVAL_SCOPE_LABELS[scope_key],
                "group_xmlid": group_xmlid,
                "company_user_count": len(company_users),
                "effective_user_count": (
                    None if dynamic else len(company_users)
                ),
                "qualified_pool_count": len(company_users),
                "resolution_mode": (
                    "project_owner_runtime" if dynamic else "company_group"
                ),
                "applicant_dependent": True,
                "role_sources": role_sources_by_scope.get(scope_key, []),
                "available": bool(company_users),
                "user_ids": company_users.ids,
            })
        if runtime_cache is not None:
            runtime_cache[cache_key] = facts
        return facts

    @api.model
    def _company_internal_users(self, company, runtime_cache=None):
        cache_key = ("company_internal_users", company.id)
        if runtime_cache is not None and cache_key in runtime_cache:
            return runtime_cache[cache_key]
        users = self.env["res.users"].sudo().with_context(
            active_test=False,
        ).search([
            ("active", "=", True),
            ("share", "=", False),
            ("company_ids", "in", [company.id]),
        ])
        if runtime_cache is not None:
            runtime_cache[cache_key] = users
        return users

    @api.model
    def _company_applicant_scope(
        self,
        company,
        model,
        runtime_cache=None,
    ):
        """Return known and unconfirmed applicant scopes for one model.

        External/share accounts cannot submit internal construction documents.
        Internal company users without native read access are excluded by the
        existing ACL authority. Other business-specific submit checks remain a
        runtime decision. An ACL probe exception is neither proof of access nor
        proof of denial, so those users remain in a separate unconfirmed set.
        """
        cache_key = ("company_applicant_scope", company.id, model)
        if runtime_cache is not None and cache_key in runtime_cache:
            return runtime_cache[cache_key]
        internal_users = self._company_internal_users(
            company,
            runtime_cache,
        )
        eligible = self.env["res.users"].sudo().browse()
        unknown = self.env["res.users"].sudo().browse()
        if not model or model not in self.env:
            unknown = internal_users
        else:
            for user in internal_users:
                user_env = self.env(
                    user=user.id,
                    context={
                        **self.env.context,
                        "allowed_company_ids": [company.id],
                        "company_id": company.id,
                    },
                )
                try:
                    has_read = bool(
                        user_env[model].check_access_rights(
                            "read",
                            raise_exception=False,
                        )
                    )
                except Exception:
                    unknown |= user
                    continue
                if has_read:
                    eligible |= user
        scope = {
            "eligible": eligible,
            "unknown": unknown,
        }
        if runtime_cache is not None:
            runtime_cache[cache_key] = scope
        return scope

    @api.model
    def _in_flight_reviews(self, company, runtime_cache=None, model=None):
        cache_key = ("in_flight_reviews", company.id)
        if runtime_cache is not None and cache_key in runtime_cache:
            reviews = runtime_cache[cache_key]
        else:
            reviews = self.env["tier.review"].sudo().search([
                ("company_id", "in", [company.id, False]),
                ("status", "in", ["waiting", "pending"]),
            ])
            if runtime_cache is not None:
                runtime_cache[cache_key] = reviews
        return (
            reviews.filtered(lambda row: row.model == model)
            if model
            else reviews
        )

    @api.model
    def prepare_runtime_cache(self, company):
        """Build request-local fact caches shared by multi-rule diagnosis."""
        cache = {}
        self._company_internal_users(company, cache)
        self._in_flight_reviews(company, cache)
        return cache

    @api.model
    def _normalize_steps(self, Policy, model, steps):
        normalized = []
        for index, step in enumerate(steps or [], start=1):
            scope_key = str(
                step.get("approval_scope_key") or ""
            ).strip()
            group = Policy._group_for_approval_scope(scope_key)
            normalized.append(SimpleNamespace(
                id=int(step.get("id") or 0),
                name=str(step.get("name") or "").strip(),
                approval_scope_key=scope_key,
                approve_group_id=group,
                active=bool(step.get("active")),
                amount_min=step.get("amount_min") or False,
                amount_max=step.get("amount_max") or False,
                sequence=int(step.get("sequence") or index * 10),
                index=int(step.get("index") or index),
            ))
        return sorted(
            normalized,
            key=lambda step: (step.sequence, step.id or 0, step.index),
        )

    @api.model
    def _amount_domain_matches(self, domain_text, amount):
        domain = literal_eval(domain_text or "[]")
        for _field_name, operator, threshold in domain:
            if operator == ">=" and amount < threshold:
                return False
            if operator == "<=" and amount > threshold:
                return False
        return True

    @api.model
    def _amount_segments(self, Policy, model, active_steps):
        authority = Policy._amount_condition_authority(model)
        if not authority["supported"]:
            return authority, [{
                "label": "不适用",
                "sample": None,
            }]
        boundaries = {0.0}
        for step in active_steps:
            if step.amount_min:
                boundaries.add(float(step.amount_min))
            if step.amount_max:
                boundaries.add(float(step.amount_max))
        points = sorted(boundaries)
        segments = []
        for index, point in enumerate(points):
            segments.append({
                "label": "金额 = %g" % point,
                "sample": point,
            })
            if index + 1 >= len(points):
                continue
            next_point = points[index + 1]
            if next_point > point:
                segments.append({
                    "label": "%g < 金额 < %g" % (point, next_point),
                    "sample": (point + next_point) / 2.0,
                })
        last_point = points[-1]
        segments.append({
            "label": "金额 > %g" % last_point,
            "sample": last_point + 1.0,
        })
        return authority, segments

    @api.model
    def _adjacent_reviewer_outcome(
        self,
        runs,
        company,
        model,
        runtime_cache=None,
    ):
        """Classify adjacent exhaustion without treating a dynamic pool as assigned.

        The runtime stores every eligible reviewer for a company-scoped step,
        but a project-owner step stores only the current project's owner and
        every step excludes the requester.  Enumerate those context dimensions
        so a chain is blocked only when no valid applicant/project-owner
        combination can execute it.  Mixed outcomes remain runtime-dependent.
        """
        internal_users = self._company_internal_users(
            company,
            runtime_cache,
        )
        applicant_scope = self._company_applicant_scope(
            company,
            model,
            runtime_cache,
        )
        all_user_ids = set(internal_users.ids)
        applicant_ids = set(applicant_scope["eligible"].ids)
        unknown_ids = set(applicant_scope["unknown"].ids)
        if not applicant_ids:
            return (
                "runtime_dependent"
                if unknown_ids
                else "applicant_exhausted"
            )
        pool_ids = {
            user_id
            for run in runs
            for user_id in run["pool_ids"]
        }
        requester_ids = sorted(pool_ids & applicant_ids)
        if applicant_ids - pool_ids or not requester_ids:
            # One value represents every requester outside every reviewer pool.
            requester_ids.append(0)
        dynamic_pools = sorted({
            user_id
            for run in runs
            if run["resolution_mode"] == "project_owner_runtime"
            for user_id in run["pool_ids"]
        })
        dynamic_pool_ids = set(dynamic_pools)
        owner_ids = list(dynamic_pools)
        if dynamic_pools and (all_user_ids - dynamic_pool_ids):
            # One value represents every current project owner outside the
            # project-manager qualification pool.
            owner_ids.append(0)
        elif not dynamic_pools:
            owner_ids = [0]

        saw_success = False
        saw_adjacent_failure = False
        saw_applicant_failure = False
        saw_owner_dependency = False
        for requester_id in requester_ids:
            for owner_id in owner_ids:
                previous_ids = set()
                context_valid = True
                context_executable = True
                for run in runs:
                    candidates = set(run["pool_ids"])
                    if requester_id:
                        candidates.discard(requester_id)
                    if run["resolution_mode"] == "project_owner_runtime":
                        if owner_id not in candidates:
                            if owner_id and owner_id in run["pool_ids"]:
                                saw_applicant_failure = True
                            else:
                                saw_owner_dependency = True
                            context_valid = False
                            break
                        candidates = {owner_id}
                    if not candidates:
                        saw_applicant_failure = True
                        context_valid = False
                        break
                    available_ids = candidates - previous_ids
                    if not available_ids:
                        saw_adjacent_failure = True
                        context_executable = False
                        break
                    previous_ids = available_ids
                if context_valid and context_executable:
                    saw_success = True
                    if saw_adjacent_failure or saw_applicant_failure:
                        return "runtime_dependent"
                elif (
                    saw_success
                    and (saw_adjacent_failure or saw_applicant_failure)
                ):
                    # A complete context and a failing context both exist.
                    return "runtime_dependent"
                elif saw_success and saw_owner_dependency:
                    return "runtime_dependent"
        if saw_success:
            outcome = (
                "safe"
                if not (
                    saw_adjacent_failure
                    or saw_applicant_failure
                    or saw_owner_dependency
                )
                else "runtime_dependent"
            )
        elif saw_adjacent_failure:
            outcome = "exhausted"
        elif saw_applicant_failure:
            outcome = "applicant_exhausted"
        elif saw_owner_dependency:
            outcome = "runtime_dependent"
        else:
            outcome = "safe"
        if unknown_ids and outcome in {"safe", "applicant_exhausted"}:
            return "runtime_dependent"
        return outcome

    @api.model
    def diagnose(
        self,
        policy,
        *,
        model=None,
        company=None,
        proposed_steps=None,
        approval_required=None,
        mode=None,
        _runtime_cache=None,
    ):
        Policy = self.env["sc.approval.policy"].sudo()
        company = company or self.env.company
        model = model or (policy.target_model if policy else "")
        if not model:
            raise ValueError("APPROVAL_DIAGNOSTIC_MODEL_REQUIRED")
        policy = policy.sudo() if policy else Policy.browse()
        approval_required = (
            bool(policy.approval_required)
            if approval_required is None
            else bool(approval_required)
        )
        mode = mode or (policy.mode if policy else "none") or "none"

        if proposed_steps is None and policy:
            proposed_steps = self.env[
                "sc.approval.step"
            ].sudo().with_context(active_test=False).search([
                ("policy_id", "=", policy.id),
            ], order="sequence, id")
            proposed_steps = [
                {
                    "id": step.id,
                    "name": step.name,
                    "approval_scope_key": step.approval_scope_key,
                    "active": step.active,
                    "amount_min": step.amount_min,
                    "amount_max": step.amount_max,
                    "sequence": step.sequence,
                }
                for step in proposed_steps
            ]
        steps = self._normalize_steps(
            Policy,
            model,
            proposed_steps or [],
        )

        runtime_cache = (
            _runtime_cache
            if isinstance(_runtime_cache, dict)
            else {}
        )
        scope_facts = self._scope_facts(
            Policy,
            company,
            runtime_cache,
        )
        scope_by_key = {
            fact["scope_key"]: fact
            for fact in scope_facts
        }

        raw_issues = []

        def add_issue(
            code,
            message,
            *,
            severity="error",
            step=None,
            scope_key="",
            remediation=None,
        ):
            raw_issues.append({
                "code": code,
                "severity": severity,
                "message": message,
                "step_id": step.id if step else 0,
                "step_index": step.index if step else 0,
                "step_name": step.name if step else "",
                "scope_key": scope_key,
                "remediation": remediation or {},
                "blocking": False,
            })

        active_steps = [
            step for step in steps
            if step.active
        ]
        executable_steps = []
        checked_scopes = set()
        for step in active_steps:
            if not step.approve_group_id:
                add_issue(
                    "APPROVAL_SCOPE_GROUP_MISSING",
                    "审批步骤「%s」未绑定有效审批岗位。" % (
                        step.name or step.index
                    ),
                    step=step,
                    scope_key=step.approval_scope_key,
                    remediation={"kind": "open_approval_policy_steps"},
                )
                continue
            executable_steps.append(step)
            scope_key = step.approval_scope_key
            if scope_key in checked_scopes:
                continue
            checked_scopes.add(scope_key)
            fact = scope_by_key.get(scope_key)
            if not fact:
                add_issue(
                    "APPROVAL_SCOPE_UNKNOWN",
                    "审批岗位「%s」无法映射到当前系统角色。" % scope_key,
                    step=step,
                    scope_key=scope_key,
                    remediation={"kind": "open_approval_policy_steps"},
                )
                continue
            if not fact["qualified_pool_count"]:
                add_issue(
                    "APPROVAL_SCOPE_NO_EFFECTIVE_REVIEWERS",
                    (
                        "审批岗位「%s」在当前公司没有有效审批人员。"
                        % fact["scope_label"]
                    ),
                    step=step,
                    scope_key=scope_key,
                    remediation={
                        "kind": "open_approval_scope",
                        "scope_key": scope_key,
                    },
                )
            elif fact["qualified_pool_count"] == 1:
                add_issue(
                    "SINGLE_REVIEWER_APPLICANT_RISK",
                    (
                        "审批岗位「%s」当前只有一名有效人员；"
                        "该人员作为申请人时将在办理时被排除。"
                        % fact["scope_label"]
                    ),
                    severity="warning",
                    step=step,
                    scope_key=scope_key,
                    remediation={"kind": "review_applicant_avoidance"},
                )
            if fact["resolution_mode"] == "project_owner_runtime":
                add_issue(
                    "PROJECT_OWNER_DYNAMIC",
                    (
                        "审批岗位「%s」按具体项目的当前负责人动态判定；"
                        "启用不代表任意项目都可办理。"
                        % fact["scope_label"]
                    ),
                    severity="notice",
                    step=step,
                    scope_key=scope_key,
                    remediation={"kind": "runtime_project_owner"},
                )

        if not active_steps:
            add_issue(
                "APPROVAL_RULE_HAS_NO_ACTIVE_STEPS",
                "启用审批前至少需要配置一个有效审批步骤。",
                remediation={"kind": "add_approval_step"},
            )

        runs = Policy._coalesced_tier_step_runs_for_model(
            model,
            executable_steps,
        )
        run_details = []
        for level, run_steps in enumerate(runs, start=1):
            first = run_steps[0]
            definition_domain = Policy._tier_definition_domain_values(
                model,
                first.amount_min,
                first.amount_max,
            )
            fact = scope_by_key.get(first.approval_scope_key, {})
            run_details.append({
                "level": level,
                "steps": run_steps,
                "step_ids": [step.id for step in run_steps],
                "step_names": [
                    step.name or "步骤 %s" % step.index
                    for step in run_steps
                ],
                "scope_key": first.approval_scope_key,
                "scope_label": fact.get("scope_label", ""),
                "resolution_mode": fact.get(
                    "resolution_mode",
                    "company_group",
                ),
                "definition_domain": definition_domain,
                "conditioned": bool(
                    first.amount_min or first.amount_max
                ),
                "pool_ids": set(fact.get("user_ids") or []),
            })

        amount_authority, segments = self._amount_segments(
            Policy,
            model,
            executable_steps,
        )
        if not run_details:
            segments = []
        coverage = []
        gap_labels = []
        overlap_chains = {}
        for segment in segments:
            sample = segment["sample"]
            matched = [
                run for run in run_details
                if sample is None
                or self._amount_domain_matches(
                    run["definition_domain"],
                    sample,
                )
            ]
            if len(matched) == 1:
                single_outcome = self._adjacent_reviewer_outcome(
                    matched,
                    company,
                    model,
                    runtime_cache,
                )
                # Applicant exhaustion is a single-step fact. Mixed outcomes
                # are only a runtime reviewer risk and must not be mislabeled
                # as consecutive-approval risk when there is one level.
                adjacency = (
                    single_outcome
                    if single_outcome == "applicant_exhausted"
                    else "not_applicable"
                )
            else:
                adjacency = (
                    self._adjacent_reviewer_outcome(
                        matched,
                        company,
                        model,
                        runtime_cache,
                    )
                    if len(matched) > 1
                    else "not_applicable"
                )
            chain = []
            previous_pool_ids = set()
            for run in matched:
                dynamic_chain = any(
                    item["resolution_mode"] == "project_owner_runtime"
                    for item in matched
                )
                chain.append({
                    "level": run["level"],
                    "step_ids": run["step_ids"],
                    "step_names": run["step_names"],
                    "scope_key": run["scope_key"],
                    "scope_label": run["scope_label"],
                    "resolution_mode": run["resolution_mode"],
                    "pool_count": len(run["pool_ids"]),
                    "available_after_previous_count": (
                        None
                        if dynamic_chain
                        else len(run["pool_ids"] - previous_pool_ids)
                    ),
                    "conditioned": run["conditioned"],
                })
                previous_pool_ids = run["pool_ids"]
            if adjacency == "exhausted":
                first_step = matched[0]["steps"][0]
                add_issue(
                    "ADJACENT_REVIEWER_EXHAUSTED",
                    (
                        "无论当前项目负责人和申请人如何取值，连续审批步骤"
                        "在排除上一级审批人后都没有可接续人员。"
                    ),
                    step=first_step,
                    scope_key=matched[0]["scope_key"],
                    remediation={
                        "kind": "review_adjacent_reviewer_pool",
                    },
                )
            elif adjacency == "applicant_exhausted":
                first_step = matched[0]["steps"][0]
                add_issue(
                    "APPLICANT_REVIEWER_EXHAUSTED",
                    (
                        "当前公司所有可能的申请人与项目负责人组合都会因"
                        "申请人回避而没有可办理审批人。"
                    ),
                    step=first_step,
                    scope_key=matched[0]["scope_key"],
                    remediation={
                        "kind": "review_adjacent_reviewer_pool",
                    },
                )
            elif adjacency == "runtime_dependent":
                first_step = matched[0]["steps"][0]
                add_issue(
                    "ADJACENT_REVIEWER_RUNTIME_DEPENDENT",
                    (
                        "连续审批步骤可能因当前项目负责人或申请人身份耗尽；"
                        "提交时仍会严格阻断无有效审批人的组合。"
                    ),
                    severity="warning",
                    step=first_step,
                    scope_key=matched[0]["scope_key"],
                    remediation={
                        "kind": "review_adjacent_reviewer_pool",
                    },
                )
            conditioned_count = sum(
                1 for run in matched if run["conditioned"]
            )
            if conditioned_count > 1:
                overlap_chains[
                    tuple(run["level"] for run in matched)
                ] = {
                    "step_ids": [
                        step_id
                        for run in matched
                        for step_id in run["step_ids"]
                    ],
                    "step_names": [
                        name
                        for run in matched
                        for name in run["step_names"]
                    ],
                }
            if not matched:
                gap_labels.append(segment["label"])
            coverage.append({
                "range": segment["label"],
                "matched_levels": chain,
                "gap": not matched,
                "conditioned_overlap": conditioned_count > 1,
                "adjacent_reviewer_outcome": adjacency,
            })

        if gap_labels:
            add_issue(
                "AMOUNT_COVERAGE_GAP",
                "金额条件存在未覆盖区间：%s。" % "、".join(gap_labels),
                remediation={"kind": "review_amount_condition"},
            )
        for overlap in overlap_chains.values():
            add_issue(
                "AMOUNT_RANGE_OVERLAP",
                (
                    "金额条件在若干区间重叠，实际审批链按顺序为：%s。"
                    % " → ".join(overlap["step_names"])
                ),
                severity="notice",
                remediation={"kind": "review_actual_amount_chain"},
            )

        reviews = self._in_flight_reviews(
            company,
            runtime_cache,
            model=model,
        ).sorted("id", reverse=True)
        in_flight_records = [{
            "id": review.id,
            "model": review.model,
            "record_id": review.res_id,
            "status": review.status,
            "definition_id": review.definition_id.id or 0,
            "reviewer_count": len(review.reviewer_ids),
        } for review in reviews[:20]]
        if reviews:
            add_issue(
                "IN_FLIGHT_REVIEWS_PRESERVED",
                (
                    "当前有 %s 条在途审批；配置保存保留原实例规则语义，"
                    "新提交使用新配置，审批期间仍按人员当前资格裁决。"
                    % len(reviews)
                ),
                severity="notice",
                remediation={"kind": "view_in_flight_reviews"},
            )

        issues = []
        seen_issues = set()
        for issue in raw_issues:
            issue_key = (
                issue["code"],
                issue["step_id"],
                issue["scope_key"],
                issue["message"],
            )
            if issue_key in seen_issues:
                continue
            seen_issues.add(issue_key)
            if issue["severity"] == "error":
                if approval_required:
                    issue["blocking"] = True
                else:
                    issue["severity"] = "warning"
            issues.append(issue)

        errors = sum(
            1 for issue in issues
            if issue["severity"] == "error"
        )
        warnings = sum(
            1 for issue in issues
            if issue["severity"] == "warning"
        )
        notices = sum(
            1 for issue in issues
            if issue["severity"] == "notice"
        )
        blocking_count = sum(
            1 for issue in issues if issue["blocking"]
        )
        overall_status = (
            "blocked" if blocking_count
            else "warning" if warnings
            else "notice" if notices
            else "pass"
        )
        return {
            "overall_status": overall_status,
            "approval_required": approval_required,
            "mode": mode,
            "amount_condition": amount_authority,
            "counts": {
                "errors": errors,
                "warnings": warnings,
                "notices": notices,
                "blocking": blocking_count,
            },
            "issues": issues,
            "scope_facts": scope_facts,
            "coverage": coverage,
            "in_flight": {
                "review_count": len(reviews),
                "preserved_count": len(reviews),
                "records": in_flight_records,
            },
        }
