# ARCHITECTURE_GUARD

本文件是仓库级架构护栏入口，面向：
- 开发者
- Codex / Cursor / Copilot / 其他 AI 执行体

## 必须遵守
- 修改代码前必须运行 `make agent.pitfalls.read`，完整读取
  `.agent/EXECUTION_PITFALLS.md`；新的踩坑必须通过受管记录入口自动追加并刷新阅读回执。
- 先声明 `Layer Target / Module / Reason`，再实施改动。
- 严禁跨层实现功能（业务逻辑不得进入 Page/Frontend，数据库访问不得进入 Scene）。
- 平台能力统一归属 `addons/smart_core`，行业模块不得重复实现平台内核。
- 运行时契约是唯一产品事实来源：后端配置声明产品，前端只消费契约渲染与交互；
  前端不得自造、兜底或推导契约未声明的产品语义，契约缺失必须在声明层补齐。
- 契约生产者必须直接读取、转换和交付 Odoo 原生已有明确权威来源的事实。扩展声明仅用于
  原生事实无法表达的产品执行要求，其声明必须明确维护者、原生表达缺口和运行时消费者。
  守卫校验现有权威事实及其投影，禁止为验证新建重复登记或要求业务模块重复维护原生事实。
  此规则适用于字段、关系、联动、视图、动作、菜单和权限。普通原生按钮从 View 读取绑定，
  从实际 Action 返回值读取目标和过滤条件，仅由现有流程声明承载工作流语义，由统一权限裁决器
  承载执行前访问规则。现有原生按钮覆盖守卫阻断已退役的模型用途登记和手工 JSON 表。
  工作流按所属模型与显式动作绑定识别，通用方法名仅供审计查找线索。
- 通用执行意图是封闭的 P0 能力面，必须通过 `NativeOperationProxy` 使用 Odoo 原生
  ACL 和记录规则执行；新增通用 CRUD 意图必须先变更架构边界，不能由业务模块自行添加。
- 公开意图身份不得包含具体 Odoo 模型名。模型只能通过 `params.model` 和运行时动作契约
  提供；现有模型化意图冻结在迁移清单中，只允许退役，不允许新增。
- 后端继承模型与自研模型一律遵循“一字段一声明”：禁止在第二个类块里补
  `string`/`help`/`index`/`readonly`。Odoo 会按属性合并两个定义，表面覆盖实为
  隐藏并集；重复声明由 `make verify.backend.model_declaration.guard` 零容忍阻断。
- 使用 Odoo 原生机制必须服从 Odoo 的声明规则：静态 `fields.Selection` 必须声明为
  list（可写 `list(CONSTANT)`），callable/string 动态选择除外；tuples 虽能被 Python
  接受，却不会被 Odoo 17 反射到 `ir.model.fields.selection`，会形成运行时契约缺口。
  该规则由 `selection_reflection_metadata` ORM 门禁阻断。
- Odoo 原生模块源码是只读依赖，禁止修改 `/usr/lib/python3/dist-packages/odoo` 或任何
  原生 `base`/`web` 模块来适配本项目。能力差异必须通过仓库自己的 `smart_core`
  extension、继承、声明数据或契约生产代码解决。
- 前端判断即停机机制：出现没有契约依据的前端判断必须立即停机并回到声明层要结果
  （运行时 `ContractGapError`、静态守卫、交付冻结门三层 fail-closed）；台账
  `docs/architecture/frontend_contract_basis_ledger.json`，决策 `ARCH-DECISION-002`。

## 核心参考
- 详细规则：`docs/architecture/ai_development_guard.md`
- 前端页面规范：`docs/architecture/native_view_reuse_frontend_spec_v1.md`
- 五层核心边界：`docs/architecture/five_layer_core_boundary_v1.md`
- 平台发布与行业能力关系：`docs/architecture/platform_release_industry_capability_relationship_v1.md`
- 后端模型字段声明标准：`docs/architecture/backend_model_field_declaration_standard_v1.md`
- 场景编排层设计：`docs/architecture/scene_orchestration_layer_design_v1.md`
- 场景契约规范：`docs/architecture/scene_contract_spec_v1.md`
- 导航分组标准词表（中）：`docs/architecture/nav_group_terms_v1.md`
- Navigation Group Terms (EN): `docs/architecture/nav_group_terms_v1.en.md`
- 文档双语一致性检查清单（中）：`docs/architecture/doc_bilingual_consistency_checklist_v1.md`
- Documentation Bilingual Consistency Checklist (EN): `docs/architecture/doc_bilingual_consistency_checklist_v1.en.md`
- 执行与验证白名单：`docs/ops/codex_execution_allowlist.md`

## PR 最低要求
PR 描述必须包含：
- `Architecture Impact`
- `Layer Target`
- `Affected Modules`

缺失任一项，不允许合并。
