# -*- coding: utf-8 -*-
"""Stateless extension point for enterprise-initialization domain facts."""
from odoo import models

from odoo.addons.smart_construction_core.services.enterprise_initialization_diagnosis import (
    _domain_result,
    _fact,
)


class ScEnterpriseInitializationDiagnosis(models.AbstractModel):
    """Let product delivery modules contribute facts without reverse imports."""

    _name = "sc.enterprise.initialization.diagnosis"
    _description = "Enterprise initialization read-only diagnosis"

    def _initialization_fact(
        self,
        fact_id,
        label,
        state,
        observed,
        requirement,
        source_ref,
        *,
        action_key="",
    ):
        return _fact(
            fact_id,
            label,
            state,
            observed,
            requirement,
            source_ref,
            action_key=action_key,
        )

    def _initialization_domain_result(
        self,
        company,
        domain_id,
        facts,
        summary,
    ):
        return _domain_result(
            self.env,
            company,
            domain_id,
            facts,
            summary,
        )

    def _evaluate_scenario_domain(self, company):
        facts = [
            self._initialization_fact(
                "scenario_runtime",
                "场景交付能力",
                "not_applicable",
                False,
                "当前安装未包含企业场景启用能力。",
                "sc.scene.company.enablement",
                action_key="scenario.enablement",
            ),
        ]
        return self._initialization_domain_result(
            company,
            "D-12",
            facts,
            "场景模块未安装，本领域不适用。",
        )
