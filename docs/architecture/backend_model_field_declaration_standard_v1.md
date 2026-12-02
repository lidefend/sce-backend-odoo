# Backend Model Field Declaration Standard v1

Status: active
Scope: P0 `smart_core`, P1 `smart_construction_core`, P2 product extension modules
Guard: `make verify.backend.model_declaration.guard`
CI: prerequisite of `verify.contract.architecture.suite`

## 1. Why This Is a Standard

Odoo does not treat a second same-name field definition as an override. At registry
setup it merges every class-block definition on the same model **attribute by
attribute**. The surviving field is the union of all declarations:

- the owning class supplies `compute`, `store`, `tracking`, `currency_field`, and the column;
- a later extension may add `string`, `help`, `index`, or `readonly`;
- neither file alone shows the effective field.

That makes a second declaration a hidden second source for one product fact. It is
not a harmless label change, and it cannot be reviewed by reading one file. The
2026-10-18 cleanup found nine such unions in the product backend: one on
`account.move.line.project_id`, one on `construction.contract.amount_untaxed`,
and seven on `sc.labor.usage`. All nine are now consolidated into one declaration
each; the strict guard reports 0 duplicates across 5,774 field declarations.

## 2. Rules

### 2.1 One field, one declaration site

A field name may be declared exactly once per model across all product modules.
This applies to owned models and to models inherited from Odoo/OCA.

Prohibited shapes:

- declaring the same field in the owning class and again in an `_inherit` class;
- declaring the same field in two different `_inherit` classes;
- declaring the same field twice in one class body;
- adding only `string`, `help`, `index`, `readonly`, `tracking`, or `store` in a
  second class to "improve" the first declaration.

Correct shape: put the complete effective declaration at the single owning site.
If the effective field needs a label, help text, index, or readonly change, edit
that one declaration. Do not create a second one.

### 2.2 Inherited core models: extend, do not replace

When extending an Odoo/OCA model (`_inherit` without a new `_name`):

- add new fields and methods; do not re-declare an existing native field;
- preserve the native model as the system of record for identity, access,
  accounting, stock, project lifecycle, chatter, and approval;
- if a native field must be changed, make the change once, with the full effective
  definition, and document why the native semantic is insufficient;
- never copy a native field just to give it a Chinese label. The label belongs to
  the one declaration or to the view/contract layer.

### 2.3 Owned models: the owning class owns the field

For a model with `_name`, the owning class is the only declaration site.
Extension classes may add new fields that do not exist on the model. They may not
re-declare an existing field to attach presentation attributes.

### 2.4 Model layer and family must be declared

Every model class must resolve to a product layer and a business model family:

- P0 `smart_core`: cross-industry platform mechanisms only;
- P1 `smart_construction_core`: construction-industry standard semantics;
- P2 customer modules: confirmed customer preferences and data baselines;
- P3 low-code runtime configuration: editing surface, not a second code authority;
- P4 ops scripts: migration, repair, replay, verification only.

`make verify.backend_business_fact.model_standard` fails when a model is
unclassified, a formal fact is missing its standard fields without a registered
exception, or a registry entry no longer matches source.

### 2.5 Field type and relation must not drift

A consolidation must preserve the effective field type, comodel, relation table,
`compute`, `store`, `related`, `readonly`, and `tracking` semantics. If the
consolidation changes any of them, that is a product change requiring its own
verification, not a cleanup.

### 2.6 Selection declarations must use Odoo's reflected form

Odoo 17 accepts a tuple as a static `fields.Selection` value, but
`ir.model.fields.selection._reflect_selections()` only reflects fields whose
selection is a `list`. A tuple therefore leaves `ir.model.fields.selection`
empty; later `fields_get()` localization reads that database relation and
publishes an empty selection even though the Python field contains values.

Static product selections must therefore declare:

```python
fields.Selection(list(CONSTANT_PAIRS), ...)
fields.Selection([(value, label), ...], ...)
```

String-method and callable selections remain valid because Odoo resolves them
directly as dynamic selection sources.

The `selection_reflection_metadata` ORM gate scans installed `smart_core`
selection/reference fields and fails on tuple declarations. It also proves that
`sc.platform.namespace.lifecycle_state` has the expected
`ir.model.fields.selection` rows and a non-empty localized `fields_get()` result.

Do not patch Odoo's native implementation to change this rule. The source under
`/usr/lib/python3/dist-packages/odoo` and the native `base`/`web` modules are
read-only dependencies. Product declarations live in the owning repository
module and must conform to the native reflection rule.

### 2.7 记录标题字段：模型声明、配置边界与生效验收

本节是后续模型设计和表单配置的标准。记录标题指用户在详情页、活动页签及
浏览器标题中识别一条记录的名称；它不等于数据库主键，也不承担唯一性或授权判断。
本次 V2 投影补齐的执行证据见
[主线长链收口记录](../ops/iterations/main_scheduled_ci_long_chain_06_20261202.md)；
规范已明确，不代表该修复已完成主线发布资格验证。

| 概念 | 权威声明 | 用途 |
| --- | --- | --- |
| 记录唯一标识 | 原生模型 `id`；领域契约的 `identity.field: id` | 关联、路由、读取和写入目标 |
| 记录显示标题 | 模型 `_rec_name` 指定的一个字段 | 当前记录的可读标题；不保证唯一 |
| 表单身份字段集合 | 已发布结构配置 `view_orchestration.views.form.identity_fields` | 标记字段的 identity 结构职责；可以有多个，不选择标题字段、不决定标题优先级 |
| 页面/入口名称 | action/menu、已发布表单 `title` 等入口声明 | “付款申请”等对象/入口名称，不是每条记录的单据号 |

#### 模型设计怎么用

自有模型应在唯一的模型定义处明确选择一个稳定、可读、适合目标角色看到的标题字段。
使用原生默认 `name` 的模型可以沿用该约定；例如 `payment.request.name` 表示“申请单号”。
需要使用其他字段时，明确声明 `_rec_name`，不能依赖前端扫描 `name/code/number` 猜测。

```python
class ExampleDocument(models.Model):
    _name = "example.document"
    _description = "业务单据"
    _rec_name = "document_no"

    document_no = fields.Char(
        string="单据号", required=True, copy=False, index=True,
    )
```

示例不自动生成编号，也不自动保证唯一；编号规则、唯一性约束和公司范围由所属业务模型
另行定义。优先使用业务编号或短名称。需要组合标题时，由模型定义一个具有正确依赖的
计算字段并将 `_rec_name` 指向它，前端不拼接业务字段。不为标题复制已有事实字段，
不在扩展类重复定义同名字段。继承 Odoo/OCA 模型应保留其原生显示名约定，变更须有业务依据。

`string=` 修改字段标签，`help=` 修改帮助文本；两者都不会改变记录标题来源。
仅修改 `display_name`/名称格式化方法也不等于修改本标准的标题字段。

#### 配置怎么用

在适用的正式结构配置中，`identity_fields: ['document_no', 'partner_id']` 表示这两个
字段属于身份语义，不表示“依次尝试它们作为标题”，也不改变字段的原生位置。
该配置中的字段必须真实存在，并遵守对应结构模式的分组及字段归属规则。
已有的原生结构权威模式按其规则配置，不为本节新增一套业务结构覆盖。

当前没有“只在低代码配置中填写一个标题字段，就覆盖模型 `_rec_name`”的能力。
配置人员需要改变每条记录的标题来源时，应提交所属模型的声明变更；不能把
`identity_fields`、表单 `title` 或旧 `views.form.profile.title_field` 当作 V2 标题覆盖开关。
后续若提供可配置标题权威，必须单独定义优先级、作用范围、权限与失效规则，并补齐
生产、解码及运行时验收，不能以隐式兼容逻辑上线。

#### 怎样确认已经生效

以下三段必须同时成立：

1. **模型事实**：已加载模型的 `_rec_name` 指向真实字段；目标记录有业务值，目标角色
   有权读取该记录及字段。新增字段/计算依赖等改动须通过受管模块升级和相应 ORM 验证。
2. **授权投影**：实际详情请求的 `dataContract.mainData` 含该字段，并有
   `dataContract.dataMeta.recordIdentity = {source: 'native_model_rec_name', titleField: 'document_no'}`。
   此运行时属性表达的是标题字段声明，不能当作新的记录主键。字段是否作为可编辑控件
   展示不是身份权威；若正文省略该字段，仍须验证授权快照是否携带它。没有携带时，
   应修复所属 P0 取数/投影链路，不能让前端添加字段猜测或绕过字段权限。
3. **实际消费**：目标角色通过真实发布入口打开该记录，详情外壳标题、活动页签和
   document title 使用声明字段的值；切换记录、公司或角色后不得保留旧标题。

当前草稿中的同名字段值优先于已读取快照；主动清空时不能又从旧快照补回。
新建、记录不存在、无权访问及空标题分别遵守既有页面状态规则。通用对象标题是安全
降级结果，不能当作“记录标题配置已生效”的证据。敏感字段不会因被选作标题而获得额外权限。

| 排查现象 | 检查位置 |
| --- | --- |
| 修改标签或 `identity_fields` 后标题没变 | 是否误把标签/结构职责当成 `_rec_name` 声明 |
| 仍显示“某对象详情” | 运行中的模型声明、授权快照字段、V2 `recordIdentity` 是否齐全 |
| 一些角色有标题、另一些没有 | 该角色的记录/字段访问权及实际返回快照；禁止提权补标题 |
| 改模型后仍显示旧结果 | 模块加载、受管缓存失效及当前请求对应的源版本 |
| 标题来自上一条记录或上一家公司 | 当前路由、记录和会话上下文绑定；不得复用旧请求结果 |

验收至少覆盖默认 `name`、显式非 `name` 字段、正文未包含标题控件、草稿覆盖/清空、
不存在/拒绝访问，以及记录/公司切换。使用 `make verify.frontend.page_identity`、
`make verify.frontend.contract_v2_occurrence_authority.unit`、
`make verify.unified_page_contract.v2.assembler`，并运行所属模型真实 ORM 和受影响浏览器旅程。
静态声明正确或单测通过均不能替代实际入口验收。

## 3. Gates

| Gate | Command | What it proves |
| --- | --- | --- |
| Strict declaration guard | `make verify.backend.model_declaration.guard` | No field is declared by more than one class block; no same-class duplicate. |
| Money-fact source guard | `make verify.fact_source.coverage` | Currency/company facts and duplicate declarations have one declared source. |
| Business fact model standard | `make verify.backend_business_fact.model_standard` | Every model is classified in a family and formal facts meet the standard registry. |
| Backend boundary guard | `make verify.boundary.guard` | Controllers, hooks, and layer imports stay within their responsibility. |
| Industry/product boundary | `make verify.industry_module_product_boundary` | P1/P2 assets, manifests, demo isolation, and module boundaries hold. |
| Database strategy | `make verify.database.strategy.guard verify.platform.database.governance.guard verify.data_space.provisioning.guard` | Platform DB and tenant DB boundaries remain separate and declared. |
| Tenant data boundary | `make verify.tenant.data_responsibility_boundary` and related tenant targets | Tenant data responsibilities, module sets, payloads, and legacy XMLIDs remain isolated. |
| ACL minimum set | `make verify.role.acl.minimum_set.guard` | Required business models keep readable and non-write-without-read ACL rows. |
| Selection reflection metadata | `make verify.local.dev.platform_database_governance.orm` | Static smart_core selections use list form and are reflected into `ir.model.fields.selection`. |
| Selection declaration source | `make verify.native_selection.reflection.guard` | Source declarations reject tuple literals/constants before module installation. |

The strict declaration guard is wired into `verify.contract.architecture.suite`,
which is a prerequisite of both the remote required backend gate
(`ci.professional.backend.shard-verify`) and the local exact-head lane
(`ci.local.quick.run`). A guard cannot pass on only one side.

## 4. No Registration Escape Hatch

Earlier registries in `scripts/verify/fact_source_declarations.json` recorded
duplicate field declarations and `company_id`/`currency_id` overrides as accepted
decisions. That mechanism is retired for product modules:

- duplicate declarations now fail closed and cannot be registered away;
- an extension-class `company_id`/`currency_id` declaration now fails closed;
- the declaration file contains no duplicate or override registry.

The only correct resolution is consolidation into one declaration. If a future
cross-module requirement genuinely needs two declarations, it requires an
architecture decision and a guard change, not a silent registry entry.

## 5. Maintenance Workflow

Before changing a backend model:

1. Identify whether the model is owned (`_name`) or inherited (`_inherit` only).
2. Read the single owning declaration and the effective attributes.
3. Change that declaration, or add a new field with a distinct name.
4. Run `make verify.backend.model_declaration.guard`.
5. Run the affected business fact and boundary gates.
6. Record the exact head and gate results in the run record.

Do not use `help=` or `string=` in a second class as a shortcut. That is the exact
shape this standard exists to prevent.
