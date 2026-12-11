from odoo import fields, models


class RelationQuickCreateFence(models.Model):
    _name = "sc.relation.quick.create.fence"
    _description = "Relation quick create transaction fence"
    _log_access = False

    model = fields.Char(required=True)
    _sql_constraints = [("model_unique", "UNIQUE(model)", "A target model has one quick-create fence.")]
