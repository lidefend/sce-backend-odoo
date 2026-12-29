"""Keep business writes within the same native record-rule boundary."""

from collections import defaultdict
from functools import wraps

from odoo import _, api, models
from odoo.exceptions import AccessError
from odoo.osv import expression
from odoo.tools import SQL

from ...services.product_default_roles import PROJECT_AMOUNT_CAPABILITY_GROUPS


_AMOUNT_GROUPS = frozenset(PROJECT_AMOUNT_CAPABILITY_GROUPS.values())


def check_role_scope_after_write(*anchor_fields, enforce_native=False):
    """A change to an authorization anchor must also pass the destination rule."""
    def decorate(write):
        @wraps(write)
        def checked_write(self, vals):
            if (
                self.env.su or not set(anchor_fields).intersection(vals)
                or (not enforce_native and not self.env.user._sc_has_enforced_role_scope())
            ):
                return write(self, vals)
            with self.env.cr.savepoint():
                result = write(self, vals)
                self.check_access_rule("write")
                return result
        return checked_write
    return decorate


class ScopedRoleFields(models.AbstractModel):
    _name = "sc.role.scoped.fields.mixin"
    _description = "Role-scoped Business Fields"
    _sc_amount_additional_groups = {}
    _sc_amount_write_groups = {}

    def _track_filter_for_display(self, tracking_values):
        native_filter = getattr(super(), "_track_filter_for_display", None)
        if native_filter:
            tracking_values = native_filter(tracking_values)
        # Odoo formats a message with sudo while retaining the reader's UID.
        reader = self.sudo(False)
        protected = reader._sc_amount_field_groups(tracking_values.mapped("field_id.name"))
        policy = reader._sc_amount_policy(protected)
        hidden = {name for groups, names in protected.items()
                  if policy is not None and not reader._sc_amount_rows(policy, groups) for name in names}
        return tracking_values.filtered(lambda value: value.field_id.name not in hidden) if hidden else tracking_values

    def _sc_amount_field_groups(self, names, mode="read"):
        if self.env.su:
            return {}
        protected = defaultdict(list)
        for name in names:
            field = self._fields.get(name)
            group_xmlids = tuple(sorted(group.strip() for group in field.groups.split(","))) if field and field.groups else ()
            write_group = self._sc_amount_write_groups.get(name) if mode != "read" else None
            if write_group:
                if not self.env.user.has_group(write_group):
                    raise AccessError(_("当前用户没有维护该金额字段的权限：%s") % field.string)
                group_xmlids = (write_group,)
            if _AMOUNT_GROUPS.intersection(group_xmlids):
                owner = self.env[field.related_field.model_name] if field.inherited else self
                additional_groups = getattr(owner, "_sc_amount_additional_groups", {})
                additional = tuple((group,) for group in additional_groups.get(name, ()))
                protected[(group_xmlids,) + additional].append(name)
        return protected

    def _sc_amount_policy(self, protected, mode="read"):
        if protected:
            owner = next(iter(self._inherits), self._name)
            native, roles = self.env["ir.rule"]._sc_role_record_domains(owner, mode)
            if roles is not None:
                return native, roles
            if any(len(requirements) > 1 for requirements in protected):
                # Legacy native users still need every group for a composite amount.
                groups = set(self.env.user.sudo().groups_id.ids)
                return native, [(None, groups, expression.TRUE_DOMAIN)]
        return None

    def _sc_amount_domain(self, policy, group_requirements):
        native, roles = policy
        required_sets = tuple(self.env.user._sc_resolved_group_ids(groups) for groups in group_requirements)
        domain = expression.AND([
            native,
            expression.OR([domain for _grant, groups, domain in roles if all(required & groups for required in required_sets)]),
        ])
        # Native delegated contract views expose the same owner record.
        relation = next(iter(self._inherits.values()), None)
        return [(relation, "any", domain)] if relation else domain

    def _sc_amount_rows(self, policy, group_requirements):
        return self.with_context(active_test=False).search(expression.AND([
            [("id", "in", self.ids)], self._sc_amount_domain(policy, group_requirements),
        ]))

    def _field_to_sql(self, alias, fname, query=None):
        value = super()._field_to_sql(alias, fname, query)
        if getattr(query, "_sc_authorized_amount_fetch", False):
            return value
        name = fname.split(".", 1)[0]
        if self._fields[name].inherited:
            return value
        protected = self._sc_amount_field_groups([name])
        if not protected:
            return value
        domains = getattr(query, "_sc_amount_domains", None)
        if domains is None:
            domains = {}
            if query is not None:
                query._sc_amount_domains = domains
        key = (self.env.uid, self._name, tuple(self.env.context.get("allowed_company_ids") or ()), next(iter(protected)))
        if key not in domains:
            policy = self._sc_amount_policy(protected)
            if policy is None:
                domains[key] = None
            else:
                domain = self._sc_amount_domain(policy, key[-1])
                self._flush_search(domain)
                domains[key] = self._where_calc(domain, active_test=False).subselect()
        if domains[key] is None:
            return value
        return SQL("CASE WHEN %s IN %s THEN %s END", SQL.identifier(alias, "id"), domains[key], value)

    def _fetch_query(self, query, fields):
        fields = tuple(fields)
        protected = self._sc_amount_field_groups(field.name for field in fields)
        policy = self._sc_amount_policy(protected)
        if policy is None:
            return super()._fetch_query(query, fields)
        field_names = {name for group in protected.values() for name in group}
        records = super()._fetch_query(query, [field for field in fields if field.name not in field_names])
        if not records:
            return records
        for groups, names in protected.items():
            scope = self.with_context(active_test=False)._search(expression.AND([
                [("id", "in", records.ids)], self._sc_amount_domain(policy, groups),
            ]))
            # The scope limits what enters the native cache. Never cache a
            # masked value that a later trusted computed field could reuse.
            scope._sc_authorized_amount_fetch = True
            super()._fetch_query(scope, [self._fields[name] for name in names])
        return records

    def _read_format(self, fnames, load="_classic_read"):
        protected = self._sc_amount_field_groups(fnames)
        policy = self._sc_amount_policy(protected) if self else None
        if policy is None:
            return super()._read_format(fnames, load)
        hidden = {name for names in protected.values() for name in names}
        rows = super()._read_format([name for name in fnames if name not in hidden], load)
        by_id = {row["id"]: row for row in rows}
        for row in rows:
            row.update(dict.fromkeys(hidden))
        for groups, names in protected.items():
            records = self._sc_amount_rows(policy, groups)
            for allowed in super(ScopedRoleFields, records)._read_format(names, load):
                if allowed["id"] in by_id:
                    by_id[allowed["id"]].update(allowed)
        return rows

    def _sc_check_amount_rows(self, groups, policy):
        missing = self - self._sc_amount_rows(policy, groups)
        if missing.exists():
            raise AccessError(_("当前角色范围不包含所请求记录的金额权限。"))

    def _fetch_field(self, field):
        protected = self._sc_amount_field_groups([field.name])
        policy = self._sc_amount_policy(protected)
        if policy is not None:
            self._sc_check_amount_rows(next(iter(protected)), policy)
        return super()._fetch_field(field)

    def _export_rows(self, fields, *, _is_toplevel_call=True):
        # Native export can skip field fetching for external/database IDs.
        if self and not self.env.su:
            self.check_access_rights("read")
            self.check_access_rule("read")
        protected = self._sc_amount_field_groups(path[0] for path in fields if path)
        policy = self._sc_amount_policy(protected) if self else None
        if policy is not None:
            for groups in protected:
                self._sc_check_amount_rows(groups, policy)
        return super()._export_rows(fields, _is_toplevel_call=_is_toplevel_call)

    @api.model_create_multi
    def create(self, vals_list):
        write_fields = self._sc_amount_write_groups if not self.env.su else {}
        defaults = self.default_get(list(write_fields)) if write_fields else {}
        groups_by_values = [
            self._sc_amount_field_groups(vals.keys() | defaults.keys(), mode="create")
            for vals in vals_list
        ]
        requirements = {groups for field_groups in groups_by_values for groups in field_groups}
        policy = self._sc_amount_policy(requirements, "create")
        if policy is None:
            return super().create(vals_list)
        with self.env.cr.savepoint():
            records = super().create(vals_list)
            ids_by_groups = defaultdict(list)
            for record, field_groups in zip(records, groups_by_values):
                for groups in field_groups:
                    ids_by_groups[groups].append(record.id)
            for groups, ids in ids_by_groups.items():
                self.browse(ids)._sc_check_amount_rows(groups, policy)
        return records

    def write(self, vals):
        protected = self._sc_amount_field_groups(vals, mode="write")
        policy = self._sc_amount_policy(protected, "write") if self else None
        if policy is None:
            return super().write(vals)
        with self.env.cr.savepoint():
            for groups in protected:
                self._sc_check_amount_rows(groups, policy)
            result = super().write(vals)
            for groups in protected:
                self._sc_check_amount_rows(groups, policy)
        return result
