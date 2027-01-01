# 项目执行结构计划切片整改（#1556）

## 当前问题

当前主线 `95eda09007721a418ac3615daeb900884038be86` 的
`project.project._exec_structure_action` 只把 `project_id` 写入动作域。同一项目同时存在
现行执行计划（内部 `state=published`）与未生效调整计划时，原生执行结构列表会返回两个
计划中的节点。

## 本批范围

- P1 施工行业标准事实：`smart_construction_core` 的项目执行结构动作。
- 存在现行计划时，普通执行结构入口只呈现该计划的节点。
- 尚无现行计划时，只呈现最新可编辑计划。
- 保留当前项目身份及默认项目上下文。

## 排除

- 不修改 WBS 计划状态机、节点编辑权限或审批。
- 不新增前端计划选择逻辑，也不改变版本字段与业务文案。
- 不写入或迁移持久数据库。

## 回滚

回滚本专题单个提交即可恢复按项目返回全部计划节点的原行为。

## 验证结果

- 红测：修复前，新增回归预期域为“当前项目 + 现行计划”，实际只有“当前项目”，失败日志
  `.runtime/test-baseline/1798843167985450774/odoo.log`。
- 安装态定向回归：`verify.changed_tests.orm` 通过 10/10，覆盖现行计划优先、无现行计划时
  使用最新可编辑计划、本人任务筛选和其它执行结构动作；原始日志
  `.runtime/project-execution-plan-1556/changed-tests-governed.log`。
- 产品事实闭包：`verify.product.fact_closure.orm` 通过 1/1，日志
  `.runtime/project-execution-plan-1556/product-fact-closure-governed.log`。
- 统一本地迭代：`ci.local.iteration` 通过，包含审批状态机 51 项、覆盖注册 202 项、
  工作流覆盖 3 项和 agent ledger 18 项；原始日志
  `.runtime/project-execution-plan-1556/ci-local-iteration.log`。

## 模板与证据复用

首次冷启动时没有与当前主线安装输入匹配的 `smart_construction_core` 资产，按受管入口
构建并导出了本地内容寻址模板。产品源码修改后安装身份变化，模板按设计失效并重新构建。
同一候选再次执行 `verify.changed_tests.orm` 时返回 `reused=1, executed=0`；再次执行
`verify.product.fact_closure.orm` 时模板决策为 `reuse`，未再次构建。

## 尚未覆盖

本批解决模型动作把多个计划节点混排的问题。经办人页面对“现行计划/继续调整”的完整标题、
说明和浏览器交互仍由 #1556 的页面验收单独核对，因此本批不据此关闭整单。
