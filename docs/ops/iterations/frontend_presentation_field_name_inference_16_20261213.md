# Shared form field-name inference removal 16

日期：2026-12-13

## 批次信息

- 批次：`FE-PRESENTATION-16`
- Goal：`FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213`
- Formal Product Layer：P0
- Layer Target：共享表单附件上传与收藏标题呈现
- 目标：清除 `attachment_ids` 和 `name` 两处字段名推断

## 契约与消费范围

- 附件上传：消费 `attachment_upload_parent_write.field` 与回执 effect；
- 收藏按钮：消费声明的字段顺序与文本类型，不读取字段名；
- schema/store：仅扩展 attachment wire 的声明解析测试，不改变契约结构；
- 页面：`ContractFormPage`、`X2ManyRelationRenderer`、`formSection.adapter`。

## 边界

- 不修改后端上传执行、ACL、回执、收藏持久化或标题文本；
- 不修改 Contract V2 schema、权限、工作流或数据库；
- 不执行 ORM、浏览器矩阵或部署。

## 计划

1. 在 attachment upload wire 中暴露已校验的声明目标字段；
2. 让页面注入的附件上传 handler 判断当前 occurrence 是否属于声明字段；
3. 删除 renderer 中的 `attachment_ids` 字面分支；
4. 收藏按钮改为绑定声明顺序中的首个文本字段；
5. 增加行为正反例和共享表面静态 guard；
6. 执行离线定向验证。

## 验证

| 检查 | 结果 | 说明 |
| --- | --- | --- |
| `verify.frontend.shared_surface_semantic_boundary.guard` | PASS | 3 tests；60 个共享表面文件；字段名字面分支规则通过 |
| `verify.frontend.relational_action_primitives.unit` | PASS | 12 tests；附件确认使用声明字段身份 |
| `verify.frontend.professional_relation_field.unit` | PASS | 41 tests；只读附件组件和关系字段边界通过 |
| `verify.frontend.canonical_form_presenter.unit` | PASS | 收藏状态绑定首个声明文本标题，`name` 不再优先 |
| `verify.frontend.contract_form_dirty_semantics.unit` | PASS | 1 个 node test；收藏 dirty/occurrence 语义保持 |
| `verify.frontend.create_record_user_journey.unit` | PASS | 26 个 attachment runtime tests；声明字段、effect、回执和失败恢复通过 |
| `verify.frontend.contract_basis.unit` | PASS | 8+18 tests；bindings=48、open_defects=0 |
| `verify.frontend.no_new_any_guard` | PASS | files=831、explicit any=18、unused allowance=0 |
| `verify.frontend.dev.incremental.unit` | PASS | 386 tests；共享表单与 schema 输入选测通过 |
| `verify.frontend.typecheck.strict` | PASS | schema wire、页面、X2Many 与 form adapter 严格类型通过 |
| `verify.frontend.lint.src` | PASS | 0 errors；4 个既有 warning 位于未修改的 `BatchFailureResult.vue` |
| `verify.agent.ledger.unit` | PASS | 18 tests；goals=650、runs=636、未闭合守卫残差保持 2 |

## 回滚

撤回本批次提交即可恢复原字段名判断；不涉及数据、权限、数据库或部署回滚。

## 产物

- shared surface 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/shared_surface_guard-final.log`
- relation primitive 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/relational_action_primitives-final.log`
- professional relation 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/professional_relation_field-final.log`
- canonical form 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/canonical_form_presenter-final.log`
- dirty semantics 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/contract_form_dirty_semantics-final.log`
- attachment runtime 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/native_attachment_runtime-final.log`
- contract basis 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/contract_basis-final.log`
- no-any 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/no_new_any-final.log`
- incremental 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/dev_incremental-final.log`
- typecheck 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/typecheck-final.log`
- lint 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/lint-final.log`
- ledger 日志：`.runtime/agent-runs/FRONTEND-PRESENTATION-FIELD-NAME-INFERENCE-16-20261213/agent_ledger-final.log`
