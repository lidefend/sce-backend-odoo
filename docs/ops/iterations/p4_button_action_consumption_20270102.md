# 配置事实与生成契约的精准对账

- 分支：`feature/p4-button-consumer-resolution-20270102`
- 主线基线：`fbb57470ea2eaee37059a852148b4944b74460b9`
- Formal Product Layer：P4
- Layer Target：配置事实直接契约化与安装态对齐
- Module：`smart_construction_core/tests`、`scripts/ci`
- Reason：事实到契约的逐项对账、受影响契约选择和引用链核对属于 P4 验证基础设施。

## 裁定口径

唯一目标是：本次修改的产品配置事实进入安装态数据库后，生成的契约与安装事实逐项一致。菜单绑定或按钮动作引用只用于定位需要同时核对来源页契约的引用关系，不是独立的消费门槛。

因此，修改的动作或受影响视图即使没有独立菜单，也要直接从安装事实进入契约对账；存在按钮引用时，再核对来源页契约中的按钮、动作目标和视图身份一致。不得用同模型、手工补菜单、执行按钮业务方法或写死入口名单代替事实与契约对齐。

当配置范围已明确标记为锁定机制（`native_configuration_facts_with_locked_mechanism`）时，完整发版已经证明契约生成机制；日常配置迭代只对账事实层声明与安装态数据库，最终契约结果由未变化的锁定机制继承。只有机制未锁或需要重新对齐时，才进入受影响契约回放。

## 机制影响边界

统一分类器必须把下列变化判为机制影响，不能走锁定继承：

- 已登记的契约生成、解析、装配、字段关系、权限状态、动作工作流、缓存和版本交付源码；
- 协议、schema 和最终契约结构；
- 扩展接线、模块清单依赖或安装钩子；
- 运行时依赖、共享机制依赖和契约运行时派发；
- 无法规范化或无法证明归属的未知路径。

产品动作、视图、菜单、数据、ACL、业务模型方法、测试、文档和 P4 评估工具本身不改变生产契约生成机制。P4 分类器或策略变化仍必须运行分类器自己的静态回归，但不能因此把纯配置迭代扩成契约机制回放。任何混合提交只要夹带一个机制影响路径，整个运行范围必须转为 `revalidation_required`。

锁定继承必须同时满足：

- `mechanism_changed=false`
- `contract_generation_changed=false`
- `runtime_dispatch_changed=false`
- `mechanism_evidence_status=reuse_confirmed_mechanism_baseline`
- `alignment=inherited_locked_mechanism`

任一字段缺失或为真都必须 fail-closed 回放，不允许用“本次也改了配置”掩盖机制变化。

## 范围

- 从产品事实模块拥有的生效窗口菜单出发，静态读取当前生效视图中的按钮动作引用。
- 解析 `type="action"` 按钮和 `type="object"` 按钮方法源码中的动作 XMLID 引用。
- 沿同模型方法以及声明的多对一关系方法递归，不执行任何业务方法。
- 目标动作及其全部生效视图归因到发起引用的正式来源页面。
- 只读取产品事实模块（`smart_core`、`smart_construction_core`、`smart_construction_custom`）拥有的菜单；原生模块菜单只是底层能力，场景层只组织既有事实，两者都不是第二事实源。
- 修改的动作或受影响视图直接生成动作契约，缺少独立菜单不阻断对账。
- 从本次修改的动作或视图反向追踪按钮引用，只为同时核对来源页契约；不得因此扩展全量页面。
- 删除未映射时扩展到全部产品页面的兜底；只对本次修改事实证明出的受影响契约对账。
- 锁定机制下不做逐动作/逐页面契约重放；事实源与数据库一致即可继承完整发版已证明的最终契约结果。
- 定向 Odoo 测试的被测模块只决定测试选择；模板模块来自完整产品模板策略，不能按被测模块另建单模块模板。

不修改 Odoo 产品模型、视图、菜单、动作、ACL、前端或部署。

## 验证

- `make verify.ci.precise_selection.unit`：275 项通过；正例证明纯配置继承锁定机制，反例证明
  同一批夹带生成机制文件或非法未知路径时立即转为重验证。
- `make verify.changed.odoo.tests.unit`：112 项通过，1 项既有跳过；验证定向测试只复用完整
  `smart_construction_scene` 模板，不按被测 `smart_construction_core` 另建模板。
- `make ci.local.iteration`：12 个受影响目标通过，回执
  `.runtime/frontend-dev-validation/executions/20270102T095152Z-4181261-80396491/receipt.json`。
- 唯一产品事实 ORM 门槛 `make verify.product.fact_closure.orm`：1/1 通过，回执
  `.runtime/test-baseline/1798883627961973860/receipt.json`。实际生成次数：
  `configuration.contracts=0`、`widget.contracts=0`，事实源与安装态数据库已对账。
- 产品迭代不再附带执行 `verify.changed_tests.orm`；该目标只适用于 test-only 变更，产品事实
  门禁已经是本批次唯一 ORM 门槛。
- 已记录 `PIT-180`、`PIT-181`、`PIT-182`：分别约束配置消费口径、完整模板复用和机制影响继承。
- 远端精确 HEAD 必需检查：待候选发布后绑定。

## 批量交付

本 P4 修复与依赖它的 `#1556` 产品提交保持两个独立提交和独立回滚边界，但发布到同一个 PR，共用一次精确 HEAD 必需 CI，避免依赖链被拆成连续 PR 后重复消耗远端验证时间。
