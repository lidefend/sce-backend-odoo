#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${ROOT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"
export ROOT_DIR

if [[ -z "${SC_ACCEPTANCE_FIXTURE_PASSWORD:-}" ]]; then
  echo "[DENY] frontend acceptance fixture requires SC_ACCEPTANCE_FIXTURE_PASSWORD" >&2
  exit 24
fi

source "$ROOT_DIR/scripts/common/frontend_acceptance_guard.sh"
guard_frontend_acceptance_scope
acquire_frontend_acceptance_lock lifecycle

source "$ROOT_DIR/scripts/common/env.sh"
source "$ROOT_DIR/scripts/common/guard_prod.sh"
guard_prod_forbid

export DB_NAME SC_ENVIRONMENT SC_ALLOW_DEMO_DATA SC_ACCEPTANCE_FIXTURE_PASSWORD SC_ACCEPTANCE_COMPONENT_DRIVER_PROBE_MODE

# Only the isolated acceptance carrier owns automatic publication. Daily/demo
# fixtures must consume an explicitly published catalog, never publish one.
if [[ "$DB_NAME" == sc_frontend_acceptance ]]; then
  if [[ "${SC_ACCEPTANCE_PRESERVE_RELEASE_SNAPSHOT:-}" == "1" ]]; then
    echo "[acceptance.frontend.fixture] preserving verified product release snapshot"
  else
    SC_ACCEPTANCE_SOURCE_REVISION="$(git -C "$ROOT_DIR" rev-parse HEAD)" \
      bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" \
        < "$ROOT_DIR/scripts/test/frontend_acceptance_release_snapshot.py"
  fi
fi

if [[ -n "${SC_APPROVAL_WORKSPACE_STAGE:-}" ]]; then
  [[ "$COMPOSE_PROJECT_NAME" == sc-fe-local-purchase && "$SC_ACCEPTANCE_RUNTIME_PROFILE" == disposable &&
     "$SC_DISPOSABLE_PURPOSE" == purchase &&
     "$DB_NAME" == sc_frontend_acceptance && "$SC_FRONTEND_ACCEPTANCE_RUNTIME_ENTRY" == operation_entry_v1 ]] || exit 24
  case "$SC_APPROVAL_WORKSPACE_STAGE" in
    prepare|enable|resubmit|revoke|readback) ;;
    *) exit 24 ;;
  esac
  { printf 'stage = "%s"\n' "$SC_APPROVAL_WORKSPACE_STAGE"; cat "$ROOT_DIR/scripts/test/approval_workspace_fixture.py"; } |
    bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh"
  exit 0
fi

if [[ "${SC_DISPOSABLE_PURCHASE:-}" == 1 ]]; then
  [[ "$SC_DISPOSABLE_PURPOSE" == purchase && "$COMPOSE_PROJECT_NAME" == sc-fe-local-purchase &&
     "$SC_ACCEPTANCE_RUNTIME_PROFILE" == disposable && "$DB_NAME" == sc_frontend_acceptance &&
     "$SC_FRONTEND_ACCEPTANCE_RUNTIME_ENTRY" == operation_entry_v1 ]] || exit 24
if [[ "${SC_FE_STD_02:-}" == enroll ]]; then
  [[ "${SC_ACCEPTANCE_PRESERVE_RELEASE_SNAPSHOT:-}" == 1 && "${SC_ACCEPTANCE_FE_ACCOUNT:-}" =~ ^fe02_[0-9a-f]{7}$ ]] || exit 24
  bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" <<'ENROLL'
import os
import re
from odoo.addons.smart_construction_acceptance_fixture.tools import frontend_productization_fixture as fx
from odoo.addons.smart_core.security import data_space_provisioning as provisioning
fx._guard_acceptance_scope(env)
login = os.environ['SC_ACCEPTANCE_FE_ACCOUNT']
if not re.fullmatch(r'fe02_[0-9a-f]{7}', login):
    raise RuntimeError('invalid isolated actor')
company = env.ref(fx.MODULE + '.fe_company_a')
fx._require_activity_company(env, company)
pending = set(provisioning.data_space_operators_pending_enrollment(env,purpose='test'))
# A retained disposable retry can include earlier browser-created accounts.
# Validate every pending operator before calling the space-wide enrollment.
for owned in pending | {login}:
    if not re.fullmatch(r'fe02_[0-9a-f]{7}', owned):
        raise RuntimeError('unexpected pending identity')
    actor = env['res.users'].search([('login','=',owned),('company_id','=',company.id),
        ('name','=','FE 人员 ' + owned[5:]),('share','=',False)]).ensure_one()
    if set(actor.company_ids.ids) != {company.id} or actor.create_uid != env.ref(fx.MODULE + '.fe_user_po_config'):
        raise RuntimeError('unowned acceptance actor')
    assignment = env['sc.user.role.assignment'].search([('user_id','=',actor.id),('state','=','active')]).ensure_one()
    if assignment.role_id.name != 'FE 岗位 ' + owned[5:]:
        raise RuntimeError('unexpected business role')
if pending:
    receipt = provisioning.enroll_data_space_identities(env,purpose='test')
    if set(receipt['enrolled']) != pending:
        raise RuntimeError('unexpected enrollment result')
provisioning.assert_data_space_identities_enrolled(env,purpose='test')
env.cr.commit()
env.registry.clear_cache()
env.registry.signal_changes()
print('FE_IDENTITY_READY=' + login)
ENROLL
  exit 0
fi
if [[ "${SC_FE_STD_02:-}" == approval ]]; then
  bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" <<'REVIEW'
import json
from odoo.addons.smart_construction_acceptance_fixture.tools import frontend_productization_fixture as fx
fx._guard_acceptance_scope(env)
company = fx._company(env, 'A')
env = env(context=dict(env.context, allowed_company_ids=company.ids))
config = env.ref(fx.MODULE + '.fe_user_po_config')
Role = env['sc.business.role'].with_user(config)
# This disposable journey exercises the enabled scene. The approval probe
# independently checks an enterprise that has turned off the same entry.
scene = 'business.v1:my_approval.workspace'
setting = fx._upsert(env, 'sc.scene.company.enablement', 'fe_business_scene_%s_my_approval_workspace' % company.id,
                     [('company_id', '=', company.id), ('scene_key', '=', scene)],
                     dict(company_id=company.id, scene_key=scene, provenance=fx.MODULE))
setting.set_enabled(True)
subjects = []
for label in ['批准', '驳回']:
    seq = str(env['sc.user.role.assignment'].search_count([])) + str(Role.search_count([]))
    name = 'FE02' + label + seq
    actor = fx._user(env, 'fixture_role_pending_' + seq, name, company, company, [])
    role = Role.create(dict(name=name,company_id=company.id,
        initial_capability_group_ids=[(6,0,[env.ref('smart_construction_core.group_sc_cap_purchase_user').id])]))
    subjects.append((actor,role))
policy = env['sc.approval.policy'].with_context(active_test=False).search([('code','=','fe02_role_review'),('company_id','=',company.id)])
if not policy:
    policy = env['sc.approval.policy'].create(dict(name='FE02 独立审核',code='fe02_role_review',
        target_model='sc.business.role.change',company_id=company.id,approval_required=True,mode='single',
        step_ids=[(0,0,dict(name='FE02 独立审核人',sequence=1,approval_scope_key='finance_manager'))]))
else:
    policy.ensure_one().active = True
batches = []
for person,role in subjects:
    item=env['sc.user.role.assignment'].with_user(config).create(dict(user_id=person.id,role_id=role.id))
    result=item.action_activate()
    change=env['sc.business.role.change'].browse(result['res_id'])
    if not change.review_ids or item.state=='active':
        raise RuntimeError('expected a pending independent decision')
    batches.append(dict(name=role.name,id=change.id,login=person.login,step=change.review_ids.ensure_one().id))
env.cr.commit()
env.registry.clear_cache()
env.registry.signal_changes()
print("FE_DECISIONS=" + json.dumps(batches))
REVIEW
  exit 0
fi
  bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh" <<'DRAFT'
import json
from odoo.addons.smart_construction_acceptance_fixture.tools import frontend_productization_fixture as fx


def prepare_purchase(env):
    fx._guard_acceptance_scope(env)
    if not env['sc.edition.release.snapshot'].search_count([
        ('product_key', '=', 'construction.standard'), ('state', '=', 'released'),
        ('is_active', '=', True), ('active', '=', True),
    ]):
        raise RuntimeError('missing released navigation')
    prefix = "smart_construction_core."
    company = fx._company(env, "A")
    fx._ensure_multi_company_license(env, company)
    env = env(context=dict(env.context, allowed_company_ids=company.ids))
    existing = env.ref(fx.MODULE + ".fe_purchase_draft", raise_if_not_found=False)
    if existing:
        if existing.state != "draft" or existing.company_id != company:
            raise RuntimeError("not the owned draft")
        if existing.partner_ref == "FE-PO-01":
            return existing
        if existing.partner_ref != "FE-PO-02":
            raise RuntimeError("unexpected fixture draft marker")
        buyer = env.ref(fx.MODULE + ".fe_user_po_buyer")
        if existing.create_uid != buyer:
            raise RuntimeError("unexpected fixture owner")

        def owned(model, name):
            return env[model].search([("name", "=", name), ("company_id", "=", company.id)]).ensure_one()

        order = seed_draft(env, buyer, owned("res.partner", "FE Vendor A"),
                           owned("project.project", "FE Procurement A"),
                           owned("product.product", "FE Material A"))
        fx._bind_xmlid(env, "fe_purchase_draft", order)
        return order
    fx._ensure_business_scenarios(env, company)

    def identity(key, groups=()):
        login = "fixture_role_po_" + key
        if env["res.users"].with_context(active_test=False).search_count([("login", "=", login)]):
            raise RuntimeError("purchase identity already exists")
        return fx._user(env, login, "FE PO " + key, company, company, groups)

    config = identity("config", [prefix + "group_sc_cap_business_config_admin"])
    buyer, reader = identity("buyer"), identity("reader")
    roles = env["sc.business.role"]
    roles.import_product_default_roles(company_ids=company.ids, role_codes=["purchase_user"])
    purchase = roles.search([("company_id", "=", company.id), ("code", "=", "purchase_user")])
    purchase.ensure_one()
    read = roles.with_user(config).create(dict(company_id=company.id, code="fe_po_read", name="采购单查看"))
    env["sc.business.role.version"].with_user(config).create({
        "role_id": read.id, "capability_group_line_ids": [(0, 0, {
            "group_xmlid": prefix + "group_sc_cap_purchase_read",
        })],
    }).action_publish()
    for user, role in [(buyer, purchase), (reader, read)]:
        env["sc.user.role.assignment"].with_user(config).create({
            "role_id": role.id, "user_id": user.id,
        }).action_activate()
    orders = env["purchase.order"]
    if orders.with_user(reader).check_access_rights("write", raise_exception=False):
        raise RuntimeError("purchase reader unexpectedly has write access")
    suppliers = env["res.partner"].create([dict(name="FE Vendor " + key, supplier_rank=1,
                                               company_id=company.id) for key in ("A", "B")])
    projects = env["project.project"].create([dict(name="FE Procurement " + key, code="FEPO" + key,
                                                   user_id=buyer.id, company_id=company.id) for key in ("A", "B")])
    products = env["product.product"].create([dict(name="FE Material " + key, purchase_ok=True,
                                                    company_id=company.id) for key in ("A", "B")])
    order = seed_draft(env, buyer, suppliers[0], projects[0], products[0])
    order.with_user(reader).read(["name"])
    fx._bind_xmlid(env, "fe_purchase_draft", order)
    return order


def seed_draft(env, buyer, supplier, project, product):
    from odoo import fields
    orders = env["purchase.order"]
    order = orders.with_user(buyer).create({
        "partner_id": supplier.id, "project_id": project.id, "partner_ref": "FE-PO-01",
        "date_order": fields.Datetime.now().replace(second=0, microsecond=0),
        "order_line": [(0, 0, dict(product_id=product.id, name=product.name, product_qty=2,
                                   price_unit=15, product_uom=product.uom_po_id.id,
                                   date_planned="2027-01-05 00:00:00"))],
    })
    return order


def native_comparison(env, draft, *, existing):
    from odoo.tests import Form
    buyer = env.ref(fx.MODULE + ".fe_user_po_buyer")
    order = draft.with_user(buyer).with_context(allowed_company_ids=draft.company_id.ids)
    assert not order.env.su and order.create_uid == buyer
    def owned(model, name):
        return order.env[model].search([("name", "=", name), ("company_id", "=", order.company_id.id)]).ensure_one()
    product = owned("product.product", "FE Material B")
    vendor = owned("res.partner", "FE Vendor B")
    project = owned("project.project", "FE Procurement B")
    fields = ['product_id', 'product_uom', 'date_planned', 'product_qty', 'price_unit', 'display_type', 'name']
    lines = order.env['purchase.order.line']
    def describe(values):
        return {k: str(values[k]) for k in fields if k in values and k != 'name'}
    parent = dict(id=order.id, partner_id=vendor.id, company_id=order.company_id.id,
                  currency_id=order.currency_id.id, date_order=str(order.date_order),
                  date_planned=str(order.date_planned) if order.date_planned else False, project_id=project.id)
    spec = {f: {} for f in fields}
    defaults = lines.default_get(fields)
    initial = lines.onchange(dict(defaults, order_id=parent), [], spec)['value']
    change = lines.onchange({**defaults, **initial, 'order_id': parent, 'product_id': product.id},
                            ['product_id'], spec)['value']
    info = dict(uid=buyer.id, vendor=vendor.id, product=product.id, unit=product.uom_po_id.id,
                order_date=parent['date_order'], defaults=describe(defaults), init=describe(initial), change=describe(change))
    def expectation(line):
        if not line.date_planned:
            raise RuntimeError("native Form returned no arrival date")
        return dict(date=str(line.date_planned), unit=line.product_uom.id,
                    product=line.product_id.id, qty=line.product_qty,
                    price=line.price_unit, subtotal=line.price_subtotal)

    if len(order.order_line) != int(existing):
        raise RuntimeError("unexpected purchase fixture line count")
    # Exercise the same header and row edits as the buyer without saving the Form.
    form = Form(order)
    form.partner_id = vendor
    form.project_id = project
    if existing:
        with form.order_line.edit(0) as original:
            original.product_qty = 3
            original.price_unit = 17
            info['original'] = dict(id=order.order_line.id, expected=expectation(original))
    line = form.order_line.new()
    line.product_id = product
    line.product_qty = 5 if existing else 3
    line.price_unit = 11 if existing else 17
    info['native_form'] = expectation(line)
    from odoo.addons.smart_core.core.native_onchange_spec import build_native_onchange_spec, onchange_native_child, initialize_native_child
    from odoo.addons.smart_core.core.native_onchange_spec import normalize_native_onchange_values
    parent_spec, view, _ = build_native_onchange_spec(order, include_view_id=True)
    full = [n for n in parent_spec["order_line"]["fields"] if n not in ("id", "order_id")]
    def replay(names, owner, normalize=False):
        block = dict(field="order_line", fields=names, values=lines.default_get(names))
        model, init = initialize_native_child(order, owner, parent_spec, block, order.id, view=view)
        values = {**block["values"], **normalize_native_onchange_values(model, init['value']), "product_id": product.id}
        if normalize:
            values = {k: v[0] if lines._fields[k].type == 'many2one' and isinstance(v, list) else v
                      for k, v in values.items()}
        model, delta = onchange_native_child(order, owner, parent_spec,
            dict(block, values=values, changed_fields=['product_id'], record_id=0),
            order.id, view=view)
        return describe(delta["value"])
    info['pair'] = replay(full, parent)
    info['numeric'] = replay(full, parent, normalize=True)
    from odoo.addons.smart_core.delivery.runtime_route_authority import published_scene_targets
    reader = env.ref(fx.MODULE + ".fe_user_po_reader")
    key = "entry.smart_construction_core.menu_sc_purchase_order"
    info['route_counts'] = {who.login: len(published_scene_targets(order.with_user(who).env, key))
                            for who in (buyer, reader)}
    return info


draft = prepare_purchase(env)
buyer = env.ref(fx.MODULE + ".fe_user_po_buyer")
orders = env['purchase.order'].with_user(buyer).with_context(allowed_company_ids=draft.company_id.ids)
empty = orders.create(dict(partner_id=draft.partner_id.id, project_id=draft.project_id.id,
                           date_order=draft.date_order.replace(second=0, microsecond=0),
                           partner_ref='FE-PO-01'))
comparison = native_comparison(env, empty, existing=False)
retained = native_comparison(env, draft, existing=True)
if comparison['native_form']['subtotal'] != 51 or retained['native_form']['subtotal'] != 55:
    raise RuntimeError('native Form did not compute expected lines')
env.cr.commit()
print("FE_PURCHASE_DRAFT=" + json.dumps(dict(id=empty.id, name=empty.name, comparison=comparison,
    existing=dict(id=draft.id, name=draft.name, comparison=retained))))
DRAFT
if [[ "${SC_FE_STD_02:-}" == 1 ]]; then
  {
    if [[ "${FE_LEDGER_ONLY:-}" == 1 ]]; then echo 'ledger_scope = True'; else echo 'ledger_scope = False'; fi
    cat <<'BATCH'
import json
from odoo.addons.smart_construction_acceptance_fixture.tools import frontend_productization_fixture as fx
fx._guard_acceptance_scope(env)
prefix = 'smart_construction_core.'
company = fx._company(env, 'A')
env = env(context=dict(env.context, allowed_company_ids=company.ids))
config = env.ref(fx.MODULE + '.fe_user_po_config')
def identity(code, name, group=None):
    key = 'fe_user_std_' + code
    actor = env.ref(fx.MODULE + '.' + key, raise_if_not_found=False)
    if not actor:
        actor = fx._user(env, 'fixture_role_std_' + code, name, company, company, [prefix + group] if group else [])
    if actor.company_id != company or actor.login != 'fixture_role_std_' + code:
        raise RuntimeError('unexpected fixture identity')
    return actor

policy = env['sc.approval.policy'].with_context(active_test=False).search([
    ('code','=','fe02_role_review'), ('company_id','=',company.id)])
if policy:
    policy.ensure_one().active = False
manager = identity('manager', 'FE 采购主管')
operator = identity('buyer', 'FE 独立经办')
pm = identity('pm', 'FE 项目经理', 'group_sc_role_project_manager')
tags = env['project.tags']
for label in ('Alpha', 'Beta', 'Gamma'):
    name = 'FE02 ' + label
    if not tags.search_count([('name','=',name)]):
        tags.create(dict(name=name))
if not env['project.project'].search_count([('company_id','=',company.id),('name','=','FE02 台账项目')]):
    env['project.project'].create(dict(company_id=company.id,code='FESTD02',name='FE02 台账项目',user_id=pm.id))
finance = identity('finance', 'FE 财务主管', 'group_sc_role_finance_manager')
# The native field and relation need separate read permissions.
from odoo.exceptions import AccessError
reader_project = env['project.project'].with_user(finance).search([('name','=','FE02 台账项目'),('company_id','=',company.id)]).ensure_one()
tag_access = dict(write=reader_project.check_access_rights('write',raise_exception=False),
    relation=reader_project.env['project.tags'].check_access_rights('read',raise_exception=False))
try:
    with env.cr.savepoint():
        reader_project.read(['tag_ids'])
    tag_access['field'] = True
except AccessError:
    tag_access['field'] = False
peer = identity('peer', 'FE 同岗经办')
roles = env['sc.business.role']
roles.import_product_default_roles(company_ids=company.ids, role_codes=['purchase_manager'])
def role(code):
    return roles.search([('code','=',code), ('company_id','=',company.id)]).ensure_one()

def assign(person, selected):
    assignments = env['sc.user.role.assignment'].with_user(config)
    domain = [('user_id','=',person.id),('role_id','=',selected.id)]
    if not assignments.search_count(domain):
        assignments.create(dict(user_id=person.id, role_id=selected.id)).action_activate()
    if not assignments.search_count(domain+[('state','=','active')]):
        raise RuntimeError('expected active isolated assignment')

assign(manager, role('purchase_manager'))
assign(peer, role('purchase_user'))
if not roles.search_count([('code','=','fe_std_po'),('company_id','=',company.id)]):
    scoped = roles.with_user(config).create(dict(company_id=company.id,code='fe_std_po',name='FE 独立采购'))
    env['sc.business.role.version'].with_user(config).create({
        'role_id':scoped.id,'capability_group_line_ids':[(0,0,{'group_xmlid':prefix+'group_sc_cap_purchase_user'})],
    }).action_publish()
assign(operator, role('fe_std_po'))
picking = {}
for actor in (operator, manager):
    orders = env['purchase.order'].with_user(actor)
    defaults = orders.default_get(['picking_type_id'])
    picking[actor.login] = defaults.get('picking_type_id')
project = env['project.project'].search([('company_id','=',company.id),('name','=','FE Procurement B')]).ensure_one()
tax = env['sc.tax.certificate.registration'].with_user(finance)
record = tax.search([('tax_report_management_no','=','FE-STD02-TAX')],limit=1)
if not record:
    record = tax.create(dict(project_id=project.id,taxpayer_name='FE 纳税人',taxpayer_identifier='FE-STD02',
        tax_report_management_no='FE-STD02-TAX',cross_region_business_address='FE 测试项目',
        validity_start_date='2026-01-01',validity_end_date='2027-12-31'))
# No accounting or administrator groups on these two subjects.
contracts = {}
for direction in ('in','out'):
    contract_type = env['sc.settlement.order']._contract_type_for_settlement_type(direction)
    if not contract_type:
        raise RuntimeError('missing native settlement contract type')
    title = 'FE02 同名结算合同'
    Contract = env['construction.contract']
    domain = [('subject','=',title),('project_id','=',project.id),('company_id','=',company.id),('type','=',contract_type)]
    contract = Contract.search(domain, order='id', limit=1)
    if not contract:
        vendor = env['res.partner'].search([('name','=','FE Vendor B'), ('company_id','=',company.id)]).ensure_one()
        contract = env['construction.contract'].create(dict(subject=title, type=contract_type, project_id=project.id,
            company_id=company.id, partner_id=vendor.id, currency_id=company.currency_id.id,
            tax_id=fx._tax(env,'A',company).id, contract_payment_method_text='按结算金额支付',state='confirmed'))
        env['construction.contract.line'].create(dict(contract_id=contract.id,qty_contract=10,
            price_contract=100,note='FE02 '+direction))
    if not Contract.search(domain + [('id','!=',contract.id)], limit=1):
        Contract.create(dict(subject=title, type=contract_type, project_id=project.id,
            company_id=company.id, partner_id=contract.partner_id.id, currency_id=company.currency_id.id,
            tax_id=fx._tax(env,'A',company).id, contract_payment_method_text='按结算金额支付',state='confirmed'))
    pair = Contract.search(domain)
    if len(pair) != 2 or len(set(pair.mapped('name'))) != 2:
        raise RuntimeError('two same-title contracts with independent business numbers required')
    contracts[direction] = dict(id=contract.id, label=contract.with_context(lang='zh_CN').display_name,
        term=title, number=contract.name, numbers=pair.mapped('name'), amount=contract.amount_untaxed)
if len(set(contracts['in']['numbers'] + contracts['out']['numbers'])) != 4:
    raise RuntimeError('expected four distinct contract numbers across both directions')
for code, amount in [('priced',True),('limited',False)]:
    user = identity(code, 'FE 结算'+code)
    key = 'fe02_'+code
    if not roles.search_count([('code','=',key),('company_id','=',company.id)]):
        roles.with_user(config).create(dict(name='FE 结算'+code,code=key,company_id=company.id,
            initial_capability_group_ids=[(6,0,[env.ref(prefix+'group_sc_cap_settlement_user').id])],
            draft_amount_operating=amount))
    assign(user,role(key))

if not record.source_created_at:
    record.write(dict(source_created_by='FE 来源经办', source_created_at='2026-12-01 18:30:00'))
filings = env['sc.tax.filing'].with_user(finance)
filing = filings.search([('name','=','FE02-TAX-01'),('company_id','=',company.id)])
if not filing:
    filing = filings.create(dict(name='FE02-TAX-01',period_start='2026-01-01',period_end='2026-01-31',
                                 other_tax_adjustment=51))
sample = env['product.product'].search([('name','=','FE Material B'),('company_id','=',company.id)]).ensure_one()
ledger_cases = {}
if ledger_scope:
    from uuid import uuid4
    policies = env['sc.approval.policy'].with_company(company)
    for target in ('sc.settlement.order', 'sc.contract.change'):
        code = 'fe03b_no_review_' + target.replace('.', '_')
        policy = policies.with_context(active_test=False).search([
            ('code', '=', code), ('company_id', '=', company.id),
        ], limit=1)
        if not policy:
            policy = policies.create(dict(
                name='FE03B 同公司直接生效', code=code, company_id=company.id,
                target_model=target, sequence=0, approval_required=False, mode='none',
            ))
        elif not policy.active:
            policy.active = True
        if policies.is_approval_required(target, company=company):
            raise RuntimeError('unexpected approval policy for ledger fixture: ' + target)
    for level, operating, funding in (
        ('both', True, True), ('operating', True, False), ('funding', False, True), ('none', False, False),
    ):
        user = identity('member_' + level, '履约核对项目成员 ' + level, 'group_sc_role_project_user')
        key = 'fe03b_' + level
        if not roles.search_count([('code','=',key),('company_id','=',company.id)]):
            groups = [env.ref(prefix + 'group_sc_cap_' + name).id
                      for name in ('contract_user','contract_change_user','settlement_user')]
            roles.with_user(config).create(dict(name='履约核对 ' + level,code=key,company_id=company.id,
                initial_capability_group_ids=[(6,0,groups)],draft_amount_operating=operating,
                draft_amount_funding=funding))
        assign(user, role(key))
    vendor = env['res.partner'].search([('name','=','FE Vendor B'), ('company_id','=',company.id)]).ensure_one()
    for kind, direction in [('income','in'), ('expense','out')]:
        title = '履约核对' + ('收入' if direction == 'in' else '支出') + uuid4().hex[:7]
        contract = Contract.create(dict(subject=title,
            type=env['sc.settlement.order']._contract_type_for_settlement_type(direction),
            project_id=project.id,company_id=company.id,partner_id=vendor.id,currency_id=company.currency_id.id,
            tax_id=fx._tax(env,'A',company).id,contract_payment_method_text='按结算金额支付',state='confirmed'))
        env['construction.contract.line'].create(dict(contract_id=contract.id,qty_contract=1,
            price_contract=884.96,note=title))
        anchor = dict(contract_id=contract.id, project_id=project.id, partner_id=vendor.id,
                      currency_id=company.currency_id.id)
        invoice = env['sc.invoice.registration'].create(dict(anchor,name=title,invoice_no='FE03B-'+str(contract.id),
            direction='output' if direction=='in' else 'input',amount_total=300))
        invoice.action_confirm()
        invoice.action_register()
        bank = dict(payment_account_name='隔离往来单位',payment_bank_name='隔离银行',payment_account_no='FE03B-CASH')
        request = env['payment.request'].create(dict(anchor,**bank,name=title,
            type='receive' if direction=='in' else 'pay',amount=100))
        request.action_submit()
        if request.state != 'approved':
            raise RuntimeError('payment request not approved by native workflow')
        if direction=='in':
            cash = env['sc.receipt.income'].create(dict(anchor,payment_request_id=request.id,amount=100))
            cash.receiving_account_no='FE03B-RECEIPT'
            cash.action_confirm()
            cash.action_received()
        else:
            cash = env['sc.payment.execution'].create(dict(bank,payment_request_id=request.id,
                paid_amount=100,payment_method='bank_transfer'))
            cash.action_confirm()
            cash.action_paid()
        settlement = env['sc.settlement.order'].create(dict(anchor, title=title, settlement_type=direction,
            line_ids=[(0,0,dict(name=title,contract_id=contract.id,qty=1,price_unit=250))]))
        adjustment = env['sc.settlement.adjustment'].create(dict(anchor,item_name=title,
            adjustment_type='deduction',amount=20))
        adjustment.action_confirm()
        change = env['sc.contract.change'].create(dict(contract_id=contract.id,subject=title,
            change_type='price',amount_delta=200))
        ledger_cases[kind]=dict(title=title,number=contract.name,settlement=settlement.name,change=change.subject)
env.cr.commit()
print("FE_BUSINESS=" + json.dumps(dict(ledger=ledger_cases,tagAccess=tag_access,picking=picking,filing=filing.id,filingLabel=filing.with_context(lang='zh_CN').display_name, contracts=contracts,product=sample.id,unit=sample.uom_po_id.id,tax=dict(id=record.id,name=record.name,actor=record.source_created_by,
    date=str(record.source_created_at)), purchase=role('purchase_user').name,
    permission=env.ref(prefix+'group_sc_cap_purchase_user').with_context(lang='zh_CN').display_name)))
BATCH
  } | bash "$ROOT_DIR/scripts/ops/odoo_shell_exec.sh"
fi
  exit 0
fi

DB_NAME="$DB_NAME" bash scripts/ops/odoo_shell_exec.sh <<'PY'
import json
import os
from odoo.addons.smart_construction_acceptance_fixture.tools.component_driver_probe import apply_component_driver_probe
from odoo.addons.smart_construction_acceptance_fixture.tools.frontend_productization_fixture import ensure_fixture

summary = ensure_fixture(env)
probe_mode = str(os.environ.get("SC_ACCEPTANCE_COMPONENT_DRIVER_PROBE_MODE") or "").strip()
if probe_mode:
    probe_target = apply_component_driver_probe(env, probe_mode)
    if probe_target:
        print("SCENE_COMPONENT_DRIVER_TARGETS_JSON=" + json.dumps(probe_target, ensure_ascii=True, separators=(",", ":")))
env.cr.commit()
finance = env.ref("smart_construction_acceptance_fixture.fe_user_finance")
authenticated_uid = env["res.users"].sudo().authenticate(
    env.cr.dbname,
    finance.login,
    os.environ["SC_ACCEPTANCE_FIXTURE_PASSWORD"],
    {"interactive": True},
)
if int(authenticated_uid or 0) != finance.id:
    raise RuntimeError("frontend acceptance fixture credential verification failed")
print("[acceptance.frontend.fixture] PASS")
print("[acceptance.frontend.fixture.auth] PASS login=fixture_role_finance")
print(json.dumps(summary, ensure_ascii=False, indent=2))
PY
